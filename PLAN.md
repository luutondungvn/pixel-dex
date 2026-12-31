# Pixel 6 (Android 16) DeX-Like Feature — Updated Plan (Post Phase 0)

## 1. Phase 0 Verified Findings (2026-12-31)

### Connected Devices & Host Environment
- **Target Phone — Pixel 6 (`19011FDF600HG3`):**
  - ROM: **Project Infinity-X 3.12 (Official, 2026-08-15)** — Android 16 (SDK 36, `BP4A.251205.006`), non-root shell (`uid=2000`), `Shizuku` installed.
  - **`window_ignore_secure=1` already active** → banking/DRM apps will NOT black-screen on virtual display.
  - **ADB over Wi-Fi (`service.adb.tcp.port=5555`) already enabled** on `192.168.10.136:5555`.
  - **Full Android 16 Desktop Windowing stack compiled into SystemUI:** `DesktopDisplayModeController`, `DesktopModeWindowDecorViewModel`, `DesktopTasksController`, `enable_desktop_taskbar_on_freeform_displays=true`, `enter_desktop_by_default_on_freeform_displays=true`, `enable_projected_display_desktop_mode=true`, `connected_displays_cursor=true`.
  - Currently `DesktopExperienceFlags Status: disabled` (`override_desktop_experience_features=-1`, `force_desktop_mode_on_external_displays=0`, `force_resizable_activities=0`, `enable_non_resizable_multi_window=0`).
- **Reference Phone — Samsung S10+ (`R58M32K5NZK`):**
  - Android 12, OneUI 4.1 (`G975FXXSGHWC1`), packages: `com.sec.android.app.desktoplauncher`, `com.samsung.desktopsystemui`, `com.sec.android.desktopmode.uiservice`, `com.sec.android.app.dexonpc`.
- **Reference PC App — `Samsung DeX\SamsungDeX.exe`:**
  - Architecture confirmed: FFmpeg video/audio decode + D3D9 window + USB (`ss_conn_lib2.dll`) / Wi-Fi (`chord_native.dll`).
  - Feature set confirmed: USB & Wi-Fi auto-connect/reconnect, 1080p FHD resolution switching, PC audio playback, bidirectional clipboard, bidirectional file drag-and-drop (PC↔Phone including folders), screen on/off, screenshot, notifications, mouse/keyboard hooks.
- **Windows Host:**
  - Primary monitor: `1920x1080` (working area `1860x1080`).
  - Tools ready: `adb`, `python 3` (`tkinter`, `PIL`), `node`, `java 17`, Android SDK `android-36`, and portable **`scrcpy 5.2`** (SDL 3.4.22) installed in `tools\scrcpy\scrcpy-win64-v5.2\`.

### Baseline Experiments Verified on Pixel 6
1. **Lock Screen Behavior — WORKS WHILE LOCKED (After First Unlock):**
   - `scrcpy 5.2 --new-display=1920x1080/160 --vd-name=PixelDeX` creates a virtual display with `FLAG_ALWAYS_UNLOCKED`, `FLAG_OWN_DISPLAY_GROUP`, `FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS`, `FLAG_OWN_FOCUS`.
   - Sending `input keyevent WAKEUP` wakes the virtual display and renders apps full 1080p **even while Pixel 6 lockscreen (`showing=true`) stays locked**.
2. **Stock Virtual Display UI Gap Confirmed:**
   - Default `com.android.launcher3.secondarydisplay.SecondaryDisplayLauncher` renders only a **black screen with a single bottom-right purple app-drawer circle** (no taskbar, no desktop icons, no status tray).
   - `am start --display <id> --windowingMode 5` opens floating windows, but **window titlebars (move/resize/minimize/maximize/close)** require enabling Android 16's `override_desktop_experience_features=1` (+ 1 reboot) and/or desktop flags.

---

## 2. Confirmed User Requirements
- **Connection:** Both **USB** and **Wi-Fi** (auto-launch on USB plug-in + 1-click Wi-Fi connect).
- **Resolution:** **1080p** (`1920x1080` @ `160 DPI` default, configurable).
- **Device:** Pixel 6, Android 16 custom ROM (Project Infinity-X 3.12, non-root).
- **Must-Have Features:** Full DeX parity — taskbar, floating resizable windows, PC audio (toggleable), bidirectional clipboard, bidirectional file drag-and-drop (PC→Phone & Phone→PC), auto-launch on plug-in, phone screen off while active, screenshots, keyboard/mouse shortcuts.

---

## 3. Target Architecture (3 Modular Components)

```text
+-------------------------------------------------------------------+
| 1. Windows App: "Pixel DeX" (Python GUI + System Tray)            |
|  - USB/Wi-Fi watcher: auto-detects Pixel 6 -> launches session    |
|  - Top/side control bar & tray menu: Fullscreen, Audio PC/Phone,  |
|    Screen Off/On, Screenshot, Resolution/DPI, Wi-Fi switch        |
|  - Bidirectional File Bridge:                                     |
|      PC -> Phone: drag-drop files/folders onto PixelDeX/dropzone  |
|      Phone -> PC: Quick-Pull drawer + watched /sdcard/Download    |
|        /ToPC auto-pull + drag-out explorer panel                  |
|  - Manages bundled scrcpy 5.2 + adb lifecycle & Android flags     |
+-------------------------------------------------------------------+
                 |  USB (ADB) or Wi-Fi (192.168.x.x:5555)
                 v
+-------------------------------------------------------------------+
| 2. Streaming Engine: tools\scrcpy\scrcpy-win64-v5.2\scrcpy.exe    |
|  - --new-display=1920x1080/160 --vd-name=PixelDeX                 |
|  - Hardware H.264/H.265 + Opus audio forwarding                   |
|  - Seamless Windows cursor (SDK mouse) + keyboard + clipboard     |
|  - --turn-screen-off --stay-awake + auto-wakeup on locked phone   |
+-------------------------------------------------------------------+
                 |
                 v
+-------------------------------------------------------------------+
| 3. Pixel 6 Android 16 Desktop Shell                               |
|  a) Native Android 16 Desktop Experience flags enabled once:      |
|     override_desktop_experience_features=1 (titlebars, drag,      |
|     resize, snap, maximize/minimize/close) + freeform flags       |
|  b) Custom Kotlin Companion APK ("PixelDeX Launcher"):            |
|     CATEGORY_SECONDARY_HOME bound ONLY to virtual display         |
|     - DeX-style Wallpaper + Desktop app icons                     |
|     - Bottom Taskbar: App Drawer, pinned apps, running/recent     |
|       apps, Back/Home/Recents, Quick Settings, Notifications,     |
|       Battery/Wi-Fi/Clock tray                                    |
|     - Launches all apps in WindowingMode=FREEFORM (5) with        |
|       cascading bounds on the virtual display                     |
+-------------------------------------------------------------------+
```

---

## 4. Implementation Phases

### Phase 1: Enable Android 16 Desktop Windowing + Windows "Pixel DeX" MVP
1. Enable Android 16 desktop windowing flags on Pixel 6 (`override_desktop_experience_features=1`, `force_desktop_mode_on_external_displays=1`, `force_resizable_activities=1`, `enable_non_resizable_multi_window=1`, `enable_freeform_support=1`) and verify native window titlebars + resizing after 1 reboot.
2. Build `pc/pixel_dex.py` (Windows desktop + tray app wrapping bundled `scrcpy 5.2` & `adb`):
   - Auto-detect Pixel 6 over USB (auto-launch option) + 1-click Wi-Fi mode (auto-reads phone Wi-Fi IP over USB or connects to saved IP:5555).
   - Launches `scrcpy 5.2 --new-display=1920x1080/160` with Opus audio to PC, clipboard sync, `--stay-awake`, optional `--turn-screen-off`, and automatic wakeup for locked-phone start.
   - Controls: Resolution/DPI presets, Audio toggle (PC vs Phone), Screen On/Off, Screenshot (saves to Windows Pictures/Clipboard), Fullscreen, Reconnect, Disconnect.
   - **Verify:** Plug Pixel 6 in via USB → Pixel DeX opens automatically in <5s; unplug & switch to Wi-Fi → reconnects smoothly; audio, clipboard, mouse, keyboard, and floating window titlebars work.

### Phase 2: Pixel 6 "PixelDeX Launcher" Companion APK (Kotlin, Non-Root, SDK 36)
1. Scaffold minimal Gradle/Kotlin project `android/PixelDeXLauncher/` targeting `android-36`:
   - `SECONDARY_HOME` activity (never affects phone's main Pixel Launcher).
   - **Desktop surface:** Custom wallpaper + grid of pinned desktop shortcuts + right-click menu.
   - **DeX Bottom Taskbar:**
     - Left: Start / App Drawer button (searchable all-apps grid), pinned favorite apps, active/recent app buttons.
     - Right: Back / Home / Recents buttons, Quick Settings popup (Wi-Fi/Volume/Media/Screen-Off), Notification bell + panel (`NotificationListenerService`), Battery %, Wi-Fi icon, Clock.
   - **Freeform Launcher:** Starts every tapped app on current virtual display ID with `WINDOWING_MODE_FREEFORM` + cascading desktop window bounds.
   - **Send-to-PC helper:** Share target / Quick-Send action copies selected files to `/sdcard/Download/ToPC/` for instant Windows pickup.
2. Windows client automatically installs APK (when user approves) and grants non-root permissions (`NotificationListener`, `UsageStats`) via `adb` once.
- **Verify:** Virtual display boots into full DeX desktop with wallpaper, icons, and taskbar; launching 3+ apps opens resizable floating windows with titlebars; main phone screen stays untouched.

### Phase 3: Bidirectional File Transfer & DeX Polish
1. **PC → Phone drag-and-drop:** Support files AND full folders (drop onto PixelDeX window or drop bar → pushes to `/sdcard/Download/FromPC/` and triggers MediaScanner so Android apps see them instantly).
2. **Phone → PC drag-and-drop / pull:**
   - Live watcher on `/sdcard/Download/ToPC/` auto-pulls shared files to Windows `Desktop\PixelDeX Transfers` with toast notification.
   - Built-in **Phone File Browser panel** in Windows app to browse `/sdcard/` and pull/open/drag files directly to Windows.
3. **Keyboard & Shortcut Polish:** `Win` → App Drawer, `Alt+Tab` → Switch apps, `Alt+F4` → Close window, `PrtSc` → Screenshot, mouse wheel/right-click tuning.
4. **Windows Startup / Shortcut Packaging:** One-click `PixelDeX.bat` / `.vbs` / desktop shortcut so it runs cleanly with no console window.
- **Verify:** End-to-end checklist covering USB auto-launch, Wi-Fi mode, locked-phone wake, multi-window apps, taskbar, audio switch, clipboard both ways, file transfer both ways (files + folders), and clean disconnect.

---

## 5. Immediate Next Step (Need User OK)
1. **Enable Android 16 `override_desktop_experience_features=1` on Pixel 6 and reboot once** (unlocks native floating window titlebars, resize handles, maximize/close buttons).
2. **Start Phase 1** (`pc/pixel_dex.py` Windows app — delegated to OpenCode per coding workflow).
