# TEST LOG

## 2026-12-31 — v1.8 Independent Internal Keyboard (EN / VI Telex) & PC IME Guard
- [PASS] Windows smoke suite (`python pc\test_smoke.py`): **8/8 passed** (including `ime_guard.py` + `AdbHelper` IME helpers).
- [PASS] Android APK build (`.\gradlew.bat assembleDebug`): **BUILD SUCCESSFUL** (0 warnings, 0 errors); installed on Pixel 6 (`19011FDF600HG3`).
- [PASS] Live auto-IME lifecycle (`VD_ID=65`): `IME_BEFORE=Gboard` → `IME_WHILE_RUNNING=com.pixeldex.launcher/.DexImeService` → `IME_AFTER_STOP=Gboard`.
- [PASS] Live `ScrcpyImeGuard`: `[ime-guard] active for scrcpy PID ... (PC IME/EVKey bypassed)` and clean stop with zero ctypes errors while `EVKey64.exe` running.
- [PASS] Visual verification (`qc_live_ime_en.png`, `qc_live_ime_vi.png`): crisp `EN` pill / highlighted blue `VI` pill right next to Wi-Fi icon in bottom-right taskbar.
- [PASS] Crash log (`logcat -d -b crash`): **0 crashes**.
- [NOT TESTED] Physical interactive typing in Messenger input box comparing `EVKey64=VI` + `DeX=EN` and `EVKey64=EN` + `DeX=VI` (user to test now in running session).

## 2026-12-31 — v1.7.1 Live Build, Install & End-to-End QC (Pixel 6 `19011FDF600HG3`)
- [PASS] Android APK build (`.\gradlew.bat assembleDebug`): **BUILD SUCCESSFUL**; installed via `adb install -r`; permissions re-granted & `DexAccessibilityService` rebound (`Crashed services:{}`).
- [PASS] Check #1 Fullscreen Desktop (`VD_ID=62`): `display windowing mode=freeform`, `DesktopActivity` fills `[0,0][1920,1080]`, `PixelDeXPinnedTaskbar` `[0,998][1920,1080]` `isOnScreen=true` (visually verified `48 FPS` D3D11).
- [PASS] Check #2 Per-Window Control Bars + Close Single / Close All:
  - `PixelDeXWinBar_com.facebook.orca` `[389,135][1771,180]` (`isOnScreen=true`) aligned pixel-perfectly above Messenger `[389,180][1771,957]`.
  - `PixelDeXWinBar_com.android.settings` `[269,68][1651,113]` (`isOnScreen=true`) aligned pixel-perfectly above Settings `[269,113][1651,890]`.
  - Visually verified `—` Minimize, `□` Fullscreen, `✕` Close buttons in Liquid Glass titlebar (`qc_live_winbar.png`).
  - Bridge `RESIZE_TASK` (`com.facebook.orca` → `(0,45,1920,995)`), `CLOSE_APP` (`com.android.settings`), `CLOSE_ALL` (`BARS_AFTER_CLOSE_ALL: []`) all verified live.
- [PASS] Check #3 SDK Keyboard & Focus Retention: `scrcpy.exe` verified running with `--keyboard=sdk`; Messenger stayed visible/landscape `(269,113,1651,890)` after `3.2s` (no focus steal).
- [PASS] Check #4 Wi-Fi Status & Settings: `WIFI_STATUS` returned `{'enabled': True, 'ssid': '13.Hotspot'}`; `android.settings.WIFI_SETTINGS` opened on VD with its `PixelDeXWinBar`.
- [PASS] Check #5 Crash & Smoke Suite: `logcat -d -b crash` **0 crashes**; `python pc\test_smoke.py` **8/8 passed**.
- [NOT TESTED] Interactive physical typing inside Messenger input field & toggling Wi-Fi off over live wireless DeX (user to verify interactively in running session).

## 2026-12-31 — v1.7 Fullscreen Desktop, Window Chrome, SDK Keyboard, Wi-Fi & QC
- [PASS] Android Kotlin compile check (`.\gradlew.bat compileDebugKotlin`): **BUILD SUCCESSFUL** (APK NOT assembled / NOT installed — awaiting explicit user request).
- [PASS] Windows smoke & bridge unit suite (`python pc\test_smoke.py`): **8/8 passed** (including `am stack list` parser, `cmd wifi status` parser, `keyboard_mode == "sdk"` default).
- [PASS] Live Pixel 6 shell verification: `logcat -d -v raw -T $(date +%s).000 -s PixelDeXCmd:I` (`RC=0`), `am stack list`, `cmd wifi status`, `svc wifi`, `android.settings.WIFI_SETTINGS` / `INTERNET_CONNECTIVITY` intent resolution verified.
- [NOT BUILT / NOT TESTED] `assembleDebug` APK packaging, `adb install -r`, and live end-to-end DeX session test of v1.7 Android UI + bridge actions (pending user request to build & install).

## 2026-12-31 — v1.6.1 Facebook Landscape Fix Verification (Pixel 6 `19011FDF600HG3`)
- [PASS] Live `ScrcpyManager.start()` (`VD_ID=45`): `wm get-display-windowing-mode -d 45` confirmed `display windowing mode=freeform`; `com.facebook.katana/.LoginActivity` launched without `--windowingMode` opened wide landscape (`[269,113][1651,890]`, `isOnScreen=true`).
- [PASS] Windows smoke tests (`python pc\test_smoke.py`): **7/7 passed**.

## 2026-12-31 — v1.6 Right-Click / Predictive Back Fix Verification (Pixel 6 `19011FDF600HG3`)
- [PASS] Android APK build (`.\gradlew.bat assembleDebug`): **BUILD SUCCESSFUL** (32s); installed via `adb install -r`, permissions re-granted (`SYSTEM_ALERT_WINDOW`, `GET_USAGE_STATS`, `DexNotificationListener`, `DexAccessibilityService`).
- [PASS] `scrcpy` launch args: `--mouse-bind=++++:bhsn` confirmed present.
- [PASS] Live `BACK` x2 on Desktop (`VD_ID=42`): `PixelDeXPinnedTaskbar` + `DesktopActivity` remain `isOnScreen=true` (no black screen).
- [PASS] Live Facebook launch → `BACK` x3 (`VD_ID=42`): returns cleanly to `DesktopActivity` + `PixelDeXPinnedTaskbar` (`Facebook` `isOnScreen=false`), `logcat -d -b crash`: **ZERO CRASHES**.
- [PASS] Windows smoke tests (`python pc\test_smoke.py`): **7/7 passed**.

## 2026-12-31 — v1.5 Unified Single Pinned Taskbar Verification (Pixel 6 `192.168.137.106:5555`)
- [PASS] Android APK rebuild (`.\gradlew.bat assembleDebug`): **BUILD SUCCESSFUL** (41s); installed wirelessly via `adb -s 192.168.137.106:5555 install -r`.
- [PASS] Live `dumpsys window windows` (`VD_ID=34` with `--no-vd-system-decorations`): ONLY 3 windows on virtual display — `Window #0 PixelDeXPinnedTaskbar` (`[0,998][1920,1080]`, `isOnScreen=true`), `Window #1 Facebook` (`[269,113][1651,890]`, landscape), `Window #2 DesktopActivity` (`[0,0][1920,1080]`). Zero Android system `Taskbar`/`StatusBar`, zero duplicate bar, `logcat -d -b crash`: **ZERO CRASHES**.
- [PASS] Windows smoke tests (`python pc\test_smoke.py`): **7/7 passed**.

## 2026-12-31 — v1.4 Android SDK, Freeze Fix, Facebook Landscape & Nav Overlay Verification
- [PASS] Installed Temurin JDK 17 (`D:\Android\jdk-17`) + Android SDK `android-36` / `build-tools;35.0.0` & `36.0.0` / `platform-tools` (`D:\Android\Sdk`).
- [PASS] Android APK build (`.\gradlew.bat assembleDebug`): **BUILD SUCCESSFUL** (clean full build + 23s incremental rebuild).
- [PASS] Installed `app-debug.apk` on Pixel 6 (`19011FDF600HG3`) and granted `SYSTEM_ALERT_WINDOW`, `GET_USAGE_STATS`, `DexNotificationListener`, and `DexAccessibilityService`.
- [PASS] Live virtual display verification (`dumpsys window windows`): `PixelDeXNavOverlay` confirmed on-screen (`[779,998][1042,1067]`, `isOnScreen=true`) above Facebook; Freeform mode confirmed true wide landscape (`land`, `w1049dp h622dp`, zero portrait letterbox) on `com.facebook.katana`; `logcat -d -b crash`: **ZERO CRASHES**.
- [PASS] Windows smoke tests (`python pc\test_smoke.py`): **7/7 passed**.

## 2026-12-31 — v1.3 Dual Material You / Liquid Glass UI Verification
- [PASS] Windows smoke & UI asset suite (`python pc\test_smoke.py`): **7/7 passed** (syntax, imports, config round-trip, bundled tools, `adb devices`, wireless helpers, WebView2 Material You & Liquid Glass assets + accessibility fallbacks).
- [PASS] Live Windows Edge WebView2 launch (`python pc\pixel_dex.py`): `Pixel DeX — Android 16 Desktop` + `msedgewebview2` running cleanly with zero startup errors.
- [NOT BUILT / NOT TESTED] Android `PixelDeXLauncher` APK (`DexThemeStyler.kt`, `DesktopActivity.kt`, `AppModel.kt`, `activity_desktop.xml`): coded only — Android SDK not installed on this PC yet (`gradlew assembleDebug` and `adb install` not run).

## 2026-12-31 — v1.2 Wireless Hotspot & Same Wi-Fi Verification (Pixel 6 `19011FDF600HG3`)
- [PASS] Windows smoke & wireless unit tests (`python pc\test_smoke.py`): **6/6 passed** (syntax, imports, config round-trip, bundled tools, `adb devices`, wireless ARP/mDNS/serial/`IP:Port` helpers).
- [PASS] Live wireless auto-discovery over Windows Mobile Hotspot (`discover_and_connect_wifi` with stale `192.168.10.136` config): auto-detected `192.168.137.106:5555` (`Windows Hotspot`), connected & authorized as `Pixel 6`.
- [PASS] Live wireless battery read (`get_battery_info` on `192.168.137.106:5555`): `{'level': 76, 'charging': True}`.
- [PASS] Live wireless `scrcpy 5.2` virtual display launch on `192.168.137.106:5555`: `vd_ready` (`id=15`) reached cleanly and stopped cleanly.
- [PASS] Installed Windows Desktop + Start Menu shortcuts (`Pixel DeX.lnk`) with generated `pixel_dex.ico`, fixed `prefer_wifi` startup discovery (`_device_watch_loop`, `_launch_worker`, `_auto_start_once`), and verified live launch: `pythonw` (`Pixel DeX — Android 16 Desktop`) + `scrcpy` (`Pixel DeX (Hotspot)`).
- [NOT TESTED] Same-Wi-Fi LAN connection (currently on Public café Wi-Fi with AP isolation) and interactive GUI `Pair Wireless` dialog (`adb pair` flow).

## 2026-12-31 — v1.1 Quality & Movable Taskbar Verification (Pixel 6 `19011FDF600HG3`)
- [PASS] Windows smoke tests (`python pc\test_smoke.py`): **5/5 passed**; `WORKAREA=(0,0,1860,1080)`, `SIZE=(1920,1080)`.
- [PASS] Android APK rebuild (`.\gradlew.bat assembleDebug`): **BUILD SUCCESSFUL**; installed via `adb install -r`.
- [PASS] `DexAccessibilityService` enabled via ADB (`enabled_accessibility_services`).
- [PASS] Visual verification (`t10_hq_movable.mp4`, H.265 40M 1860x1080/200 full-range BT.709): razor-sharp text/icons, Back/Home/Recents at Left, App Deck at Center, System Tray + live `7` notification badge at Right, zero logcat crashes.
- [PASS] Live Windows app relaunched (`Pixel DeX` + `scrcpy` both running).

## 2026-12-31 — v1.0 End-to-End Verification (Pixel 6 `19011FDF600HG3`)
- [PASS] Android 16 Desktop Experience post-reboot: `DesktopExperienceFlags Status: enabled`, `enable_taskbar_connected_displays=true`, `status_bar_connected_displays=true`.
- [PASS] Windows smoke tests (`python pc\test_smoke.py`): **5/5 checks passed**.
- [PASS] Android APK build (`.\gradlew.bat assembleDebug`): **BUILD SUCCESSFUL** (`app-debug.apk`, 12.8 MB).
- [PASS] APK install on Pixel 6 (`adb install -r`): **Success**, registered as `SECONDARY_HOME`, `GET_USAGE_STATS` + `DexNotificationListener` granted.
- [PASS] Live virtual display render (`t8_pixeldex_launcher.mp4`, visually verified): full 1920x1080 DeX desktop with left icon column + bottom taskbar (App Drawer, pinned apps, Send-to-PC, Quick Settings, Notifications, Wi-Fi, 79% battery, clock) + zero crashes in logcat.
- [PASS] Wi-Fi ADB (`adb tcpip 5555` + `adb connect 192.168.10.248:5555`): **Connected**.
- [PASS] PC → Phone file push (`/sdcard/Download/FromPC`): **Verified** (`1` file pushed & listed on phone).
- [PASS] Phone → PC auto-pull (`/sdcard/Download/ToPC`): **Verified** (pulled locally & cleaned up remote).
- [PASS] Battery reader (`get_battery_info`): **Verified** (`{'level': 79, 'charging': True}`).
- [PASS] Live Windows GUI + auto-start (`python pc\pixel_dex.py --auto-start`): **Verified running** (`Pixel DeX — Android 16 Desktop` + `Pixel DeX (USB)` scrcpy window both live after fixing `pack`/`grid` mix and `insertcolor`→`insertbackground`).
- [NOT TESTED] Live PC speaker audio playback & interactive mouse drag/resize inside live window (user to test now in running app).
