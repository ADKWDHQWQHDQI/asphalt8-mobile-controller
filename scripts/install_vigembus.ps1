$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$driverDir = Join-Path $repoRoot "drivers"
New-Item -ItemType Directory -Force -Path $driverDir | Out-Null

$installer = Join-Path $driverDir "ViGEmBus_1.22.0_x64_x86_arm64.exe"
$url = "https://github.com/nefarius/ViGEmBus/releases/download/v1.22.0/ViGEmBus_1.22.0_x64_x86_arm64.exe"
$expectedSha256 = "89220A7865076B342892F98865F3499FB7C4CFD673159E89D352C360FD014C6A"

$installed = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -match "Nefarius Virtual Gamepad Emulation Bus" }

if ($installed) {
    Write-Host "ViGEmBus already installed: $($installed.DisplayName) v$($installed.DisplayVersion)" -ForegroundColor Green
} else {
    if (-not (Test-Path $installer)) {
        Write-Host "Downloading official ViGEmBus v1.22.0..." -ForegroundColor Cyan
        Invoke-WebRequest -Uri $url -OutFile $installer
    }
    $hash = (Get-FileHash $installer -Algorithm SHA256).Hash
    if ($hash -ne $expectedSha256) {
        throw "Installer SHA256 mismatch: $hash != $expectedSha256"
    }
    $sig = Get-AuthenticodeSignature $installer
    if ($sig.Status -ne "Valid") {
        throw "Installer Authenticode signature is not valid: $($sig.Status)"
    }
    Write-Host "Verified signature & SHA256: $($sig.SignerCertificate.Subject)" -ForegroundColor Green
    Write-Host "Launching ViGEmBus v1.22.0 installer (accept UAC prompt if shown)..." -ForegroundColor Yellow
    try {
        $proc = Start-Process -FilePath $installer -Verb RunAs -Wait -PassThru
        if ($proc.ExitCode -ne 0) {
            throw "ViGEmBus installer exited with code $($proc.ExitCode)"
        }
        Write-Host "ViGEmBus v1.22.0 installed successfully." -ForegroundColor Green
    } catch {
        Write-Host "Could not launch elevated UAC prompt from this shell: $($_.Exception.Message)" -ForegroundColor Red
        Write-Host "Please double-click '$installer' directly in Windows Explorer to finish installing the driver." -ForegroundColor Yellow
    }
}

Write-Host "Installing Python dependencies..." -ForegroundColor Cyan
$env:VGAMEPAD_SKIP_VIGEMBUS_INSTALL = "true"
python -m pip install -r (Join-Path $repoRoot "requirements.txt")
