$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$taskName = "Asphalt8MobileController"
$startupDir = [Environment]::GetFolderPath("Startup")
$vbsPath = Join-Path $startupDir "Asphalt8Controller.vbs"

$pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonw) {
    $pythonExe = (Get-Command python.exe).Source
    $pythonw = Join-Path (Split-Path -Parent $pythonExe) "pythonw.exe"
}
if (-not (Test-Path $pythonw)) {
    throw "Could not find pythonw.exe"
}

# Remove legacy Startup VBS if present to avoid duplicate startup attempts
if (Test-Path $vbsPath) {
    Remove-Item $vbsPath -Force -ErrorAction SilentlyContinue
}

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "-m server.main" -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Description "Asphalt 8 Mobile Controller Background Bridge" -Force | Out-Null
Write-Host "Registered Windows Scheduled Task '$taskName' (runs at logon)." -ForegroundColor Green

# Stop any stale instance so the fresh task starts cleanly with current drivers
$oldPids = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique
foreach ($p in $oldPids) {
    Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Milliseconds 300

Start-ScheduledTask -TaskName $taskName

$listening = $null
for ($i = 0; $i -lt 24; $i++) {
    Start-Sleep -Milliseconds 500
    $listening = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
    if ($listening) { break }
}

if ($listening) {
    Write-Host "Background controller bridge is RUNNING persistently via Task Scheduler (ports 8000/8443 + UDP 8001)." -ForegroundColor Green
} else {
    Write-Host "Task started, but port 8000 is not listening yet; check logs\server.log." -ForegroundColor Yellow
}
