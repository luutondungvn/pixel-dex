"""Configuration & tool discovery for the Pixel DeX Windows desktop client.

This module is intentionally side-effect free apart from locating the bundled
``scrcpy.exe`` / ``adb.exe`` binaries so it can be imported from tests without
opening any window.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import json
import shutil
from pathlib import Path
from typing import Any

#: Absolute path of the project root (the folder containing ``pc/``).
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

#: Where the JSON configuration lives.
CONFIG_PATH: Path = PROJECT_ROOT / "pc" / "pixel_dex_config.json"

#: Directory that holds the bundled scrcpy/adb distribution(s).
TOOLS_DIR: Path = PROJECT_ROOT / "tools" / "scrcpy"

#: Default configuration values.
DEFAULT_CONFIG: dict[str, Any] = {
    "preferred_serial": "19011FDF600HG3",
    "wifi_ip": "192.168.10.136",
    "wifi_port": 5555,
    "resolution": "Auto 1:1",
    "dpi": 200,
    "audio_to_pc": True,
    "turn_screen_off": True,
    "stay_awake": True,
    "fullscreen": False,
    "auto_launch_usb": True,
    "auto_connect_wifi": True,
    "auto_launch_wifi": False,
    "prefer_wifi": False,
    "auto_pull_topc": True,
    "mouse_mode": "sdk",
    "keyboard_mode": "sdk",
    "video_codec": "h265",
    "video_bitrate": "40M",
    "max_fps": 60,
    "start_custom_launcher": True,
    "custom_launcher_pkg": "com.pixeldex.launcher",
    "pull_dir": str(Path.home() / "Desktop" / "PixelDeX Transfers"),
    "remote_from_pc_dir": "/sdcard/Download/FromPC",
    "remote_to_pc_dir": "/sdcard/Download/ToPC",
    "window_borderless": True,
    "full_range_color": True,
    "render_driver": "direct3d11",
    "ui_theme": "material_you",
    "ui_mode": "dark",
    "accent_seed": "blue",
}

# Backward-compatible name used by existing code/tests.
DEFAULTS = DEFAULT_CONFIG


def get_monitor_size() -> tuple[int, int]:
    """Return physical primary monitor size (w, h), DPI-aware when possible."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    try:
        w = int(ctypes.windll.user32.GetSystemMetrics(0))
        h = int(ctypes.windll.user32.GetSystemMetrics(1))
        if w > 0 and h > 0:
            return (w, h)
    except Exception:
        pass
    return (1920, 1080)


def get_monitor_workarea() -> tuple[int, int, int, int]:
    """Return desktop work area as (left, top, width, height).

    Uses SPI_GETWORKAREA via SystemParametersInfoW with a RECT.
    """
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    rect = ctypes.wintypes.RECT()
    try:
        ok = ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
        if ok:
            left, top, right, bottom = int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
            w, h = right - left, bottom - top
            if w > 0 and h > 0:
                return (left, top, w, h)
    except Exception:
        pass
    w, h = get_monitor_size()
    return (0, 0, w, h)


def find_tool(name: str) -> Path | None:
    """Locate ``name`` inside ``tools/scrcpy/**`` with a PATH fallback.

    Returns the first bundled match or whatever ``shutil.which`` finds.
    ``None`` is returned when the tool cannot be found at all.
    """
    try:
        for candidate in sorted(TOOLS_DIR.glob(f"**/{name}")):
            if candidate.is_file():
                return candidate
    except OSError:
        pass
    found = shutil.which(name)
    return Path(found) if found else None


#: Resolved path of the bundled scrcpy binary (or ``None``).
SCRCPY_EXE: Path | None = find_tool("scrcpy.exe")

#: Resolved path of the bundled adb binary (or ``None``).
ADB_EXE: Path | None = find_tool("adb.exe")

# Spec-friendly aliases.
SCRCPY_PATH = SCRCPY_EXE
ADB_PATH = ADB_EXE

# Simple config container alias for spec compatibility.
PixelDexConfig = dict


def load_config() -> dict[str, Any]:
    """Load the JSON config, merged on top of :data:`DEFAULT_CONFIG`.

    Missing files, unreadable files or malformed JSON simply yield the
    defaults so the app can always start.
    """
    cfg: dict[str, Any] = dict(DEFAULT_CONFIG)
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return cfg
    if isinstance(data, dict):
        for key, value in data.items():
            if key in DEFAULT_CONFIG:
                cfg[key] = value
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    """Persist ``cfg`` (unknown keys are dropped, defaults are merged in)."""
    merged: dict[str, Any] = dict(DEFAULT_CONFIG)
    for key, value in cfg.items():
        if key in DEFAULT_CONFIG:
            merged[key] = value
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with CONFIG_PATH.open("w", encoding="utf-8") as fh:
            json.dump(merged, fh, indent=2, ensure_ascii=False)
    except OSError:
        # Never crash the UI because the config could not be written.
        pass


# Module-level convenience instance (as requested by spec).
config = load_config()


__all__ = [
    "PROJECT_ROOT",
    "CONFIG_PATH",
    "TOOLS_DIR",
    "DEFAULT_CONFIG",
    "DEFAULTS",
    "SCRCPY_EXE",
    "ADB_EXE",
    "SCRCPY_PATH",
    "ADB_PATH",
    "PixelDexConfig",
    "get_monitor_size",
    "get_monitor_workarea",
    "find_tool",
    "load_config",
    "save_config",
    "config",
]
