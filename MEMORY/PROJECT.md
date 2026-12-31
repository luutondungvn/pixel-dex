# PROJECT — Android Dex (Pixel 6 Android 16)

## Goal
Samsung DeX–like desktop experience on Windows PC (USB + Wi-Fi, 1080p) for Google Pixel 6 running Android 16 (Project Infinity-X 3.12, non-root).

## Code Map
- `PixelDeX.bat` / `PixelDeX.vbs` — One-click Windows launchers (console / silent GUI).
- `pc/config.py` — Tool discovery (`scrcpy.exe`, `adb.exe`) & JSON config (`pc/pixel_dex_config.json`).
- `pc/adb_helper.py` — Hidden-window ADB wrapper: device discovery, Wi-Fi `tcpip 5555`, desktop flags, battery, screenshot, PC→Phone push, Phone→PC file browser & `/sdcard/Download/ToPC` auto-pull.
- `pc/scrcpy_manager.py` — `scrcpy 5.2 --new-display` lifecycle, virtual display ID parser, auto-wakeup.
- `pc/pixel_dex.py` — Dark DeX-inspired Windows GUI, system tray (`pystray`), USB auto-launch watcher, drag-and-drop file bridge (`windnd`), Phone file browser.
- `pc/test_smoke.py` — Automated 5-check smoke suite.
- `android/PixelDeXLauncher/` — Kotlin Android 16 companion APK (`com.pixeldex.launcher`):
  - `DesktopActivity.kt`: `SECONDARY_HOME` DeX desktop (icon grid, bottom taskbar, searchable App Drawer, Quick Panel, Notification Panel, Send-to-PC button, Wi-Fi/Battery/Clock).
  - `FreeformLauncher.kt`: Cascading freeform floating window launcher (`WINDOWING_MODE_FREEFORM = 5`) on virtual display.
  - `SendToPcActivity.kt` + `ToPcExporter.kt`: System Share target copying files into `Download/ToPC` via `MediaStore.Downloads` (no `MANAGE_EXTERNAL_STORAGE`).
  - `DexNotificationListener.kt`: Live taskbar notifications.
- `tools/scrcpy/scrcpy-win64-v5.2/` — Portable `scrcpy 5.2` + `adb`.

## Build
- **Windows PC:** `python pc\test_smoke.py` (no build step; run via `PixelDeX.vbs` or `PixelDeX.bat`).
- **Android APK:** `cd android\PixelDeXLauncher; .\gradlew.bat assembleDebug` → `app\build\outputs\apk\debug\app-debug.apk`.
