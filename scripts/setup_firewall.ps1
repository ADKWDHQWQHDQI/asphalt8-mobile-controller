$ErrorActionPreference = "Stop"

$rules = @(
    @{ Name = "Asphalt8 Controller HTTP (8000)"; Proto = "TCP"; Port = 8000 },
    @{ Name = "Asphalt8 Controller HTTPS (8443)"; Proto = "TCP"; Port = 8443 },
    @{ Name = "Asphalt8 Controller UDP Discovery (8001)"; Proto = "UDP"; Port = 8001 }
)

$cmdLines = $rules | ForEach-Object {
    "New-NetFirewallRule -DisplayName '$($_.Name)' -Direction Inbound -Protocol $($_.Proto) -LocalPort $($_.Port) -Action Allow -Profile Any -ErrorAction SilentlyContinue | Out-Null"
}
$script = $cmdLines -join "; "

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($isAdmin) {
    Invoke-Expression $script
} else {
    Start-Process powershell -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", $script -Verb RunAs -Wait
}

Write-Host "Firewall rules configured for ports 8000 and 8443." -ForegroundColor Green
