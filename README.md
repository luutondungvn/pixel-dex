# Pixel DeX — Samsung DeX–Like Desktop for Pixel 6 (Android 16)

A Windows PC + Android 16 companion setup giving **Google Pixel 6** (non-root) a Samsung DeX–style desktop over **USB** and **Wi-Fi**, bypassing Pixel 6's lack of hardware USB-C DisplayPort Alt Mode.

## Features
- **Crisp 1:1 Streaming (`scrcpy 5.2`):** Auto-matches your monitor's exact working area (`Auto 1:1` borderless, zero fractional scaling blur), hardware **H.265 (`40M`–`80M`)**, **Full-Range BT.709 color**, **200 DPI**, **Direct3D11**.
- **USB Auto-Launch + 1-Click Wi-Fi Mode:** Auto-starts when Pixel 6 plugs in; switches to Wi-Fi ADB (`tcpip 5555`) with automatic IP detection.
- **Custom Android 16 `PixelDeXLauncher` APK (`SECONDARY_HOME`):**
  - Desktop icon grid & right-click pin/unpin (never touches phone's main launcher)
  - Cascading floating freeform windows (works with Android 16 native Desktop Experience titlebars)
  - **Movable Navigation Buttons (`Back` / `Home` / `Recents`)** and **Movable App Deck** (`Left` / `Center` / `Right` via Quick Settings or taskbar right-click)
  - Searchable App Drawer, Quick Settings, Live Notification Center, Wi-Fi / Battery / Clock tray
- **Bidirectional Integration:** Opus audio on PC (toggleable), synced clipboard, drag-and-drop **PC → Phone** (files & folders to `/sdcard/Download/FromPC`), **Phone → PC** via `Send to PC (Pixel DeX)` share sheet & auto-pull from `/sdcard/Download/ToPC` + built-in Phone File Browser.
- **Works While Phone Screen Is Off / Locked (After First Unlock).**

## Quick Start on a New Windows PC
1. Clone this repository:
   ```powershell
   git clone https://github.com/luutondungvn/pixel-dex.git
   cd pixel-dex
   ```
2. Run the bootstrap script once (installs Python deps + downloads portable `scrcpy`):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup_pc.ps1
   ```
3. Plug in Pixel 6 (USB Debugging ON) and launch:
   - Silent GUI: double-click **`PixelDeX.vbs`**
   - Console GUI: run **`PixelDeX.bat`**

## Rebuilding & Installing the Android Companion APK
Requires Java 17 + Android SDK `android-36`:
```powershell
cd android\PixelDeXLauncher
.\gradlew.bat assembleDebug
adb install -r app\build\outputs\apk\debug\app-debug.apk
adb shell appops set com.pixeldex.launcher GET_USAGE_STATS allow
adb shell cmd notification allow_listener com.pixeldex.launcher/com.pixeldex.launcher.DexNotificationListener
adb shell settings put secure enabled_accessibility_services com.pixeldex.launcher/com.pixeldex.launcher.DexAccessibilityService
adb shell settings put secure accessibility_enabled 1
```

## One-Time Android 16 Desktop Windowing Setup (Pixel 6)
```powershell
adb shell settings put global override_desktop_experience_features 1
adb shell settings put global force_desktop_mode_on_external_displays 1
adb shell settings put global force_resizable_activities 1
adb shell settings put global enable_non_resizable_multi_window 1
adb shell settings put global enable_freeform_support 1
adb reboot
```

## Resuming in Antigravity on Another PC
Clone this repo and tell Antigravity:
> *"Read `MEMORY/HANDOFF.md` and `MEMORY/PROJECT.md`, run `setup_pc.ps1`, and resume from there."*
