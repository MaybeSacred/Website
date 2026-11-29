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
if (-not $IsProd) { $OutDir = [IO.Path]::GetFullPath($OutDir) }
& "$PSScriptRoot/build.ps1" -IsProd $IsProd -Server $Server -IdentityFile $IdentityFile `
    -OutDir $OutDir -Python $Python -BuildLegacyFrontend:$BuildLegacyFrontend -SkipAquila:$SkipAquila
if ($IsProd) {
    & "$PSScriptRoot/start.aws.ps1" -Server $Server -IdentityFile $IdentityFile -Python $Python
} else {
    & "$PSScriptRoot/start.local.ps1" -OutDir $OutDir
}
