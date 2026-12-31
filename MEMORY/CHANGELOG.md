# CHANGELOG

## v1.1 (2026-12-31)
- Fixed blurry 1080p stream: added Win32 DPI-aware `Auto 1:1` workarea resolution (`1860x1080` borderless 1:1 pixel match, zero fractional downscale), upgraded defaults to hardware **H.265 (`h265`) @ `40M`**, **200 DPI**, **Full-Range BT.709 color (`i-frame-interval=1,color-range=1,color-standard=1`)**, and **Direct3D11** rendering; added Codec/Bitrate/FPS/Borderless/Full-Range controls in PC UI.
- Added working **Back / Home / Recents** navigation buttons (`DexAccessibilityService` enabled via ADB) and **movable Left / Center / Right positioning** for BOTH **Navigation Buttons** and **App Deck** (via Quick Settings segmented buttons or right-clicking the taskbar; App Drawer aligns above App Deck automatically).

## v1.0 (2026-12-31)
- Enabled native Android 16 Desktop Experience on Pixel 6 (`override_desktop_experience_features=1` + reboot verified).
- Built Windows **Pixel DeX** client (`pc/` + `PixelDeX.vbs` / `PixelDeX.bat`) with USB auto-launch, Wi-Fi switch/connect, 1080p/DPI/audio/screen-off/screenshot controls, drag-and-drop PC→Phone push, Phone→PC file browser + `ToPC` auto-pull, and system tray.
- Built & installed Android 16 **PixelDeXLauncher** APK (`com.pixeldex.launcher`) with DeX desktop icon grid, bottom taskbar, searchable App Drawer, cascading freeform window launcher, Quick Settings, Notification Center, and `Send to PC (Pixel DeX)` share target.
- Fixed `dumpsys battery` parsing bug (`level:` exact prefix match) and `config.py` / `test_smoke.py` compatibility.
