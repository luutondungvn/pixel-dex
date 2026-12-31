# AGENTS.md — Auto-Resume Instructions for Antigravity

When opening or cloning `https://github.com/luutondungvn/pixel-dex` on a new PC, follow these steps automatically:

## 1. Load Project State First
- Read `MEMORY/HANDOFF.md` for current state and next step.
- Read `MEMORY/PROJECT.md` for code map, architecture, and build commands.
- Open `MEMORY/DECISIONS.md`, `MEMORY/CHANGELOG.md`, or `MEMORY/TEST.md` only when needed.

## 2. Bootstrap Fresh PC Environment (If Needed)
If `tools\scrcpy\**\scrcpy.exe` does not exist yet (fresh clone):
```powershell
powershell -ExecutionPolicy Bypass -File .\setup_pc.ps1
```
This installs `pillow`, `pystray`, `windnd`, downloads portable `scrcpy`, creates `android\PixelDeXLauncher\local.properties` (if Android SDK exists), and runs `python pc\test_smoke.py`.

## 3. Run / Verify
- **Run Windows Pixel DeX app:** `PixelDeX.vbs` (silent) or `python pc\pixel_dex.py --auto-start`
- **Smoke test PC client:** `python pc\test_smoke.py`
- **Rebuild Android APK:** `cd android\PixelDeXLauncher; .\gradlew.bat assembleDebug`
  - Output: `android\PixelDeXLauncher\app\build\outputs\apk\debug\app-debug.apk`
- **Install & grant permissions (only when asked):**
  ```powershell
  adb install -r android\PixelDeXLauncher\app\build\outputs\apk\debug\app-debug.apk
  adb shell appops set com.pixeldex.launcher GET_USAGE_STATS allow
  adb shell cmd notification allow_listener com.pixeldex.launcher/com.pixeldex.launcher.DexNotificationListener
  adb shell settings put secure enabled_accessibility_services com.pixeldex.launcher/com.pixeldex.launcher.DexAccessibilityService
  adb shell settings put secure accessibility_enabled 1
  ```

## 4. Keep Memory & Repo Synced
- Update `MEMORY/HANDOFF.md` (and `CHANGELOG.md` / `TEST.md` as appropriate) after each task.
- Never commit `SamsungDeXSetupWin.exe`, `Samsung DeX/`, `tools/scrcpy/`, Gradle build outputs, `local.properties`, or `pc/pixel_dex_config.json`.
