$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

$env:PYTHONPATH = $PSScriptRoot
$httpPort = if ($env:ASPHALT_HTTP_PORT) { $env:ASPHALT_HTTP_PORT } else { "8000" }
$httpsPort = if ($env:ASPHALT_HTTPS_PORT) { $env:ASPHALT_HTTPS_PORT } else { "8443" }

# Check ViGEmBus driver
$vigem = Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match "ViGEm" }
if (-not $vigem) {
    Write-Host "[!] ViGEmBus driver not detected yet. Server will run in Simulation mode until you run scripts\install_vigembus.ps1" -ForegroundColor Yellow
} else {
    Write-Host "[OK] ViGEmBus driver active: $($vigem.FriendlyName)" -ForegroundColor Green
}

# Set up USB ADB reverse automatically if an Android device is attached
if (Get-Command adb -ErrorAction SilentlyContinue) {
    $devices = (& adb devices) | Select-String "\tdevice$"
    if ($devices) {
        & adb reverse "tcp:$httpPort" "tcp:$httpPort" | Out-Null
        Write-Host "[OK] Android USB detected -> adb reverse active at http://localhost:$httpPort/" -ForegroundColor Green
    }
}

$lanIp = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notmatch '^(127\.|169\.254\.)' } | Select-Object -First 1 -ExpandProperty IPAddress)
Write-Host ""
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  Asphalt 8 Mobile Controller Server" -ForegroundColor Cyan
Write-Host "  PC Dashboard (QR + Telemetry): http://localhost:$httpPort/pc" -ForegroundColor White
if ($lanIp) {
    Write-Host "  Android Wi-Fi Setup (CA + QR): http://${lanIp}:$httpPort/pair" -ForegroundColor White
    Write-Host "  Android Wi-Fi HTTPS Direct:    https://${lanIp}:$httpsPort/" -ForegroundColor White
}
Write-Host "  Android USB (adb reverse):     http://localhost:$httpPort/" -ForegroundColor White
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host ""

Start-Process "http://localhost:$httpPort/pc" | Out-Null
python -m server.main
