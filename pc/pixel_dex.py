"""Pixel DeX — Windows desktop client (WebView2 Material You / Liquid Glass) & file bridge.

Runs a native Windows Edge WebView2 UI (via ``pywebview``) with live
interchangeable **Material You (M3)** and **Apple Liquid Glass** design systems,
backed by ``AdbHelper``, ``ScrcpyManager``, and a ``pystray`` system tray.
"""

from __future__ import annotations

import argparse
import ctypes
import io
import json
import os
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

import config as appconfig
from adb_helper import AdbHelper
from scrcpy_manager import ScrcpyManager

try:  # pragma: no cover - optional dependency
    import pystray

    HAS_PYSTRAY = True
except Exception:  # pragma: no cover
    pystray = None
    HAS_PYSTRAY = False

try:  # pragma: no cover
    import webview
    from webview.dom import DOMEventHandler

    HAS_WEBVIEW = True
except Exception:  # pragma: no cover
    webview = None  # type: ignore[assignment]
    DOMEventHandler = None  # type: ignore[assignment]
    HAS_WEBVIEW = False

UI_DIR: Path = Path(__file__).resolve().parent / "ui"


# --------------------------------------------------------------------------- #
# Programmatic icon (blue rounded square + "DeX" badge)
# --------------------------------------------------------------------------- #
def _load_font(px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Best-effort bold Segoe UI (fallback: Arial, then PIL default)."""
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    for name in ("segoeuib.ttf", "arialbd.ttf", "seguisb.ttf"):
        candidate = windir / "Fonts" / name
        if candidate.is_file():
            try:
                return ImageFont.truetype(str(candidate), px)
            except OSError:
                continue
    return ImageFont.load_default()


def build_icon(size: int = 256) -> Image.Image:
    """Draw the Pixel DeX app icon: blue rounded square, monitor, 'DeX'."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    margin = max(4, size // 14)
    radius = max(8, size // 5)
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=radius,
        fill=(59, 130, 246, 255),
    )
    screen = [size * 0.13, size * 0.17, size * 0.87, size * 0.71]
    draw.rounded_rectangle(screen, radius=size // 16, fill=(15, 17, 26, 255))

    font = _load_font(max(12, int(size * 0.25)))
    text = "DeX"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    cx = (screen[0] + screen[2]) / 2
    cy = (screen[1] + screen[3]) / 2
    draw.text(
        (cx - tw / 2 - bbox[0], cy - th / 2 - bbox[1]),
        text,
        font=font,
        fill=(229, 231, 235, 255),
    )

    draw.rectangle(
        [size * 0.44, size * 0.71, size * 0.56, size * 0.80], fill=(37, 99, 235, 255)
    )
    draw.rounded_rectangle(
        [size * 0.32, size * 0.81, size * 0.68, size * 0.86],
        radius=max(2, size // 48),
        fill=(30, 64, 175, 255),
    )

    r = size * 0.055
    dx, dy = size * 0.775, size * 0.255
    draw.ellipse([dx - r, dy - r, dx + r, dy + r], fill=(16, 185, 129, 255))
    return img


# --------------------------------------------------------------------------- #
# Clipboard (image -> Windows clipboard without pywin32)
# --------------------------------------------------------------------------- #
def copy_image_to_clipboard(path: Path) -> bool:
    """Put the PNG at ``path`` on the Windows clipboard as a CF_DIB image."""
    try:
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="BMP")
        data = buf.getvalue()[14:]
    except Exception:
        return False

    GMEM_MOVEABLE = 0x0002
    CF_DIB = 8
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.restype = ctypes.c_int
        user32.EmptyClipboard.restype = ctypes.c_int
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.CloseClipboard.restype = ctypes.c_int

        if not user32.OpenClipboard(None):
            return False
        try:
            user32.EmptyClipboard()
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not handle:
                return False
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                kernel32.GlobalFree(handle)
                return False
            ctypes.memmove(pointer, data, len(data))
            kernel32.GlobalUnlock(handle)
            if not user32.SetClipboardData(CF_DIB, handle):
                kernel32.GlobalFree(handle)
                return False
        finally:
            user32.CloseClipboard()
        return True
    except Exception:
        return False


class _JsApi:
    """Thin public JS bridge exposed to WebView2 (avoids exposing internal objects)."""

    def __init__(self, app: PixelDeXApp) -> None:
        self._app = app

    def get_initial_state(self) -> dict[str, Any]:
        return self._app.get_initial_state()

    def poll_updates(self, state_ver: int, log_cursor: int) -> dict[str, Any]:
        return self._app.poll_updates(state_ver, log_cursor)

    def set_ui_theme(self, theme: str, mode: str, seed: str = "blue") -> dict[str, Any]:
        return self._app.set_ui_theme(theme, mode, seed)

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        return self._app.update_config(patch)

    def save_wifi_target(self, raw_ip: str, raw_port: str) -> dict[str, Any]:
        return self._app.save_wifi_target(raw_ip, raw_port)

    def toggle_session(self) -> None:
        self._app.toggle_session()

    def apply_restart(self) -> None:
        self._app.apply_restart()

    def take_screenshot(self) -> None:
        self._app.take_screenshot()

    def connect_wifi(self) -> None:
        self._app.connect_wifi()

    def enable_wifi_from_usb(self) -> None:
        self._app.enable_wifi_from_usb()

    def get_pair_hint(self) -> dict[str, str]:
        return self._app.get_pair_hint()

    def pair_wifi(self, addr: str, code: str) -> dict[str, Any]:
        return self._app.pair_wifi(addr, code)

    def pick_and_send_files(self) -> None:
        self._app.pick_and_send_files()

    def pick_and_send_folder(self) -> None:
        self._app.pick_and_send_folder()

    def open_transfers_folder(self) -> None:
        self._app.open_transfers_folder()

    def list_remote_dir(self, path: str) -> dict[str, Any]:
        return self._app.list_remote_dir(path)

    def pull_paths(self, remote_paths: list[str]) -> None:
        self._app.pull_paths(remote_paths)

    def clear_logs(self) -> None:
        self._app.clear_logs()


# --------------------------------------------------------------------------- #
# Application Backend + WebView2 JS Bridge
# --------------------------------------------------------------------------- #
class PixelDeXApp:
    """WebView2 desktop controller, background watchers, and tray host."""

    def __init__(self, start_minimized: bool = False, auto_start: bool = False) -> None:
        self.cfg: dict[str, Any] = appconfig.load_config()
        self.helper = AdbHelper(appconfig.ADB_EXE or Path("adb"))
        self.scr = ScrcpyManager(appconfig.SCRCPY_EXE or Path("scrcpy"), self.helper)

        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._exiting = False
        self._launching = False
        self._ready = False

        self.device: dict[str, Any] | None = None
        self.connection: str = "none"  # none | usb | wifi | hotspot
        self.battery: dict[str, Any] | None = None
        self.session_running: bool = False
        self.vd_id: int | None = None
        self.transfer_status: str = "Ready."
        self.wifi_banner: str = ""
        self.wifi_banner_kind: str = ""
        self.browser_dir: str = str(
            self.cfg.get("remote_to_pc_dir", "/sdcard/Download/ToPC")
        )
        self.browser_status: str = ""
        self.logs: list[str] = []
        self._state_ver: int = 1
        self._log_total: int = 0

        self.window: Any = None
        self.tray_icon: Any = None
        self._start_minimized = start_minimized
        self._auto_start = auto_start

        self.icon_img: Image.Image = build_icon(256)
        self._ico_path: Path = Path(tempfile.gettempdir()) / "pixeldex_icon.ico"
        try:
            self.icon_img.save(
                self._ico_path,
                format="ICO",
                sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128)],
            )
        except OSError:
            self._ico_path = Path()

    # ------------------------------------------------------------------ #
    # Thread-safe State Versioning (pulled by JS — never blocks WinForms UI)
    # ------------------------------------------------------------------ #
    def _snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state_ver": self._state_ver,
                "cfg": dict(self.cfg),
                "device": dict(self.device) if self.device else None,
                "connection": self.connection,
                "battery": dict(self.battery) if self.battery else None,
                "session_running": self.session_running or self.scr.is_running(),
                "launching": self._launching,
                "transfer_status": self.transfer_status,
                "browser_status": self.browser_status,
                "wifi_banner": self.wifi_banner,
                "wifi_banner_kind": self.wifi_banner_kind,
            }

    def _push_state(self) -> None:
        with self._lock:
            self._state_ver += 1

    def _log(self, msg: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {msg}"
        with self._lock:
            self.logs.append(line)
            self._log_total += 1
            if len(self.logs) > 1200:
                self.logs = self.logs[-600:]

    def poll_updates(self, last_state_ver: int, last_log_total: int) -> dict[str, Any]:
        """Fast (<0.2ms) non-blocking delta poll from WebView2 JS."""
        with self._lock:
            cur_ver = self._state_ver
            cur_log_total = self._log_total
            new_logs: list[str] = []
            reset_logs = False
            if last_log_total > cur_log_total:
                reset_logs = True
                new_logs = list(self.logs)
            elif cur_log_total > last_log_total:
                diff = cur_log_total - last_log_total
                if diff >= len(self.logs):
                    reset_logs = True
                    new_logs = list(self.logs)
                else:
                    new_logs = self.logs[-diff:]
        out: dict[str, Any] = {
            "state_ver": cur_ver,
            "log_total": cur_log_total,
            "new_logs": new_logs,
            "reset_logs": reset_logs,
        }
        if cur_ver != last_state_ver:
            out["state"] = self._snapshot()
        return out

    def _set_wifi_banner(self, text: str, kind: str = "") -> None:
        with self._lock:
            self.wifi_banner = text
            self.wifi_banner_kind = kind
        self._push_state()

    def _set_transfer_status(self, text: str) -> None:
        with self._lock:
            self.transfer_status = text
        self._push_state()

    def _remember_wifi_target(self, ip: str, port: int | None = None) -> None:
        changed = False
        with self._lock:
            if ip and self.cfg.get("wifi_ip") != ip:
                self.cfg["wifi_ip"] = ip
                changed = True
            if port is not None and 1 <= port <= 65535 and self.cfg.get("wifi_port") != port:
                self.cfg["wifi_port"] = port
                changed = True
            if changed:
                appconfig.save_config(self.cfg)
        if changed:
            self._log(
                f"[device] cached wireless target {self.cfg.get('wifi_ip')}:{self.cfg.get('wifi_port')}"
            )
            self._push_state()

    def _enable_prefer_wifi(self) -> None:
        with self._lock:
            if not self.cfg.get("prefer_wifi", False):
                self.cfg["prefer_wifi"] = True
                appconfig.save_config(self.cfg)
        self._push_state()

    # ------------------------------------------------------------------ #
    # JS API Methods (exposed via window.pywebview.api)
    # ------------------------------------------------------------------ #
    def get_initial_state(self) -> dict[str, Any]:
        snap = self._snapshot()
        with self._lock:
            snap["logs"] = list(self.logs)
            snap["log_total"] = self._log_total
        return snap

    def set_ui_theme(self, theme: str, mode: str, seed: str = "blue") -> dict[str, Any]:
        norm_theme = "liquid_glass" if theme in ("liquid_glass", "liquid-glass") else "material_you"
        norm_mode = "light" if mode == "light" else "dark"
        norm_seed = seed if seed in ("blue", "sage", "violet", "coral") else "blue"
        with self._lock:
            self.cfg["ui_theme"] = norm_theme
            self.cfg["ui_mode"] = norm_mode
            self.cfg["accent_seed"] = norm_seed
            appconfig.save_config(self.cfg)
        self._log(f"[ui] switched to {norm_theme} ({norm_mode}, seed={norm_seed})")
        # Sync theme live to Android PixelDeXLauncher when phone is connected.
        threading.Thread(
            target=self._sync_android_theme,
            args=(norm_theme, norm_mode),
            name="sync-android-theme",
            daemon=True,
        ).start()
        return {"ok": True}

    def _sync_android_theme(self, theme: str, mode: str) -> None:
        target = self._get_target()
        if not target:
            return
        self.helper._run(
            [
                "-s",
                target["serial"],
                "shell",
                "am",
                "broadcast",
                "-a",
                "com.pixeldex.launcher.ACTION_SET_THEME",
                "--es",
                "theme",
                theme,
                "--es",
                "mode",
                mode,
            ],
            timeout=5,
        )

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for k, v in patch.items():
                if k in appconfig.DEFAULT_CONFIG:
                    self.cfg[k] = v
            appconfig.save_config(self.cfg)
        self._push_state()
        return {"ok": True}

    def save_wifi_target(self, raw_ip: str, raw_port: str) -> dict[str, Any]:
        try:
            default_port = int(str(raw_port).strip())
        except ValueError:
            default_port = 5555
        host, port = AdbHelper.parse_host_port(str(raw_ip), default_port)
        with self._lock:
            self.cfg["wifi_ip"] = host
            self.cfg["wifi_port"] = port
            appconfig.save_config(self.cfg)
        self._push_state()
        return {"ok": True, "ip": host, "port": port}

    def toggle_session(self) -> None:
        if self._launching:
            return
        if self.session_running or self.scr.is_running():
            self._stop_session_async()
        else:
            self._start_session_async()

    def apply_restart(self) -> None:
        if not (self.session_running or self.scr.is_running()):
            return
        self._log("[cfg] applying settings & restarting stream ...")

        def worker() -> None:
            try:
                self.scr.stop()
            except Exception:
                pass
            time.sleep(0.5)
            self._start_session_async()

        threading.Thread(target=worker, name="apply-restart", daemon=True).start()

    def take_screenshot(self) -> None:
        cfg = self._cfg_copy()
        threading.Thread(
            target=self._screenshot_worker, args=(cfg,), name="screenshot", daemon=True
        ).start()

    def connect_wifi(self) -> None:
        cfg = self._cfg_copy()
        self._log("[wifi] scanning Windows Hotspot, mDNS & same Wi-Fi ...")
        threading.Thread(
            target=self._connect_wifi_worker, args=(cfg,), name="wifi-connect", daemon=True
        ).start()

    def enable_wifi_from_usb(self) -> None:
        cfg = self._cfg_copy()
        self._log("[wifi] enabling Wi-Fi ADB over USB ...")
        threading.Thread(
            target=self._enable_wifi_worker, args=(cfg,), name="wifi-enable", daemon=True
        ).start()

    def get_pair_hint(self) -> dict[str, str]:
        suggested = ""
        note = "Enter Pairing IP:Port and 6-digit code shown on Pixel 6."
        try:
            svcs = self.helper.list_mdns_services()
            pair_svc = next(
                (s for s in svcs if s["service"] == "_adb-tls-pairing._tcp"), None
            )
            if pair_svc:
                suggested = pair_svc["addr"]
                note = f"Auto-detected pairing service via mDNS: {suggested}"
            else:
                cands = self.helper.get_network_candidates(str(self.cfg.get("wifi_ip", "")))
                hotspot = next((ip for ip, src in cands if src == "hotspot"), "")
                if hotspot:
                    suggested = f"{hotspot}:"
                    note = f"Hotspot phone detected ({hotspot}) — append the pairing port after ':'"
        except Exception:
            pass
        return {"suggested": suggested, "note": note}

    def pair_wifi(self, addr: str, code: str) -> dict[str, Any]:
        self._log(f"[wifi] pairing with {addr} ...")
        ok, msg = self.helper.pair_wifi(addr, code)
        self._log(f"[wifi] pair: {msg}")
        if not ok:
            return {"ok": False, "message": f"Pairing failed: {msg}"}

        time.sleep(0.8)
        host, _ = AdbHelper.parse_host_port(addr, 5555)
        cfg = self._cfg_copy()
        c_ok, c_msg, f_ip, f_port = self.helper.discover_and_connect_wifi(
            str(cfg.get("preferred_serial", "")), host, int(cfg.get("wifi_port", 5555))
        )
        self._log(f"[wifi] post-pair connect: {c_msg}")
        if c_ok and f_ip:
            self._remember_wifi_target(f_ip, f_port)
            self._enable_prefer_wifi()
            with self._lock:
                self.device = None
            self._set_wifi_banner(f"Paired and connected: {f_ip}:{f_port}", "ok")
            return {"ok": True, "message": f"Paired & connected ({f_ip}:{f_port})!"}
        if host:
            self._remember_wifi_target(host)
        return {
            "ok": True,
            "message": "Paired! Enter the Wireless debugging IP:Port above and click Scan & Connect.",
        }

    def pick_and_send_files(self) -> None:
        if not self.window or not HAS_WEBVIEW:
            return
        picked = self.window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=True
        )
        if picked:
            threading.Thread(
                target=self._push_worker, args=(list(picked),), name="send-files", daemon=True
            ).start()

    def pick_and_send_folder(self) -> None:
        if not self.window or not HAS_WEBVIEW:
            return
        picked = self.window.create_file_dialog(webview.FileDialog.FOLDER)
        if picked:
            paths = list(picked) if isinstance(picked, (list, tuple)) else [str(picked)]
            threading.Thread(
                target=self._push_worker, args=(paths,), name="send-folder", daemon=True
            ).start()

    def open_transfers_folder(self) -> None:
        folder = Path(str(self.cfg.get("pull_dir", "")))
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except Exception as exc:
            self._log(f"[folder] cannot open {folder}: {exc}")

    def list_remote_dir(self, path: str) -> dict[str, Any]:
        if path == "__UP__":
            parts = [p for p in self.browser_dir.split("/") if p]
            path = "/" + "/".join(parts[:-1]) if len(parts) > 1 else "/"
        self.browser_dir = path
        target = self._get_target()
        if not target:
            return {"dir": path, "entries": [], "status": "Pixel 6 not connected."}
        entries = self.helper.list_remote_dir(target["serial"], path)
        return {"dir": path, "entries": entries, "status": f"{len(entries)} item(s)"}

    def pull_paths(self, remote_paths: list[str]) -> None:
        threading.Thread(
            target=self._pull_worker, args=(list(remote_paths),), name="pull", daemon=True
        ).start()

    def clear_logs(self) -> None:
        with self._lock:
            self.logs.clear()
            self._log_total = 0

    # ------------------------------------------------------------------ #
    # Background Workers
    # ------------------------------------------------------------------ #
    def _cfg_copy(self) -> dict[str, Any]:
        with self._lock:
            return dict(self.cfg)

    def _get_target(self, cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
        with self._lock:
            cached = dict(self.device) if self.device else None
        if cached and cached.get("state") == "device":
            return cached
        cfg = cfg or self._cfg_copy()
        return self.helper.find_target_device(
            str(cfg.get("preferred_serial", "")),
            str(cfg.get("wifi_ip", "")),
            int(cfg.get("wifi_port", 5555)),
            prefer_wifi=bool(cfg.get("prefer_wifi", False)),
        )

    def _find_usb_serial(self, cfg: dict[str, Any]) -> str | None:
        devices = [
            d for d in self.helper.list_devices() if d["state"] == "device" and not d["is_wifi"]
        ]
        for d in devices:
            if d["serial"] == cfg.get("preferred_serial"):
                return d["serial"]
        for d in devices:
            hay = f"{d['model']} {d['product']}".lower()
            if "pixel" in hay or "oriole" in hay:
                return d["serial"]
        return devices[0]["serial"] if devices else None

    def _device_watch_loop(self) -> None:
        tick = 0
        prev_connected = False
        prev_usb = False
        last_wifi_scan = 0.0
        while not self._stop.is_set():
            tick += 1
            try:
                cfg = self._cfg_copy()
                prefer_wifi = bool(cfg.get("prefer_wifi", False))
                target = self.helper.find_target_device(
                    str(cfg.get("preferred_serial", "")),
                    str(cfg.get("wifi_ip", "")),
                    int(cfg.get("wifi_port", 5555)),
                    prefer_wifi=prefer_wifi,
                )

                now = time.monotonic()
                need_wifi_scan = target is None or (
                    prefer_wifi and not target["is_wifi"] and not self.scr.is_running()
                )
                scan_interval = 7.5 if target is None else 30.0
                if (
                    need_wifi_scan
                    and bool(cfg.get("auto_connect_wifi", True))
                    and (tick == 1 or now - last_wifi_scan >= scan_interval)
                ):
                    last_wifi_scan = now
                    ok, msg, f_ip, f_port = self.helper.discover_and_connect_wifi(
                        str(cfg.get("preferred_serial", "")),
                        str(cfg.get("wifi_ip", "")),
                        int(cfg.get("wifi_port", 5555)),
                    )
                    if ok:
                        self._log(f"[wifi] auto-connected — {msg}")
                        if f_ip:
                            self._remember_wifi_target(f_ip, f_port)
                        target = self.helper.find_target_device(
                            str(cfg.get("preferred_serial", "")),
                            f_ip or str(cfg.get("wifi_ip", "")),
                            f_port or int(cfg.get("wifi_port", 5555)),
                            prefer_wifi=prefer_wifi,
                        )

                is_usb = bool(target) and not target["is_wifi"]
                streaming = self.scr.is_running()
                battery: dict[str, Any] | None = None
                if target:
                    battery_every = 12 if streaming else 3
                    if tick % battery_every == 1:
                        try:
                            battery = self.helper.get_battery_info(target["serial"])
                        except Exception:
                            battery = None
                    if is_usb and not streaming and (not prev_usb or tick % 12 == 1):
                        try:
                            ip = self.helper.get_wifi_ip(target["serial"])
                        except Exception:
                            ip = None
                        if ip and ip != cfg.get("wifi_ip"):
                            self._remember_wifi_target(ip)

                if target and not prev_connected:
                    if is_usb:
                        kind = "USB"
                    elif AdbHelper.is_hotspot_ip(target["serial"]):
                        kind = f"Windows Hotspot ({target['serial']})"
                    else:
                        kind = f"Wi-Fi ({target['serial']})"
                    self._log(f"[device] Pixel 6 connected over {kind}")
                if not target and prev_connected:
                    self._log("[device] Pixel 6 disconnected")

                if (
                    target
                    and not prev_connected
                    and not self.scr.is_running()
                    and not self._launching
                ):
                    if is_usb and bool(cfg.get("auto_launch_usb", True)):
                        self._log("[device] USB plug-in detected — auto-launching Pixel DeX")
                        self._start_session_async()
                    elif not is_usb and bool(cfg.get("auto_launch_wifi", False)):
                        self._log("[device] Wireless Pixel 6 detected — auto-launching Pixel DeX")
                        self._start_session_async()

                with self._lock:
                    self.device = target
                    if battery:
                        self.battery = battery
                    if target is None:
                        self.connection = "none"
                    elif is_usb:
                        self.connection = "usb"
                    elif AdbHelper.is_hotspot_ip(target["serial"]):
                        self.connection = "hotspot"
                    else:
                        self.connection = "wifi"
                self._push_state()

                prev_connected = bool(target)
                prev_usb = is_usb
            except Exception as exc:
                self._log(f"[watch] device poll error: {exc}")
            self._stop.wait(2.5)

    def _topc_watch_loop(self) -> None:
        while not self._stop.is_set():
            self._stop.wait(4)
            if self._stop.is_set():
                break
            try:
                cfg = self._cfg_copy()
                if not bool(cfg.get("auto_pull_topc", True)):
                    continue
                with self._lock:
                    dev = dict(self.device) if self.device else None
                if not dev:
                    continue
                pulled = self.helper.poll_topc_folder(
                    dev["serial"],
                    Path(str(cfg.get("pull_dir", ""))),
                    str(cfg.get("remote_to_pc_dir", "/sdcard/Download/ToPC")),
                )
                if pulled:
                    self._log("[topc] pulled from phone: " + ", ".join(pulled))
            except Exception as exc:
                self._log(f"[topc] watcher error: {exc}")

    def _start_session_async(self, serial_override: str | None = None) -> None:
        if self._launching or self.scr.is_running():
            return
        self._launching = True
        self._push_state()
        cfg = self._cfg_copy()
        threading.Thread(
            target=self._launch_worker,
            args=(cfg, serial_override),
            name="launch",
            daemon=True,
        ).start()

    def _launch_worker(
        self, cfg: dict[str, Any], serial_override: str | None = None
    ) -> None:
        try:
            if serial_override:
                serial = serial_override
            else:
                prefer_wifi = bool(cfg.get("prefer_wifi", False))
                target = self._get_target(cfg)
                if (
                    (not target or (prefer_wifi and not target["is_wifi"]))
                    and bool(cfg.get("auto_connect_wifi", True))
                ):
                    ok, msg, f_ip, f_port = self.helper.discover_and_connect_wifi(
                        str(cfg.get("preferred_serial", "")),
                        str(cfg.get("wifi_ip", "")),
                        int(cfg.get("wifi_port", 5555)),
                    )
                    if ok:
                        self._log(f"[wifi] {msg}")
                        if f_ip:
                            self._remember_wifi_target(f_ip, f_port)
                        target = self.helper.find_target_device(
                            str(cfg.get("preferred_serial", "")),
                            f_ip or str(cfg.get("wifi_ip", "")),
                            f_port or int(cfg.get("wifi_port", 5555)),
                            prefer_wifi=prefer_wifi,
                        )
                if not target:
                    self._log("[launch] Pixel 6 not connected — cannot start DeX")
                    return
                serial = target["serial"]

            self._log(f"[launch] starting Pixel DeX session on {serial} ...")
            if self.scr.start(serial, cfg, self._handle_scrcpy_event):
                with self._lock:
                    self.session_running = True
                self._push_state()
        except Exception as exc:
            self._log(f"[launch] error: {exc}")
        finally:
            self._launching = False
            self._push_state()

    def _handle_scrcpy_event(self, event: tuple[str, Any]) -> None:
        kind, payload = event
        if kind == "log":
            self._log(str(payload))
        elif kind == "vd_ready":
            self.vd_id = int(payload)
            self._log(f"[scrcpy] virtual DeX display ready (id={payload})")
            cfg = self._cfg_copy()
            threading.Thread(
                target=self._sync_android_theme,
                args=(
                    str(cfg.get("ui_theme", "material_you")),
                    str(cfg.get("ui_mode", "dark")),
                ),
                name="sync-android-theme",
                daemon=True,
            ).start()
            self._push_state()
        elif kind == "exited":
            with self._lock:
                self.session_running = False
                self.vd_id = None
                self._launching = False
            self._log(f"[scrcpy] session exited (code {payload})")
            self._push_state()

    def _stop_session_async(self) -> None:
        self._log("[scrcpy] stopping Pixel DeX ...")

        def worker() -> None:
            try:
                self.scr.stop()
            except Exception as exc:
                self._log(f"[stop] error: {exc}")
            finally:
                with self._lock:
                    self.session_running = False
                    self.vd_id = None
                self._log("[scrcpy] Pixel DeX stopped")
                self._push_state()

        threading.Thread(target=worker, name="stop-session", daemon=True).start()

    def _auto_start_worker(self) -> None:
        time.sleep(1.2)
        if self.scr.is_running() or self._launching or self._stop.is_set():
            return
        cfg = self._cfg_copy()
        prefer_wifi = bool(cfg.get("prefer_wifi", False))
        target = self._get_target(cfg)
        if (
            (not target or (prefer_wifi and not target["is_wifi"]))
            and bool(cfg.get("auto_connect_wifi", True))
        ):
            ok, msg, f_ip, f_port = self.helper.discover_and_connect_wifi(
                str(cfg.get("preferred_serial", "")),
                str(cfg.get("wifi_ip", "")),
                int(cfg.get("wifi_port", 5555)),
            )
            if ok:
                self._log(f"[auto] {msg}")
                if f_ip:
                    self._remember_wifi_target(f_ip, f_port)
                target = self.helper.find_target_device(
                    str(cfg.get("preferred_serial", "")),
                    f_ip or str(cfg.get("wifi_ip", "")),
                    f_port or int(cfg.get("wifi_port", 5555)),
                    prefer_wifi=prefer_wifi,
                )
        if target:
            self._log(f"[auto] Pixel 6 found on {target['serial']} — starting DeX")
            self._start_session_async(target["serial"])

    def _enable_wifi_worker(self, cfg: dict[str, Any]) -> None:
        try:
            usb_serial = self._find_usb_serial(cfg)
            if not usb_serial:
                msg = "No USB device found — use Scan & Connect or Pair Wireless (cable-free)."
                self._log(f"[wifi] {msg}")
                self._set_wifi_banner(msg, "err")
                return
            was_running = self.scr.is_running()
            port = 5555
            ok, payload = self.helper.enable_wifi_adb(usb_serial, port)
            if ok:
                ip = payload
                wifi_serial = f"{ip}:{port}"
                self._remember_wifi_target(ip, port)
                self._enable_prefer_wifi()
                self._log(f"[wifi] connected over Wi-Fi: {wifi_serial} — safe to unplug USB")
                self._set_wifi_banner(f"Connected over Wi-Fi ({wifi_serial}) — safe to unplug USB.", "ok")
                with self._lock:
                    self.device = None
                if was_running:
                    self._log(f"[wifi] switching active DeX stream to {wifi_serial} ...")
                    try:
                        self.scr.stop()
                    except Exception:
                        pass
                    time.sleep(0.5)
                    self._start_session_async(wifi_serial)
            else:
                self._log(f"[wifi] failed: {payload}")
                self._set_wifi_banner(f"Failed: {payload}", "err")
        except Exception as exc:
            self._log(f"[wifi] error: {exc}")
            self._set_wifi_banner(f"Error: {exc}", "err")

    def _connect_wifi_worker(self, cfg: dict[str, Any]) -> None:
        ip = str(cfg.get("wifi_ip", "")).strip()
        port = int(cfg.get("wifi_port", 5555))
        preferred = str(cfg.get("preferred_serial", ""))

        if ip and self.helper.probe_adb_port(ip, port, timeout=1.8):
            ok, msg = self.helper.connect_wifi(ip, port)
            self._log(f"[wifi] {msg}")
            if ok:
                self._enable_prefer_wifi()
                with self._lock:
                    self.device = None
                self._set_wifi_banner(f"Connected: {ip}:{port}", "ok")
                return

        ok, msg, f_ip, f_port = self.helper.discover_and_connect_wifi(preferred, ip, port)
        self._log(f"[wifi] {msg}")
        if ok:
            if f_ip:
                self._remember_wifi_target(f_ip, f_port)
            self._enable_prefer_wifi()
            with self._lock:
                self.device = None
            self._set_wifi_banner(msg, "ok")
        else:
            if f_ip and f_ip != ip:
                self._remember_wifi_target(f_ip)
            self._set_wifi_banner(msg, "err")

    def _screenshot_worker(self, cfg: dict[str, Any]) -> None:
        target = self._get_target(cfg)
        if not target:
            self._log("[shot] Pixel 6 not connected")
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = Path(str(cfg.get("pull_dir", ""))) / f"screenshot_{stamp}.png"
        self._set_transfer_status(f"Capturing {out_path.name} ...")
        ok, msg = self.helper.take_screenshot(target["serial"], self.vd_id, out_path)
        if ok:
            path = Path(msg)
            if copy_image_to_clipboard(path):
                self._log(f"[shot] saved & copied image to clipboard: {path}")
            else:
                self._log(f"[shot] saved: {path}")
        else:
            self._log(f"[shot] failed: {msg}")
        self._set_transfer_status("Ready.")

    def _push_worker(self, paths: list[str]) -> None:
        cfg = self._cfg_copy()
        target = self._get_target(cfg)
        if not target:
            self._set_transfer_status("Pixel 6 not connected.")
            self._log("[push] Pixel 6 not connected")
            return
        remote = str(cfg.get("remote_from_pc_dir", "/sdcard/Download/FromPC"))
        names = ", ".join(Path(p).name for p in paths[:4])
        if len(paths) > 4:
            names += f" (+{len(paths) - 4} more)"
        self._set_transfer_status(f"Sending {names} ...")
        self._log(f"[push] sending {len(paths)} item(s) to {remote}/ ...")
        pushed, errors = self.helper.push_paths(target["serial"], paths, remote)
        for err in errors:
            self._log(f"[push] {err}")
        self._log(f"[push] done — {pushed} item(s) pushed, {len(errors)} error(s)")
        self._set_transfer_status(
            f"Sent {pushed} item(s)" + (f", {len(errors)} error(s)" if errors else "") + "."
        )

    def _pull_worker(self, remote_paths: list[str]) -> None:
        cfg = self._cfg_copy()
        target = self._get_target(cfg)
        if not target:
            with self._lock:
                self.browser_status = "Pixel 6 not connected."
            self._push_state()
            return
        local_dir = Path(str(cfg.get("pull_dir", "")))
        pulled = 0
        for remote in remote_paths:
            ok, msg = self.helper.pull_path(target["serial"], remote, local_dir)
            if ok:
                pulled += 1
                self._log(f"[pull] {Path(remote).name} -> {local_dir}")
            else:
                self._log(f"[pull] failed {remote}: {msg}")
        status = f"Pulled {pulled} item(s)." if pulled else "Pull failed."
        with self._lock:
            self.browser_status = status
        self._push_state()

    # ------------------------------------------------------------------ #
    # System Tray & Lifecycle
    # ------------------------------------------------------------------ #
    def _setup_tray(self) -> None:
        if not HAS_PYSTRAY:
            return
        try:
            menu = pystray.Menu(
                pystray.MenuItem("Show Pixel DeX", self._tray_show, default=True),
                pystray.MenuItem("Launch DeX", self._tray_launch),
                pystray.MenuItem("Stop DeX", self._tray_stop),
                pystray.MenuItem("Open Transfers Folder", self._tray_open),
                pystray.MenuItem("Exit", self._tray_exit),
            )
            self.tray_icon = pystray.Icon("PixelDeX", self.icon_img, "Pixel DeX", menu)
            threading.Thread(target=self.tray_icon.run, name="tray", daemon=True).start()
        except Exception as exc:
            self.tray_icon = None
            self._log(f"[tray] failed to start: {exc}")

    def _tray_show(self, _icon: Any = None) -> None:
        if self.window:
            try:
                self.window.show()
                self.window.restore()
            except Exception:
                pass

    def _tray_launch(self, _icon: Any = None) -> None:
        if not (self.session_running or self.scr.is_running() or self._launching):
            self._start_session_async()

    def _tray_stop(self, _icon: Any = None) -> None:
        if self.session_running or self.scr.is_running():
            self._stop_session_async()

    def _tray_open(self, _icon: Any = None) -> None:
        self.open_transfers_folder()

    def _tray_exit(self, _icon: Any = None) -> None:
        self._exit_app()

    def _on_window_closing(self) -> bool:
        if self._exiting:
            return True
        if self.window and self.tray_icon is not None:
            try:
                self.window.hide()
                self._log("Minimized to tray — USB & wireless auto-connect active")
                return False
            except Exception:
                return True
        self._exit_app()
        return True

    def _on_window_loaded(self) -> None:
        self._ready = True
        self._bind_drag_and_drop()
        self._push_state()

    def _bind_drag_and_drop(self) -> None:
        if not self.window or DOMEventHandler is None:
            return
        try:
            def on_drop(event: dict[str, Any]) -> None:
                files = event.get("dataTransfer", {}).get("files", [])
                paths = [
                    f["pywebviewFullPath"]
                    for f in files
                    if isinstance(f, dict) and f.get("pywebviewFullPath")
                ]
                if paths:
                    threading.Thread(
                        target=self._push_worker, args=(paths,), name="drop-push", daemon=True
                    ).start()

            self.window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
        except Exception as exc:
            self._log(f"[dnd] drag & drop hook skipped: {exc}")

    def _exit_app(self) -> None:
        if self._exiting:
            return
        self._exiting = True
        self._stop.set()
        try:
            self.scr.stop()
        except Exception:
            pass
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        if self.window is not None:
            try:
                self.window.destroy()
            except Exception:
                pass

    def run(self) -> None:
        if not HAS_WEBVIEW:
            raise RuntimeError("pywebview is required. Run: python -m pip install pywebview")

        self._log(
            f"Pixel DeX ready — scrcpy: {appconfig.SCRCPY_EXE or 'not found'} | "
            f"adb: {appconfig.ADB_EXE or 'not found'}"
        )
        self._setup_tray()

        threading.Thread(
            target=self._device_watch_loop, name="device-watcher", daemon=True
        ).start()
        threading.Thread(
            target=self._topc_watch_loop, name="topc-watcher", daemon=True
        ).start()
        if self._auto_start:
            threading.Thread(
                target=self._auto_start_worker, name="auto-start", daemon=True
            ).start()

        bg = "#111318" if self.cfg.get("ui_mode", "dark") == "dark" else "#F7F9FF"
        self.window = webview.create_window(
            "Pixel DeX — Android 16 Desktop",
            url=str(UI_DIR / "index.html"),
            js_api=_JsApi(self),
            width=980,
            height=680,
            min_size=(820, 560),
            hidden=self._start_minimized,
            background_color=bg,
        )
        self.window.events.closing += self._on_window_closing
        self.window.events.loaded += self._on_window_loaded

        icon_arg = str(self._ico_path) if self._ico_path.is_file() else None
        webview.start(gui="edgechromium", icon=icon_arg)


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def main() -> int:
    parser = argparse.ArgumentParser(
        prog="PixelDeX",
        description="Pixel DeX — Android 16 desktop client & file bridge",
    )
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="start hidden in the system tray (for Windows startup)",
    )
    parser.add_argument(
        "--auto-start",
        action="store_true",
        help="immediately launch a DeX session if the Pixel 6 is connected",
    )
    args = parser.parse_args()
    app = PixelDeXApp(start_minimized=args.minimized, auto_start=args.auto_start)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
