$ErrorActionPreference = "SilentlyContinue"

$taskName = "Asphalt8MobileController"
Stop-ScheduledTask -TaskName $taskName
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false

$startupDir = [Environment]::GetFolderPath("Startup")
$vbsPath = Join-Path $startupDir "Asphalt8Controller.vbs"
if (Test-Path $vbsPath) {
    Remove-Item $vbsPath -Force
    Write-Host "Removed Startup entry: $vbsPath" -ForegroundColor Green
}

$pids = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique
foreach ($procId in $pids) {
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
    Write-Host "Stopped background controller server PID $procId" -ForegroundColor Yellow
}
