$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$MusePort = 18610
$CanvasPort = 17371
$TimeoutSeconds = 90
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Logs = Join-Path $Root 'canvas-data\logs'
$CanvasLauncher = Join-Path $Root 'canvas-data\start-canvas.bat'
$MuseOut = Join-Path $Logs 'muse2api.out.log'
$MuseErr = Join-Path $Logs 'muse2api.err.log'
$SkipCanvas = $env:MUSE_SKIP_CANVAS -eq '1' -or $args -contains '--no-canvas'
$CheckCanvas = $false

function Test-PortOpen([int]$Port) {
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        $task = $client.ConnectAsync('127.0.0.1', $Port)
        if (-not $task.Wait(400)) { return $false }
        return $client.Connected
    }
    catch {
        return $false
    }
    finally {
        $client.Dispose()
    }
}

function Wait-Http([string]$Url, [int]$Timeout) {
    $deadline = (Get-Date).AddSeconds($Timeout)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 400) {
                return $true
            }
        }
        catch {
        }
        Start-Sleep -Milliseconds 800
    }
    return $false
}

New-Item -ItemType Directory -Force -Path $Logs | Out-Null

if (Test-PortOpen $MusePort) {
    Write-Host "[muse2api] already running on http://127.0.0.1:$MusePort"
}
else {
    if (-not (Test-Path -LiteralPath $Python)) {
        throw "Python virtual environment not found: $Python"
    }
    Write-Host "[muse2api] starting..."
    Start-Process -FilePath $Python `
        -ArgumentList @('-m', 'uvicorn', 'app:app', '--host', '127.0.0.1', '--port', "$MusePort") `
        -WorkingDirectory $Root -WindowStyle Hidden `
        -RedirectStandardOutput $MuseOut -RedirectStandardError $MuseErr
}

if (Test-PortOpen $CanvasPort) {
    Write-Host "[canvas]   already running on http://127.0.0.1:$CanvasPort"
    $CheckCanvas = $true
}
elseif ($SkipCanvas) {
    Write-Host "[canvas]   skipped (--no-canvas); run canvas-data\start-canvas.bat to enable canvas"
}
elseif (-not (Test-Path -LiteralPath $CanvasLauncher)) {
    Write-Host "[canvas]   launcher not found: $CanvasLauncher" -ForegroundColor Yellow
    Write-Host "           muse2api will start without canvas. Canvas commands will fail until installed."
}
else {
    Write-Host "[canvas]   starting..."
    Start-Process -FilePath $CanvasLauncher -WorkingDirectory $Root -WindowStyle Hidden
    $CheckCanvas = $true
}

$museOk = Wait-Http "http://127.0.0.1:$MusePort/healthz" $TimeoutSeconds
if ($SkipCanvas) {
    $canvasOk = $true
}
elseif ($CheckCanvas) {
    $canvasOk = Wait-Http "http://127.0.0.1:$CanvasPort" $TimeoutSeconds
}
else {
    $canvasOk = $false
}

Write-Host ""
Write-Host "Service status:"
Write-Host ("  muse2api : {0}  http://127.0.0.1:{1}" -f $(if ($museOk) { 'OK' } else { 'FAIL' }), $MusePort)
Write-Host ("  canvas   : {0}  http://127.0.0.1:{1}" -f $(if ($canvasOk) { 'OK' } else { 'SKIPPED/FAIL' }), $CanvasPort)
Write-Host ("  studio   : {0}  http://127.0.0.1:{1}/studio" -f $(if ($museOk) { 'OK' } else { 'FAIL' }), $MusePort)
Write-Host ("  logs     : {0}" -f $Logs)

if (-not $museOk) {
    Write-Host "Startup failed: muse2api is required. Check the log files above." -ForegroundColor Red
    exit 1
}

if (-not $canvasOk) {
    Write-Host "muse2api is ready. Canvas is unavailable; muse_studio.py commands work, muse_canvas.py will not." -ForegroundColor Yellow
    exit 0
}

Write-Host "All services are ready."
