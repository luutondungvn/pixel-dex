"""Thin, thread-safe wrapper around the bundled ``adb.exe``.

Every subprocess call uses ``CREATE_NO_WINDOW`` so no black console window
ever flashes on the Windows desktop.  All methods return plain tuples /
dicts so results can be marshalled back to the Tk main loop safely.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any

#: Keyword used to suppress console windows on Windows.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_IPV4_RE = re.compile(r"\binet\s+(\d{1,3}(?:\.\d{1,3}){3})")


class AdbHelper:
    """Convenience wrapper around a single ``adb.exe`` binary."""

    def __init__(self, adb_path: Path) -> None:
        self.adb_path = Path(adb_path)

    # ------------------------------------------------------------------ #
    # Low level helpers
    # ------------------------------------------------------------------ #
    def _run(self, args: list[str], timeout: int = 15) -> tuple[int, str, str]:
        """Run ``adb <args>`` hidden and return ``(rc, stdout, stderr)``."""
        cmd = [str(self.adb_path), *args]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout,
                creationflags=_NO_WINDOW,
            )
        except subprocess.TimeoutExpired:
            return 124, "", f"adb timed out after {timeout}s: {' '.join(args)}"
        except OSError as exc:
            return 1, "", f"failed to launch adb: {exc}"
        return (
            proc.returncode,
            (proc.stdout or ""),
            (proc.stderr or ""),
        )

    def ensure_server(self) -> None:
        """Start the adb daemon if it is not already running."""
        self._run(["start-server"])

    # ------------------------------------------------------------------ #
    # Device discovery
    # ------------------------------------------------------------------ #
    def list_devices(self) -> list[dict[str, Any]]:
        """Parse ``adb devices -l`` into a list of device dictionaries.

        Each entry has exactly the keys ``serial``, ``state``, ``model``,
        ``product`` and ``is_wifi``.
        """
        _, out, _ = self._run(["devices", "-l"])
        devices: list[dict[str, Any]] = []
        for line in out.splitlines():
            line = line.strip()
            if not line or line.startswith("List of devices") or line.startswith("*"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            fields: dict[str, str] = {}
            for token in parts[2:]:
                if ":" in token:
                    key, _, value = token.partition(":")
                    fields[key] = value
            model = fields.get("model", "").replace("_", " ")
            product = fields.get("product", "")
            devices.append(
                {
                    "serial": serial,
                    "state": state,
                    "model": model,
                    "product": product,
                    "is_wifi": ":" in serial,
                }
            )
        return devices

    @staticmethod
    def _is_pixel_like(device: dict[str, Any]) -> bool:
        haystack = f"{device.get('model', '')} {device.get('product', '')}".lower()
        return "pixel" in haystack or "oriole" in haystack

    def find_target_device(
        self,
        preferred_serial: str,
        wifi_ip: str,
        wifi_port: int,
    ) -> dict[str, Any] | None:
        """Find the connected Pixel 6 following the documented priority:

        1. USB exact match on ``preferred_serial``
        2. Any USB device whose model/product contains ``Pixel`` or ``oriole``
        3. Wi-Fi match on ``{wifi_ip}:{wifi_port}``
        4. Any connected Wi-Fi device matching Pixel
        """
        devices = [d for d in self.list_devices() if d["state"] == "device"]
        usb = [d for d in devices if not d["is_wifi"]]
        wifi = [d for d in devices if d["is_wifi"]]

        for d in usb:
            if d["serial"] == preferred_serial:
                return d
        for d in usb:
            if self._is_pixel_like(d):
                return d
        wifi_target = f"{wifi_ip}:{wifi_port}"
        for d in wifi:
            if d["serial"] == wifi_target:
                return d
        for d in wifi:
            if self._is_pixel_like(d):
                return d
        return None

    def get_wifi_ip(self, serial: str) -> str | None:
        """Return the IPv4 address of ``wlan0`` on the device, if any."""
        _, out, _ = self._run(
            ["-s", serial, "shell", "ip", "-4", "addr", "show", "wlan0"]
        )
        match = _IPV4_RE.search(out)
        return match.group(1) if match else None

    # ------------------------------------------------------------------ #
    # Wi-Fi adb
    # ------------------------------------------------------------------ #
    def enable_wifi_adb(self, usb_serial: str, port: int = 5555) -> tuple[bool, str]:
        """Switch a USB-attached device to TCP mode and connect to it."""
        ip = self.get_wifi_ip(usb_serial)
        if not ip:
            return False, "could not read Wi-Fi IP from device"
        rc, out, err = self._run(["-s", usb_serial, "tcpip", str(port)], timeout=10)
        if rc != 0:
            return False, (err or out or "tcpip mode failed").strip()
        time.sleep(1.5)
        ok, msg = self.connect_wifi(ip, port)
        if ok:
            return True, ip
        return False, msg

    def connect_wifi(self, ip: str, port: int = 5555) -> tuple[bool, str]:
        """``adb connect`` to ``ip:port``."""
        rc, out, err = self._run(["connect", f"{ip}:{port}"], timeout=10)
        msg = (out or err or "").strip() or f"connect {ip}:{port} -> rc={rc}"
        ok = (
            rc == 0
            and "connected to" in out.lower()
            and "failed" not in out.lower()
        )
        return ok, msg

    def disconnect_wifi(self, ip: str, port: int = 5555) -> tuple[bool, str]:
        """``adb disconnect`` from ``ip:port``."""
        rc, out, err = self._run(["disconnect", f"{ip}:{port}"], timeout=10)
        msg = (out or err or "").strip() or f"disconnect {ip}:{port} -> rc={rc}"
        return rc == 0, msg

    # ------------------------------------------------------------------ #
    # Device / display settings
    # ------------------------------------------------------------------ #
    def ensure_desktop_settings(self, serial: str) -> None:
        """Force free-form / desktop behaviour and create the bridge folders."""
        script = (
            "settings put global force_desktop_mode_on_external_displays 1 && "
            "settings put global force_resizable_activities 1 && "
            "settings put global enable_non_resizable_multi_window 1 && "
            "settings put global enable_freeform_support 1 && "
            "settings put global override_desktop_experience_features 1 && "
            "mkdir -p /sdcard/Download/FromPC && "
            "mkdir -p /sdcard/Download/ToPC"
        )
        self._run(["-s", serial, "shell", script], timeout=20)

    def is_package_installed(self, serial: str, pkg: str) -> bool:
        """True when ``pm path <pkg>`` reports an installed package."""
        rc, out, _ = self._run(["-s", serial, "shell", "pm", "path", pkg])
        return rc == 0 and "package:" in out

    def install_and_setup_launcher(
        self, serial: str, apk_path: Path | str
    ) -> tuple[bool, str]:
        """Install the custom launcher APK and grant its special permissions."""
        rc, out, err = self._run(
            ["-s", serial, "install", "-r", str(apk_path)], timeout=120
        )
        if rc != 0 or "Success" not in (out + err):
            msg = (err or out or "install failed").strip()
            return False, f"install failed: {msg}"
        pkg = "com.pixeldex.launcher"
        # Usage stats (for the launcher's recents / overview handling).
        self._run(
            ["-s", serial, "shell", "appops", "set", pkg, "GET_USAGE_STATS", "allow"]
        )
        # Notification listener.
        self._run(
            [
                "-s",
                serial,
                "shell",
                "cmd",
                "notification",
                "allow_listener",
                f"{pkg}/{pkg}.DexNotificationListener",
            ]
        )
        return True, f"{pkg} installed and configured"

    def wake_device(self, serial: str) -> None:
        """Wake the device screen (KEYCODE_WAKEUP)."""
        self._run(["-s", serial, "shell", "input", "keyevent", "WAKEUP"])

    def get_battery_info(self, serial: str) -> dict[str, Any] | None:
        """Parse ``dumpsys battery`` -> ``{"level": int, "charging": bool}``."""
        _, out, _ = self._run(["-s", serial, "shell", "dumpsys", "battery"])
        level: int | None = None
        charging = False
        for line in out.splitlines():
            stripped = line.strip()
            if stripped.startswith("level:"):
                try:
                    level = int(stripped.split(":", 1)[1].strip())
                except ValueError:
                    level = None
            elif stripped.endswith("powered: true"):
                charging = True
            elif stripped.startswith("status:") and not charging:
                try:
                    # 2 == BatteryManager.BATTERY_STATUS_CHARGING
                    charging = int(stripped.split(":", 1)[1].strip()) == 2
                except ValueError:
                    pass
        if level is None:
            return None
        return {"level": level, "charging": charging}

    def take_screenshot(
        self, serial: str, display_id: int | None, out_path: Path
    ) -> tuple[bool, str]:
        """Capture a screenshot of ``display_id`` (DeX virtual display).

        Tries ``screencap -d <display_id>`` first when a display id is known
        and falls back to the default display.  The image is pulled to
        ``out_path`` and the remote temp file is removed afterwards.
        """
        remote = "/data/local/tmp/pixeldex_shot.png"
        attempts: list[list[str]] = []
        if display_id is not None:
            attempts.append(
                [
                    "-s",
                    serial,
                    "shell",
                    "screencap",
                    "-d",
                    str(display_id),
                    "-p",
                    remote,
                ]
            )
        attempts.append(["-s", serial, "shell", "screencap", "-p", remote])

        captured = False
        last_err = ""
        for attempt in attempts:
            rc, out, err = self._run(attempt, timeout=30)
            if rc == 0:
                captured = True
                break
            last_err = (err or out or "screencap failed").strip()
        if not captured:
            self._run(["-s", serial, "shell", "rm", "-f", remote])
            return False, last_err or "screencap failed"

        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._run(["-s", serial, "shell", "rm", "-f", remote])
            return False, f"cannot create output folder: {exc}"

        rc, out, err = self._run(
            ["-s", serial, "pull", remote, str(out_path)], timeout=60
        )
        self._run(["-s", serial, "shell", "rm", "-f", remote])
        if rc != 0 or not out_path.is_file():
            return False, (err or out or "pull failed").strip()
        return True, str(out_path)

    # ------------------------------------------------------------------ #
    # File bridge: PC -> phone
    # ------------------------------------------------------------------ #
    def push_paths(
        self,
        serial: str,
        local_paths: list[str],
        remote_dir: str = "/sdcard/Download/FromPC",
    ) -> tuple[int, list[str]]:
        """Push files/folders to the phone and trigger a media scan.

        Returns ``(pushed_count, errors)``.
        """
        errors: list[str] = []
        pushed = 0
        remote_dir = remote_dir.rstrip("/") or "/"
        self._run(["-s", serial, "shell", f"mkdir -p {shlex.quote(remote_dir)}"])

        for local in local_paths:
            src = Path(local)
            if not src.exists():
                errors.append(f"not found: {local}")
                continue
            rc, out, err = self._run(
                ["-s", serial, "push", str(src), f"{remote_dir}/"], timeout=300
            )
            if rc != 0:
                errors.append(f"push failed {src.name}: {(err or out).strip()}")
                continue
            pushed += 1
            if src.is_file():
                remote_file = f"{remote_dir}/{src.name}"
                uri = shlex.quote(f"file://{remote_file}")
                self._run(
                    [
                        "-s",
                        serial,
                        "shell",
                        "am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE "
                        f"-d {uri}",
                    ]
                )
        return pushed, errors

    # ------------------------------------------------------------------ #
    # File bridge: phone -> PC
    # ------------------------------------------------------------------ #
    def list_remote_dir(
        self, serial: str, remote_dir: str = "/sdcard"
    ) -> list[dict[str, Any]]:
        """List ``remote_dir`` -> sorted ``[{"name","is_dir","path"}, ...]``.

        Directories are listed before files; ``.`` and ``..`` are filtered out.
        """
        rc, out, _ = self._run(
            ["-s", serial, "shell", f"ls -1p {shlex.quote(remote_dir)}"], timeout=30
        )
        if rc != 0:
            return []
        entries: list[dict[str, Any]] = []
        base = remote_dir.rstrip("/")
        for raw in out.splitlines():
            name = raw.strip()
            if not name or name in (".", ".."):
                continue
            is_dir = name.endswith("/")
            if is_dir:
                name = name[:-1]
            if not name or name in (".", ".."):
                continue
            entries.append(
                {
                    "name": name,
                    "is_dir": is_dir,
                    "path": f"{base}/{name}",
                }
            )
        entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
        return entries

    def pull_path(
        self, serial: str, remote_path: str, local_dir: Path
    ) -> tuple[bool, str]:
        """Pull ``remote_path`` into ``local_dir`` (created when missing)."""
        try:
            local_dir = Path(local_dir)
            local_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return False, f"cannot create local folder: {exc}"
        rc, out, err = self._run(
            ["-s", serial, "pull", remote_path, str(local_dir)], timeout=600
        )
        if rc != 0:
            return False, (err or out or "pull failed").strip()
        return True, str(local_dir)

    def poll_topc_folder(
        self,
        serial: str,
        local_dir: Path,
        remote_dir: str = "/sdcard/Download/ToPC",
    ) -> list[str]:
        """Pull every regular file from ``remote_dir`` to ``local_dir``.

        The remote copy is deleted **only** after the local file exists with a
        size greater than zero.  Returns the list of pulled file names.
        """
        pulled: list[str] = []
        local_dir = Path(local_dir)
        for entry in self.list_remote_dir(serial, remote_dir):
            if entry["is_dir"]:
                continue
            ok, _ = self.pull_path(serial, entry["path"], local_dir)
            if not ok:
                continue
            local_file = local_dir / entry["name"]
            try:
                if not local_file.is_file() or local_file.stat().st_size <= 0:
                    continue
            except OSError:
                continue
            self._run(
                ["-s", serial, "shell", f"rm -f -- {shlex.quote(entry['path'])}"]
            )
            pulled.append(entry["name"])
        return pulled


__all__ = ["AdbHelper"]
