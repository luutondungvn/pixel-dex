# HANDOFF

- **State:** **v1.9 BUILT & READY TO INSTALL ON PIXEL 6 (`19011FDF600HG3`).**
- **Toolchain on `D:\`:** JDK 17 (`D:\Android\jdk-17`), Android SDK `android-36` (`D:\Android\Sdk`), Gradle cache (`D:\Android\.gradle`).
- **What Changed (v1.9 — Bluetooth on Taskbar & Quick Settings):**
  - **Android (`ic_bluetooth.xml`, `activity_desktop.xml`, `DesktopActivity.kt`, `DexBridge.kt`, `AndroidManifest.xml`):** Added `bluetoothIcon` in the bottom-right taskbar next to Wi-Fi (left-click opens Quick Settings & refreshes status, right-click/long-press opens Bluetooth Devices settings), plus `Bluetooth` toggle switch, live status text, and `Bluetooth Devices` button in Quick Settings, backed by `BluetoothAdapter.ACTION_STATE_CHANGED` / `ACTION_CONNECTION_STATE_CHANGED` and `DexBridge.ACTION_BLUETOOTH_STATE`.
  - **PC (`pc/adb_helper.py`, `pc/scrcpy_manager.py`, `pc/test_smoke.py`):** Added `get_bluetooth_status` (`dumpsys bluetooth_manager` + `settings get global bluetooth_on` fallback), `set_bluetooth_enabled` (`cmd bluetooth_manager enable/disable` + `svc bluetooth` fallback), and `BLUETOOTH_TOGGLE` / `BLUETOOTH_STATUS` ADB bridge handlers.
- **Next Step:** On the Windows PC with Pixel 6 attached, pull the latest branch (or rebuild) and run `adb install -r android\PixelDeXLauncher\app\build\outputs\apk\debug\app-debug.apk`.
