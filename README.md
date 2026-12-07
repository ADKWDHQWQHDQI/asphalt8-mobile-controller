# Asphalt 8 Mobile Controller (Phone -> Windows Xbox 360 Bridge)

Turn your mobile phone into a low-latency wireless (Wi-Fi) or USB racing controller for **Asphalt 8: Airborne** on Windows 10/11 (Microsoft Store or Steam). The PC bridge emulates a native **Xbox 360 Controller** via **ViGEmBus** (`XInput` / `Windows.Gaming.Input`), giving smooth 16-bit analog steering instead of choppy binary keyboard keys.

---

## Features

* **Mode 1 — Gyro Steering:** Tilt-to-steer (`TYPE_GAME_ROTATION_VECTOR` in the Android app, `DeviceOrientationEvent` in the Web UI) with 1-tap **Recenter / Zero Gyro**.
* **Mode 2 — On-Screen Steering Wheel:** Interactive steering wheel supporting **Circular Wheel Twist** or **Horizontal Thumb Drag** with smooth auto-center spring on release.
* **Mode 3 — Touch Pad / Analog Slider:** Left/right touch paddles plus a horizontal analog slider.
* **Live Sensitivity & Curve Engine:** Adjustable **Sensitivity** (`0.3x–2.2x`), **Max Lock Angle** (`15°–150°`), **Center Deadzone**, **Response Curve ($\gamma$)**, **EMA Smoothing Filter**, **Wheel Auto-Return Speed**, **Axis Invert**, and **Auto-Accelerate vs Manual Gas**.
* **Multi-Touch Driving Controls:** Independent multi-touch **NITRO**, **BRAKE / DRIFT**, optional **GAS**, **CAM (Y)**, **RESPAWN**, and **PAUSE** with selectable Asphalt 8 Xbox layouts (`Type A`, `Type B`, `Bumper Arcade`).
* **Zero-Touch Auto-Connect:**
  * **PC Background Service:** Silent Windows logon Scheduled Task (`Asphalt8MobileController`) watches for `Asphalt8.exe` and auto-forwards USB `adb reverse`.
  * **Android App Auto-Discovery:** Tries USB (`127.0.0.1:8000`) -> Wi-Fi UDP broadcast (`8001`) -> cached/manual PC IP automatically.
  * **Safety Watchdog:** Automatically centers steering and releases buttons within `250 ms` if the connection drops.

---

## Requirements on a New System

* **PC OS:** Windows 10 or Windows 11 (x64). *(`ViGEmBus` is a Windows kernel driver; macOS/Linux are not supported.)*
* **Python:** Python 3.10+ installed on PATH (including `pythonw.exe` on Windows).
* **Mobile Device:**
  * **Android 8.0+:** Uses either the native Android app (`A8 Controller`, built from `android-app/`) or the browser Web Controller (`web/`).
  * **iPhone / iPad:** Uses the built-in HTTPS Web Controller (`web/`).
* **For Building the Native Android APK (`android-app/build_apk.ps1`):** Android SDK (`build-tools`, `platforms\android-*`) + JDK 11+ (or Android Studio's JBR). *If you only use the Web Controller (`web/`) or grab a prebuilt APK from Releases, you do **not** need Android SDK or Java.*

---

## End-User Setup Steps (New PC + New Phone)

### Step 1: Clone the Repository on the PC
```powershell
git clone https://github.com/ADKWDHQWQHDQI/asphalt8-mobile-controller.git
cd asphalt8-mobile-controller
```

### Step 2: Install ViGEmBus v1.22.0 Driver & Python Packages
Run in PowerShell:
```powershell
.\scripts\install_vigembus.ps1
```
What this does (and why):
1. Downloads the official **WHQL-signed ViGEmBus v1.22.0** installer from Nefarius GitHub Releases (`drivers\ViGEmBus_1.22.0_x64_x86_arm64.exe`), verifies its SHA-256 hash and digital signature (works with Windows 11 Memory Integrity / HVCI enabled), and pops a **Windows UAC prompt** — click **Yes** and finish the setup wizard.
2. Sets `$env:VGAMEPAD_SKIP_VIGEMBUS_INSTALL = "true"` (so `pip` does not attempt to downgrade to the legacy `1.17.333` MSI bundled in `vgamepad`) and installs all Python dependencies from `requirements.txt`.

### Step 3: Allow Firewall Ports for Wireless Play
Run in PowerShell (accept the UAC prompt):
```powershell
.\scripts\setup_firewall.ps1
```
This opens inbound **TCP `8000`** (WebSocket/HTTP), **TCP `8443`** (HTTPS Web UI), and **UDP `8001`** (LAN auto-discovery) on Windows Defender Firewall.

### Step 4: Start the PC Bridge (Choose Auto-Start or Manual)
* **Option A — Automatic (Recommended):** Runs silently in the background now and every time you sign in to Windows:
  ```powershell
  .\scripts\install_autostart.ps1
  ```
  *(To disable auto-start later, run `.\scripts\uninstall_autostart.ps1`.)*
* **Option B — Manual:** Double-click `start_controller.bat` (or run `.\start_controller.ps1`) whenever you want to play.

Open `http://localhost:8000/pc` in your PC browser to confirm **ViGEmBus Ready** (`Xbox 360 Active`) and see your pairing QR code.

---

### Step 5: Set Up Your Mobile Phone

#### Option 1: Android Native App (Wireless or USB — Recommended)
1. **Build the APK on the PC (if `dist\Asphalt8Controller.apk` is not present):**
   Requires Android SDK (`build-tools`, `platforms\android-*`) and JDK 11+ (auto-detected by the script):
   ```powershell
   .\android-app\build_apk.ps1
   ```
   *(This outputs `dist\Asphalt8Controller.apk`.)*
2. **Install the APK onto your phone (pick one method):**
   * **Via Wi-Fi (no `adb` required):** Ensure your phone and PC are on the same Wi-Fi, open `http://localhost:8000/pc` on the PC, scan the **QR: Android APK** code (or browse to `http://<PC-IP>:8000/apk/Asphalt8Controller.apk` on your phone), and install `Asphalt8Controller.apk`.
   * **Via USB (`adb` required):** Enable **Developer Options -> USB Debugging** on your phone, plug in a USB data cable (switch phone USB mode from *Charging* to *File Transfer*), accept the *Allow USB debugging* prompt, and run:
     ```powershell
     .\scripts\deploy_to_phone.ps1
     ```
3. **Connect & Play:**
   * Open **A8 Controller** on your phone and **Asphalt 8** on your PC.
   * On home Wi-Fi or a mobile hotspot, UDP discovery connects automatically in ~1 second.
   * **Corporate / Office Wi-Fi note:** Enterprise routers often drop UDP broadcasts or isolate Wi-Fi clients. If the phone stays on *Searching PC…*, tap **`⚙`** → enter your PC's IP (shown on `http://localhost:8000/pc`) in **Manual PC IP Override** → tap **Re-scan USB / Wi-Fi PC Now**. If the router blocks client-to-client Wi-Fi entirely, connect your laptop to your **phone's Wi-Fi Hotspot** (or use a USB cable).

#### Option 2: Web Browser Controller (iPhone / Android Fallback without APK)
Mobile browsers require a trusted HTTPS connection for `DeviceOrientationEvent` (gyroscope):
1. On your phone browser, open `http://<PC-IP>:8000/pair` (or scan **QR: Web CA** on `http://localhost:8000/pc`).
2. Tap **Download Local CA Certificate** (`AsphaltControllerCA.crt`).
3. Install & trust the CA certificate on your phone:
   * **Android:** *Settings -> Security -> Encryption & credentials -> Install a certificate -> CA certificate* -> pick `AsphaltControllerCA.crt`.
   * **iPhone:** Install the downloaded profile in *Settings*, then enable full trust under *Settings -> General -> About -> Certificate Trust Settings*.
4. Open `https://<PC-IP>:8443/` and tap **TAP TO START & LOCK LANDSCAPE**.

---

## What Changes May Be Needed on Another System

| Scenario | What to Change |
| :--- | :--- |
| **Different Windows PC / Network** | Nothing in code. Delete `certs/` if copied from another machine so `server/certs.py` generates a fresh local CA/TLS cert for the new PC's IP. Re-run `install_vigembus.ps1`, `setup_firewall.ps1`, and `install_autostart.ps1`. |
| **Building/Recompiling Android APK on another PC** | Run `.\android-app\build_apk.ps1` (if not using the Web UI or a Release APK). It auto-detects `ANDROID_HOME`, newest `build-tools` / `platforms\android-*`, and `JAVA_HOME` / JDK; ensure Android SDK + JDK 11+ are installed. |
| **Game installed from Steam vs Microsoft Store** | Steering and buttons work identically via XInput (`ViGEmBus`). Only the `"Asphalt 8 Active"` badge in `server/auto_watcher.py` checks `IMAGENAME eq Asphalt8.exe`; adjust that executable name if your game binary differs. |
| **Asphalt 8 button bindings feel swapped** | Open `⚙` in the controller UI and switch **Xbox Button Mapping** (`Type A`, `Type B`, or `Bumper Arcade`), and toggle **Auto-Accelerate** to match Asphalt 8's **Settings -> Controls**. |
| **USB `adb` not detected on Vivo / Xiaomi / Oppo** | Use a USB data cable, switch USB mode from *Charging* to *File Transfer*, and enable both *USB debugging* and *USB debugging (Security settings)* if present. |

---

## Recommended Asphalt 8 In-Game Settings

1. Launch **Asphalt 8: Airborne** and confirm the **`GAMEPAD CONNECTED`** popup appears (check **Settings -> Controls** to verify Gamepad is enabled).
2. Set in-game **Steering Sensitivity** around **85%–95%** (lower to **75%–85%** for twitchy S-class cars), then fine-tune comfort using the phone app's **Response Curve ($\gamma$)**, **Max Lock Angle**, and **Deadzone** sliders.
3. Start an actual **race** to test gyro/wheel steering (Left Stick does not navigate garage menus). Tap **Recenter / Zero Gyro** while holding the phone in your natural racing angle.

---

## Running Tests

```powershell
python -m pytest -v
```
