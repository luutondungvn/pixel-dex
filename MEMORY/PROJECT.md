# PROJECT — Android Dex (Pixel 6 Android 16)

## Goal
Samsung DeX–like desktop experience on Windows PC (USB + Wi-Fi, 1080p) for Google Pixel 6 running Android 16 (Project Infinity-X 3.12, non-root).

## Code Map
- `PixelDeX.bat` / `PixelDeX.vbs` — One-click Windows launchers (console / silent GUI).
- `pc/config.py` — Tool discovery (`scrcpy.exe`, `adb.exe`) & JSON config (`pc/pixel_dex_config.json`).
- `pc/adb_helper.py` — Hidden-window ADB wrapper: device discovery, Wi-Fi `tcpip 5555`, desktop flags, battery, screenshot, PC→Phone push, Phone→PC file browser & `/sdcard/Download/ToPC` auto-pull.
- `pc/scrcpy_manager.py` — `scrcpy 5.2 --new-display` lifecycle, virtual display ID parser, ADB control bridge, window bar sync, auto-wakeup.
- `pc/ime_guard.py` — Pure stdlib Win32 `WH_KEYBOARD_LL` guard isolating `scrcpy.exe` from PC IMEs (`EVKey`/`UniKey`/Windows IME).
- `pc/pixel_dex.py` + `pc/ui/` — Native Edge WebView2 (`pywebview`) Windows GUI with live interchangeable **Material You (M3)** & **Apple Liquid Glass** (`index.html`, `styles.css`, `refraction.js`, `app.js`), system tray (`pystray`), USB/Hotspot/Wi-Fi watchers, drag-and-drop file bridge, Phone file browser, and ADB theme sync.
- `pc/test_smoke.py` — Automated 7-check smoke suite (syntax, imports, config, tools, ADB, wireless helpers, WebView2 dual-theme UI).
- `android/PixelDeXLauncher/` — Kotlin Android 16 companion APK (`com.pixeldex.launcher`):
  - `DesktopActivity.kt`: `SECONDARY_HOME` DeX desktop (icon grid, movable bottom taskbar, searchable App Drawer, Quick Panel with Material You / Liquid Glass & Dark/Light switchers, Notification Panel, Send-to-PC button, Wi-Fi/Battery/Clock, `ACTION_SET_THEME` sync receiver).
  - `DexThemeStyler.kt`: Semantic dual-theme token & drawable builder (Material You dynamic wallpaper colors + Liquid Glass floating capsule taskbar & specular glass panels).
  - `DexBridge.kt`: Structured `PixelDeXCmd` logcat bridge to PC ADB shell for `CLOSE_APP`, `CLOSE_ALL`, `RESIZE_TASK`, `MAXIMIZE_DESKTOP`, and `WIFI_TOGGLE`/`WIFI_STATUS`.
  - `DexNavOverlay.kt` + `DexAccessibilityService.kt`: Single pinned bottom taskbar, Recents popup with per-app Close & Close All, and per-window draggable Minimize/Fullscreen/Close titlebar overlays.
  - `FreeformLauncher.kt`: Cascading freeform floating & maximized window launcher (`36dp` top bar + `56dp` bottom taskbar clearance) on virtual display.
  - `SendToPcActivity.kt` + `ToPcExporter.kt`: System Share target copying files into `Download/ToPC` via `MediaStore.Downloads` (no `MANAGE_EXTERNAL_STORAGE`).
  - `DexNotificationListener.kt`: Live taskbar notifications.
- `tools/scrcpy/scrcpy-win64-v5.2/` — Portable `scrcpy 5.2` + `adb`.

## Build
- **Windows PC:** `python pc\test_smoke.py` (no build step; run via `PixelDeX.vbs` or `PixelDeX.bat`).
- **Android APK:** `cd android\PixelDeXLauncher; .\gradlew.bat assembleDebug` → `app\build\outputs\apk\debug\app-debug.apk`.
