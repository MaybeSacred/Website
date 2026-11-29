#requires -Version 7.3
param (
    [bool]$IsProd = $false,
    [string]$Server = "ubuntu@ec2-18-222-225-56.us-east-2.compute.amazonaws.com",
    [string]$IdentityFile = "",
    [string]$OutDir = "/var/nginx",
    [string]$Python = "python3.13",
    [switch]$BuildLegacyFrontend,
    [switch]$SkipAquila
)
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$repo = Split-Path $PSScriptRoot -Parent
$publishDir = Join-Path $repo "core/Server/bin/publish"
$sshOptions = @("-o", "BatchMode=yes")
if ($IdentityFile) { $sshOptions += @("-i", $IdentityFile) }
if ($IsProd -and $OutDir -ne "/var/nginx") {
    throw "Production services and nginx use /var/nginx."
}
if (-not $IsProd) { $OutDir = [IO.Path]::GetFullPath($OutDir) }

Push-Location $repo
try {
    dotnet publish ./core/Server/Server.fsproj -c Release -o $publishDir
    if ($BuildLegacyFrontend) {
        Push-Location ./core
        try {
            npm ci
            npm run release
        } finally { Pop-Location }
    }
    Push-Location ./core/pi-configuration/pi-configuration-fe
    try {
        npm ci
        npm run build
    } finally { Pop-Location }
    if (-not $SkipAquila) {
        Push-Location ./haskell/yesod/aquila
        try {
            stack build --copy-bins
            $aquilaBin = (stack path --local-bin).Trim()
        } finally { Pop-Location }
    }

    $stage = Join-Path ([IO.Path]::GetTempPath()) ("website-deploy-" + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $stage | Out-Null
    try {
        foreach ($name in @("core", "public", "data-ingestion-server", "scripts", "nginx")) {
            New-Item -ItemType Directory -Path "$stage/$name" | Out-Null
        }
        Copy-Item "$publishDir/*" "$stage/core/" -Recurse -Force
        Copy-Item ./public/* "$stage/public/" -Recurse -Force
        $source = "./python-pi/data-ingestion-server"
        Copy-Item "$source/*.py" "$stage/data-ingestion-server/"
        Copy-Item "$source/pyproject.toml", "$source/README.md", "$source/.python-version" "$stage/data-ingestion-server/"
        foreach ($package in @("domain", "routers")) {
            New-Item -ItemType Directory "$stage/data-ingestion-server/$package" | Out-Null
            Copy-Item "$source/$package/*.py" "$stage/data-ingestion-server/$package/"
        }
        Copy-Item "$PSScriptRoot/start.aws.sh", "$PSScriptRoot/*.service" "$stage/scripts/"
        Copy-Item ./nginx/default "$stage/nginx/default"
        if (-not $SkipAquila) {
            New-Item -ItemType Directory "$stage/aquila/static" -Force | Out-Null
            Copy-Item ./haskell/yesod/aquila/static/* "$stage/aquila/static/" -Recurse -Force
            Copy-Item "$aquilaBin/*" "$stage/aquila/" -Recurse -Force
        }

        if ($IsProd) {
            $archive = "$stage.tar.gz"
            $remoteArchive = "/tmp/website-deploy-$([guid]::NewGuid()).tar.gz"
            try {
                tar -czf $archive -C $stage .
                scp @sshOptions $archive "${Server}:$remoteArchive"
                ssh @sshOptions $Server "mkdir -p /var/nginx && tar -xzf '$remoteArchive' -C /var/nginx && rm '$remoteArchive'"
            } finally {
                if (Test-Path $archive) { Remove-Item -LiteralPath $archive }
            }
        } else {
            New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
            Copy-Item "$stage/*" $OutDir -Recurse -Force
            $venv = Join-Path $OutDir "data-ingestion-server/.venv"
            if (-not (Test-Path $venv)) { & $Python -m venv $venv }
            $venvPython = if ($IsWindows) { "$venv/Scripts/python.exe" } else { "$venv/bin/python" }
            & $venvPython -m pip install --upgrade "$OutDir/data-ingestion-server"
        }
    } finally { Remove-Item -LiteralPath $stage -Recurse -Force }
} finally { Pop-Location }
