# DECISIONS

## 2026-12-31 — Phase 0 Architecture & Tooling
- **Engine:** Use portable `scrcpy 5.2` (`tools\scrcpy\scrcpy-win64-v5.2`) instead of writing custom video/audio/HID stack. Confirmed `--new-display=1920x1080/160 --vd-name=PixelDeX` works on Pixel 6 Android 16.
- **Native Desktop Windowing:** Pixel 6 ROM (Project Infinity-X 3.12) already ships Android 16 Desktop Mode in SystemUI (`DesktopModeWindowDecorViewModel`, `DesktopTasksController`), gated by `override_desktop_experience_features=1`. Enable native window titlebars/resize instead of faking window chrome in userspace.
- **Secondary Launcher Needed:** Verified stock `com.android.launcher3.secondarydisplay.SecondaryDisplayLauncher` is only a black screen + 1 app-drawer dot → build minimal Kotlin `SECONDARY_HOME` APK in Phase 2.
- **Lock Screen Behavior:** Verified `scrcpy 5.2` virtual display gets `FLAG_ALWAYS_UNLOCKED` and renders apps on Pixel 6 even while main lockscreen stays locked (once woken with `input keyevent WAKEUP`).
- **Secure Flag:** Pixel 6 ROM already has `window_ignore_secure=1` → no black screens on protected apps.
