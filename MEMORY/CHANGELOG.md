# CHANGELOG

## v1.9 (2026-12-31)
- Added Bluetooth icon (`ic_bluetooth.xml` / `bluetoothIcon`) to the bottom-right taskbar system tray next to Wi-Fi (`activity_desktop.xml`, `DesktopActivity.kt`, `DexThemeStyler` tinting): left-click opens Quick Settings & refreshes Bluetooth state; right-click / long-press opens Bluetooth Devices settings.
- Added Bluetooth toggle switch, live status (`Off` / `On` / `Connected` / active device), and `Bluetooth Devices` button to Quick Settings (`activity_desktop.xml`, `DesktopActivity.kt`, `AndroidManifest.xml`).
- Added `BLUETOOTH_TOGGLE` / `BLUETOOTH_STATUS` ADB bridge (`DexBridge.kt`, `pc/scrcpy_manager.py`, `pc/adb_helper.py`) and parser unit tests (`pc/test_smoke.py`).

## v1.8 (2026-12-31)
- Added independent built-in keyboard (`DexImeService.kt` + `TelexEngine.kt`, `EN` / `VI` Telex Unicode matching Gboard/Gapps NFC standard, zero soft keyboard popup, `Ctrl+Space` global toggle) completely decoupled from PC system IME (`EVKey64` / UniKey / Windows IME).
- Added `EN` / `VI` toggle pill right next to the Wi-Fi icon in the bottom-right taskbar + `Input language` segmented selector in Quick Settings (`DesktopActivity.kt`, `activity_desktop.xml`, `AppModel.kt`, `DexBridge.kt`).
- Added Windows `ScrcpyImeGuard` (`pc/ime_guard.py`, stdlib `WH_KEYBOARD_LL` + `ImmAssociateContextEx`) that intercepts typing keys only when `scrcpy.exe` is focused, blocks injected `VK_PACKET` from `EVKey64`/UniKey, and forwards clean raw US keys to `scrcpy`.
- Added automatic `activate_dex_ime` / `restore_ime` lifecycle in `AdbHelper` + `ScrcpyManager`.

## v1.7.1 (2026-12-31)
- Replaced Android 16 empty `windowsOnAllDisplays` navigation with PC→Android window bar sync: PC `ScrcpyManager._window_sync_loop` polls `list_display_tasks()` every 0.35s, broadcasts visible apps above `com.pixeldex.launcher` via `ACTION_WINDOWS_SYNC` (`pkg:l,t,r,b` spec), and snaps immediately on `SYNC_WINDOWS` / close / resize / maximize. `DexBridge.requestWindowSync()` added and called on app launch and theme refresh.
- Added `FreeformLauncher.TASKBAR_CLEARANCE_DP = 68` for maximized/floating window bounds and Liquid Glass taskbar clearance in `DexNavOverlay.syncWindowBars`, plus `addView`/`updateViewLayout` failure logging.
- Verified: PC smoke `8/8` PASS, `gradlew.bat assembleDebug` BUILD SUCCESSFUL.

## v1.7 (2026-12-31)
- Fixed small centered desktop screen (`[269,113][1651,890]` on black bars): `AdbHelper.maximize_launcher_on_display()` launches/resizes `DesktopActivity` to fullscreen `[0,0][W,H]` after enabling virtual display freeform mode, backed by `FreeformLauncher.bringDesktopHome()` full bounds and `DesktopActivity` self-healing layout check.
- Added per-window **Minimize / Fullscreen-Restore / Close** (`—` `□`/`❐` `✕`) draggable titlebar overlay for every open app window (`DexAccessibilityService` `flagRetrieveInteractiveWindows` + `DexNavOverlay.syncWindowBars` + `DexBridge.kt` → PC ADB bridge `RESIZE_TASK` / `CLOSE_APP` / `CLOSE_ALL`), plus per-app `✕` and `Close All` in Recents popup and taskbar context menus.
- Fixed PC keyboard typing not reaching Messenger / virtual-display apps: switched `keyboard_mode` default and local config from `uhid` to `sdk`, and removed focus-stealing `bringDesktopHome()` timer in `DesktopActivity.onStop()`.
- Added **Wi-Fi toggle + live SSID + Wi-Fi Networks** button in Quick Settings (via ADB `svc wifi` with wireless-DeX disconnect confirmation guard) and clickable taskbar Wi-Fi icon.
- Performance & QC optimizations: async cached `AppRepository.loadApps`, one-time boot marker for `am compat` overrides, automatic `16M` wireless bitrate cap, `i-frame-interval=2`, `--audio-buffer=30`, reduced streaming battery polling, paused WebView2 polling while minimized to tray, wider `104dp` desktop icons, and unused import cleanup.

## v1.6.1 (2026-12-31)
- Fixed Facebook opening vertically from `PixelDeXLauncher`: added `wm set-display-windowing-mode -d <display_id> 5` in `pc/adb_helper.py` (`configure_virtual_display`) so the virtual display itself runs in Freeform mode (Android 16 ignores `setLaunchWindowingMode(5)` from unprivileged apps when the display is in `fullscreen` mode).

## v1.6 (2026-12-31)
- Fixed right-click causing black screen / stuck DeX display:
  - Added `--mouse-bind=++++:bhsn` in `pc/scrcpy_manager.py` so right-click forwards to Android (opens context menus) and **Shift+Right-click** triggers Back.
  - Replaced deprecated `onBackPressed()` with always-enabled `OnBackPressedCallback` in `DesktopActivity.kt` (Android 16 predictive back compatibility), stopped taskbar Back button from firing global `BACK` on desktop, and added `onStop()` safety net backed by `FreeformLauncher.lastLaunchAt`.

## v1.5 (2026-12-31)
- Fixed duplicate navigation/taskbars: added `--no-vd-system-decorations` in `scrcpy_manager.py` (removes Android's duplicate system `Taskbar` & `StatusBar` and eliminates `launcher3` virtual-display crashes) and merged `DesktopActivity`'s taskbar + `DexNavOverlay` into **ONE single fixed, pinned, always-on-top bottom taskbar** (`PixelDeXPinnedTaskbar`) with live clock/battery/notifications/theme sync, overlay Recent Apps strip, and reserved `56dp` bottom clearance in `FreeformLauncher.kt`.

## v1.4 (2026-12-31)
- Installed JDK 17 (`D:\Android\jdk-17`), Android SDK `android-36` (`D:\Android\Sdk`), and Gradle cache (`D:\Android\.gradle`); updated `setup_pc.ps1` to detect `D:\Android\Sdk`.
- Fixed Windows WebView2 app freeze: replaced synchronous cross-thread `evaluate_js()` with 500ms non-blocking `poll_updates()` delta polling and 16× faster downscaled single-pass `refraction.js`.
- Fixed Facebook & portrait-locked apps opening vertically: `FreeformLauncher.kt` launches Fullscreen mode in maximized `WINDOWING_MODE_FREEFORM` landscape bounds (bypassing Android 16 portrait letterboxing) and removes `FLAG_ACTIVITY_LAUNCH_ADJACENT`; `adb_helper.py` + `scrcpy_manager.py` configure `wm set-ignore-orientation-request`, `wm set-multi-window-config`, `am compat`, and auto-grant overlay/accessibility permissions.
- Added always-on-top `DexNavOverlay.kt` floating navigation bar (`Back` · `Home` · `Recent Apps` · `Collapse`, styled in Material You / Liquid Glass) visible over all fullscreen apps on the DeX virtual display; replaced stock `launcher3` Overview trigger on desktop taskbar with crash-free recent-apps menu.
- Built and installed `PixelDeXLauncher` APK on Pixel 6 with zero crashes verified.

## v1.3 (2026-12-31)
- Redesigned **Windows PC client** on native Edge WebView2 (`pywebview` + `pc/ui/`) with 1-click interchangeable **Material You (M3)** (4 dynamic tonal seeds + Dark/Light) and **Apple Liquid Glass** (real Chromium SVG rim refraction, specular sheen, diagonal bevel rim, two-layer chrome/content separation, reduced-transparency/motion fallbacks), 4-destination Navigation Rail (`Desktop`, `Wireless`, `File Transfer`, `Activity Log`), and live PC→Android theme sync broadcast.
- Redesigned **Android `PixelDeXLauncher`** (`DexThemeStyler.kt`, `AppModel.kt`, `DesktopActivity.kt`, `activity_desktop.xml`) with interchangeable **Material You** (live API 33+ wallpaper dynamic colors) and **Liquid Glass** (floating capsule taskbar + specular glass panels), Dark/Light switcher in Quick Settings & taskbar right-click menu, and contrast-safe adapters.

## v1.2 (2026-12-31)
- Added full wireless support for **Windows Mobile Hotspot** (`192.168.137.*`) and **same Wi-Fi LAN**:
  - Auto-discovery via Android 11–16 mDNS (`_adb-tls-connect._tcp` / `_adb._tcp`), Windows Hotspot ARP (`static` + `dynamic` client entries), saved IP, and LAN ARP neighbors with parallel `1.8s` TCP probing + stale `offline` Wi-Fi pruning.
  - Cable-free **Pair Wireless** dialog (`adb pair IP:Port CODE` with mDNS/Hotspot IP pre-fill), **Scan & Connect**, `IP:Port` input support, `Hotspot Connected` badge, `Auto-Connect Wi-Fi / Windows Hotspot`, `Auto-Launch on Wi-Fi`, `Prefer Wireless Over USB`, `8M`/`12M` bitrate presets, and seamless USB→Wi-Fi stream switch.
  - Fixed mDNS TLS serials (`._adb-tls-connect._tcp`) being misclassified as USB.

## v1.1 (2026-12-31)
- Fixed blurry 1080p stream: added Win32 DPI-aware `Auto 1:1` workarea resolution (`1860x1080` borderless 1:1 pixel match, zero fractional downscale), upgraded defaults to hardware **H.265 (`h265`) @ `40M`**, **200 DPI**, **Full-Range BT.709 color (`i-frame-interval=1,color-range=1,color-standard=1`)**, and **Direct3D11** rendering; added Codec/Bitrate/FPS/Borderless/Full-Range controls in PC UI.
- Added working **Back / Home / Recents** navigation buttons (`DexAccessibilityService` enabled via ADB) and **movable Left / Center / Right positioning** for BOTH **Navigation Buttons** and **App Deck** (via Quick Settings segmented buttons or right-clicking the taskbar; App Drawer aligns above App Deck automatically).

## v1.0 (2026-12-31)
- Enabled native Android 16 Desktop Experience on Pixel 6 (`override_desktop_experience_features=1` + reboot verified).
- Built Windows **Pixel DeX** client (`pc/` + `PixelDeX.vbs` / `PixelDeX.bat`) with USB auto-launch, Wi-Fi switch/connect, 1080p/DPI/audio/screen-off/screenshot controls, drag-and-drop PC→Phone push, Phone→PC file browser + `ToPC` auto-pull, and system tray.
- Built & installed Android 16 **PixelDeXLauncher** APK (`com.pixeldex.launcher`) with DeX desktop icon grid, bottom taskbar, searchable App Drawer, cascading freeform window launcher, Quick Settings, Notification Center, and `Send to PC (Pixel DeX)` share target.
- Fixed `dumpsys battery` parsing bug (`level:` exact prefix match) and `config.py` / `test_smoke.py` compatibility.
