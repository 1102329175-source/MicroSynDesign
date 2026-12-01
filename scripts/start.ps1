[CmdletBinding()]
param([switch]$SkipInstall)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$projectRoot = Split-Path $PSScriptRoot -Parent
$webRoot = Join-Path $projectRoot 'frontend'
$logRoot = Join-Path $projectRoot 'workspace/logs'
$processes = @()
$listeners = @()

function Assert-ExitCode([string]$operation) {
    if ($LASTEXITCODE -ne 0) { throw "$operation failed (exit code $LASTEXITCODE)." }
}

function Start-Server([string]$name, [string]$binary, [string[]]$arguments, [string]$directory) {
    Start-Process -FilePath $binary -ArgumentList $arguments -WorkingDirectory $directory -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logRoot "$name.out.log") `
        -RedirectStandardError (Join-Path $logRoot "$name.err.log")
}

function Wait-Endpoint([string]$url, [int]$port, [System.Diagnostics.Process]$process) {
    $deadline = (Get-Date).AddSeconds(60)
    do {
        if ($process.HasExited) { throw "Server exited before $url became ready. See $logRoot." }
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 3
            if ($response.StatusCode -eq 200) {
                $socket = Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort $port -State Listen |
                    Select-Object -First 1
                return [System.Diagnostics.Process]::GetProcessById($socket.OwningProcess)
            }
        } catch {
            Start-Sleep -Milliseconds 400
        }
    } while ((Get-Date) -lt $deadline)
    throw "Server did not answer $url. See $logRoot."
}

Push-Location -LiteralPath $projectRoot
try {
    $uv = (Get-Command uv -CommandType Application).Source
    $node = (Get-Command node -CommandType Application).Source
    $occupied = Get-NetTCPConnection -LocalPort 3020,8020 -State Listen -ErrorAction SilentlyContinue
    if ($occupied) { throw "A service is already listening on port $($occupied[0].LocalPort)." }
    if (-not $SkipInstall) {
        & $uv sync --locked
        Assert-ExitCode 'uv sync'
        Push-Location -LiteralPath $webRoot
        try {
            & npm.cmd ci --no-audit --no-fund
            Assert-ExitCode 'npm ci'
        } finally {
            Pop-Location
        }
    }

    New-Item -ItemType Directory -Path $logRoot -Force | Out-Null
    $env:PYTHONUTF8 = '1'
    $env:MICRO_API_ORIGIN = 'http://127.0.0.1:8020'
    $backend = Start-Server 'backend' $uv @('run', '--locked', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', '8020') $projectRoot
    $processes += $backend
    $listeners += Wait-Endpoint 'http://127.0.0.1:8020/api/health' 8020 $backend
    $frontend = Start-Server 'frontend' $node @('node_modules/next/dist/bin/next', 'dev', '--hostname', '127.0.0.1', '--port', '3020') $webRoot
    $processes += $frontend
    $listeners += Wait-Endpoint 'http://127.0.0.1:3020' 3020 $frontend
    Write-Host 'MicroSynDesign: http://127.0.0.1:3020'
    Write-Host 'Backend API:    http://127.0.0.1:8020/docs'
    Write-Host "Logs: $logRoot"
    Write-Host 'Press Ctrl+C to stop both servers.'
    while (-not $backend.HasExited -and -not $frontend.HasExited) { Start-Sleep -Seconds 1 }
    throw "A server exited. See $logRoot."
} finally {
    foreach ($process in ($listeners + $processes)) {
        try {
            if (-not $process.HasExited) { $process.Kill() }
        } catch [System.InvalidOperationException] {
            # The process exited between the check and the stop request.
        }
    }
    Pop-Location
}
