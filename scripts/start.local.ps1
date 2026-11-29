#requires -Version 7.3
param ([string]$OutDir = "/var/nginx")
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
if (-not $env:POSTGRES_DSN) {
    throw "Set POSTGRES_DSN to the manually provisioned PostgreSQL database."
}
$OutDir = (Resolve-Path $OutDir).Path
foreach ($port in @(8080, 8000)) {
    $probe = [System.Net.Sockets.TcpClient]::new()
    try {
        $listening = $probe.ConnectAsync("127.0.0.1", $port).Wait(1000)
    } catch [System.AggregateException] {
        $listening = $false
    } finally { $probe.Dispose() }
    if ($listening) { throw "Port $port is already in use. Stop the previous service by PID before redeploying." }
}
$python = if ($IsWindows) {
    "$OutDir/data-ingestion-server/.venv/Scripts/python.exe"
} else { "$OutDir/data-ingestion-server/.venv/bin/python" }
$core = Start-Process dotnet -ArgumentList "`"$OutDir/core/Server.dll`" --port 8080 --homefolder `"$OutDir/public`"" `
    -WorkingDirectory "$OutDir/core" -PassThru
$api = $null
try {
    $api = Start-Process $python -ArgumentList "-m uvicorn data_ingestion_server.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1" `
        -WorkingDirectory "$OutDir/data-ingestion-server" -PassThru
    Write-Host "Core PID: $($core.Id); data ingestion PID: $($api.Id)"
    foreach ($port in @(8080, 8000)) {
        $healthPath = if ($port -eq 8000) { "/api/" } else { "/" }
        $ready = $false
        for ($attempt = 0; $attempt -lt 60; $attempt++) {
            if ($core.HasExited -or $api.HasExited) { throw "A website process exited during startup." }
            try {
                Invoke-WebRequest "http://127.0.0.1:$port$healthPath" -TimeoutSec 2 | Out-Null
                $ready = $true
                break
            } catch [System.Net.Http.HttpRequestException] {
                Start-Sleep -Seconds 1
            }
        }
        if (-not $ready) { throw "Website service on port $port did not become ready." }
    }
} catch {
    if ($api -and -not $api.HasExited) { Stop-Process -Id $api.Id }
    if (-not $core.HasExited) { Stop-Process -Id $core.Id }
    throw
}
Write-Host "Services ready. Serve /api/ through nginx, or use the Vite dev server's proxy."
