# TEST LOG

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
