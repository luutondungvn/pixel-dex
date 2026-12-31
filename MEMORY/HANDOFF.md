# HANDOFF

- **State:** **v1.1 COMPLETE, BUILT, INSTALLED, VERIFIED, RUNNING LIVE & PUSHED TO GITHUB.**
- **GitHub Repo:** `https://github.com/luutondungvn/pixel-dex` (branch `main`; run `setup_pc.ps1` on a new Windows PC to install Python deps + download `scrcpy`).
- **What's Running:**
  - Windows `Pixel DeX` (`pc/pixel_dex.py --auto-start`) + borderless 1:1 `scrcpy 5.2` (`1860x1080/200`, `h265`, `40M`, full-range BT.709 color, D3D11).
  - Android 16 `PixelDeXLauncher` (`com.pixeldex.launcher`) installed on Pixel 6 (`19011FDF600HG3`) with `DexAccessibilityService` (Back/Home/Recents), `DexNotificationListener` (live badge), and movable **Navigation Buttons** + **App Deck** (`Left` / `Center` / `Right` via Quick Settings or taskbar right-click).
- **Note:** OpenCode free tier hit `Free usage limit reached` during v1.1; edits were completed directly and verified.
- **Next Step:** User tests crisp 1:1 display and movable taskbar layout; iterate on feedback.
