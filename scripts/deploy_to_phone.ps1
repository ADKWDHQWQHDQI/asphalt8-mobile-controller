param(
    [string]$WirelessTarget = ""
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$apk = Join-Path $repoRoot "dist\Asphalt8Controller.apk"

if (-not (Test-Path $apk)) {
    & (Join-Path $repoRoot "android-app\build_apk.ps1")
}

$adb = (Get-Command adb -ErrorAction SilentlyContinue).Source
if (-not $adb) {
    $adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
}
if (-not (Test-Path $adb)) {
    throw "adb.exe not found."
}

if ($WirelessTarget) {
    Write-Host "Connecting via Wireless ADB to $WirelessTarget..." -ForegroundColor Cyan
    & $adb connect $WirelessTarget
}

$raw = & $adb devices
$devices = @()
foreach ($line in ($raw -split "`n" | Select-Object -Skip 1)) {
    if ($line -match "^\s*(\S+)\s+device\s*$") {
        $devices += $matches[1]
    }
}

if ($devices.Count -eq 0) {
    Write-Host ""
    Write-Host "No active ADB phone detected yet!" -ForegroundColor Yellow
    Write-Host "On your Vivo V23 5G:" -ForegroundColor White
    Write-Host "  1. Use a USB data cable (not charge-only)." -ForegroundColor Gray
    Write-Host "  2. Pull down the USB notification and switch from 'Charging' to 'File Transfer / Android Auto'." -ForegroundColor Gray
    Write-Host "  3. Enable Developer Options -> 'USB debugging' (and 'USB debugging (Security settings)' if shown)." -ForegroundColor Gray
    Write-Host "  4. Accept the 'Allow USB debugging' popup on your phone screen." -ForegroundColor Gray
    Write-Host "  OR pass Wireless Debugging IP:port -> .\scripts\deploy_to_phone.ps1 -WirelessTarget 10.0.x.x:port" -ForegroundColor Cyan
    exit 1
}

$serial = $devices[0]
Write-Host "Deploying Asphalt8Controller.apk to $serial..." -ForegroundColor Cyan
& $adb -s $serial install -r $apk
& $adb -s $serial reverse tcp:8000 tcp:8000
& $adb -s $serial shell am start -n "com.asphalt8.controller/.MainActivity"
Write-Host "Done! App installed, USB reverse tunnel active, and controller launched on your phone." -ForegroundColor Green
