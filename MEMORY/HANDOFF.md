# HANDOFF

- **State:** **v1.8 BUILT, INSTALLED, LIVE-VERIFIED & RUNNING (`19011FDF600HG3`).**
- **Toolchain on `D:\`:** JDK 17 (`D:\Android\jdk-17`), Android SDK `android-36` (`D:\Android\Sdk`), Gradle cache (`D:\Android\.gradle`).
- **What Changed (v1.8 — Independent Internal Keyboard `EN` / `VI` Telex Unicode):**
  - **Root Cause:** `EVKey64.exe` on Windows intercepts keys via `WH_KEYBOARD_LL` and injects `VK_BACK` + `KEYEVENTF_UNICODE`, which `scrcpy` cannot map to Android keycodes.
  - **Android (`DexImeService.kt`, `TelexEngine.kt`, `dex_ime_method.xml`):** Built-in hardware-keyboard `InputMethodService` (zero soft-keyboard popup) with pure Kotlin NFC Unicode Telex engine (matching Gboard/Gapps Telex, `20/20` selfTest cases), `Ctrl+Space` global toggle, `EN` / `VI` button in bottom-right taskbar right next to Wi-Fi, and `English` / `Tiếng Việt (Telex)` segmented switch in Quick Settings.
  - **Windows (`pc/ime_guard.py`, `pc/adb_helper.py`, `pc/scrcpy_manager.py`):** Stdlib `WH_KEYBOARD_LL` `ScrcpyImeGuard` isolates `scrcpy.exe` from `EVKey64.exe` / UniKey / Windows IME (other Windows apps untouched), detaches built-in IME via `ImmAssociateContextEx`, auto-activates `com.pixeldex.launcher/.DexImeService` on launch, and restores Gboard on exit.
- **Verified Live (`VD_ID=65`):** `IME_BEFORE=Gboard` → `IME_WHILE_RUNNING=DexImeService` → `IME_AFTER_STOP=Gboard`; `[ime-guard] active` with zero ctypes errors; bottom-right `EN` / blue `VI` button visually verified next to Wi-Fi; `0` crashes; PC smoke `8/8` PASS.
- **Next Step:** User tests live typing in Messenger with `EVKey64` on and Pixel DeX set to `EN` vs `VI` (and `Ctrl+Space` toggle).
