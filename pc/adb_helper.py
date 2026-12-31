"""Thin, thread-safe wrapper around the bundled ``adb.exe``.

Every subprocess call uses ``CREATE_NO_WINDOW`` so no black console window
ever flashes on the Windows desktop.  All methods return plain tuples /
dicts so results can be marshalled back to the Tk main loop safely.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import ipaddress
import re
import shlex
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

#: Keyword used to suppress console windows on Windows.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_IPV4_RE = re.compile(r"\binet\s+(\d{1,3}(?:\.\d{1,3}){3})")
_SRC_IPV4_RE = re.compile(r"\bsrc\s+(\d{1,3}(?:\.\d{1,3}){3})")
_ARP_IFACE_RE = re.compile(r"Interface:\s*(\d{1,3}(?:\.\d{1,3}){3})", re.IGNORECASE)
_ARP_ENTRY_RE = re.compile(
    r"^\s*(\d{1,3}(?:\.\d{1,3}){3})\s+([0-9a-fA-F]{2}(?:-[0-9a-fA-F]{2}){5})\s+(\S+)"
)
_MDNS_ADDR_RE = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){3}):(\d+)$")
_HOTSPOT_PREFIX = "192.168.137."
_ROOT_TASK_RE = re.compile(r"RootTask id=(\d+).*?\bdisplayId=(\d+)")
_TASK_LINE_RE = re.compile(r"taskId=(\d+):\s*([^/\s]+)/")
_TASK_BOUNDS_RE = re.compile(r"bounds=\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
_WIFI_SSID_RE = re.compile(r'Wifi is connected to "([^"]*)"')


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
    @staticmethod
    def is_wifi_serial(serial: str) -> bool:
        """True for ``ip:port`` or Android 11+ mDNS wireless ADB serials."""
        return (
            ":" in serial
            or "._adb-tls-connect._tcp" in serial
            or "._adb._tcp" in serial
        )

    @staticmethod
    def is_hotspot_ip(ip_or_serial: str) -> bool:
        """True when an IP or ``ip:port`` serial belongs to Windows Mobile Hotspot."""
        host = ip_or_serial.split(":", 1)[0].strip()
        return host.startswith(_HOTSPOT_PREFIX)

    @staticmethod
    def parse_host_port(raw: str, default_port: int = 5555) -> tuple[str, int]:
        """Parse ``ip`` or ``ip:port`` into ``(host, port)``."""
        text = raw.strip()
        if ":" in text:
            host, _, port_s = text.rpartition(":")
            try:
                port = int(port_s.strip())
                if 1 <= port <= 65535:
                    return host.strip(), port
            except ValueError:
                pass
            return host.strip(), default_port
        return text, default_port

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
                    "is_wifi": self.is_wifi_serial(serial),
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
        prefer_wifi: bool = False,
    ) -> dict[str, Any] | None:
        """Find the connected Pixel 6.

        Default priority (``prefer_wifi=False``): USB exact -> USB Pixel ->
        Wi-Fi mDNS/exact -> Wi-Fi Pixel.  When ``prefer_wifi=True``, Wi-Fi
        matches are checked before USB.
        """
        devices = [d for d in self.list_devices() if d["state"] == "device"]
        usb = [d for d in devices if not d["is_wifi"]]
        wifi = [d for d in devices if d["is_wifi"]]

        def pick_usb() -> dict[str, Any] | None:
            for d in usb:
                if d["serial"] == preferred_serial:
                    return d
            for d in usb:
                if self._is_pixel_like(d):
                    return d
            return None

        def pick_wifi() -> dict[str, Any] | None:
            if preferred_serial:
                for d in wifi:
                    if preferred_serial in d["serial"]:
                        return d
            wifi_target = f"{wifi_ip}:{wifi_port}" if wifi_ip else ""
            if wifi_target:
                for d in wifi:
                    if d["serial"] == wifi_target:
                        return d
            for d in wifi:
                if self._is_pixel_like(d):
                    return d
            return None

        if prefer_wifi:
            return pick_wifi() or pick_usb()
        return pick_usb() or pick_wifi()

    def get_wifi_ip(self, serial: str) -> str | None:
        """Return the active Wi-Fi IPv4 address on the device, if any."""
        for cmd in (
            ["-s", serial, "shell", "ip", "-4", "addr", "show", "wlan0"],
            ["-s", serial, "shell", "ip", "-4", "route", "get", "1.1.1.1"],
            ["-s", serial, "shell", "ip", "-4", "addr", "show", "scope", "global"],
        ):
            _, out, _ = self._run(cmd, timeout=8)
            match = _SRC_IPV4_RE.search(out) or _IPV4_RE.search(out)
            if match:
                ip = match.group(1)
                if not ip.startswith(("127.", "169.254.")):
                    return ip
        return None

    # ------------------------------------------------------------------ #
    # Wi-Fi adb, mDNS & Windows Hotspot / LAN discovery
    # ------------------------------------------------------------------ #
    @staticmethod
    def _parse_mdns_output(out: str) -> list[dict[str, Any]]:
        """Parse ``adb mdns services`` output."""
        services: list[dict[str, Any]] = []
        for raw in out.splitlines():
            line = raw.strip()
            if not line or line.lower().startswith("list of"):
                continue
            parts = line.split()
            if len(parts) < 3:
                continue
            instance, service, addr = parts[0], parts[1], parts[-1]
            m = _MDNS_ADDR_RE.match(addr)
            if not m:
                continue
            services.append(
                {
                    "instance": instance,
                    "service": service,
                    "ip": m.group(1),
                    "port": int(m.group(2)),
                    "addr": addr,
                }
            )
        return services

    def list_mdns_services(self) -> list[dict[str, Any]]:
        """Return wireless ADB services advertised over mDNS."""
        rc, out, _ = self._run(["mdns", "services"], timeout=5)
        if rc != 0:
            return []
        return self._parse_mdns_output(out)

    @staticmethod
    def _is_valid_lan_ip(ip_str: str) -> bool:
        try:
            addr = ipaddress.IPv4Address(ip_str)
        except ValueError:
            return False
        if (
            addr.is_loopback
            or addr.is_multicast
            or addr.is_link_local
            or addr.is_unspecified
            or addr == ipaddress.IPv4Address("255.255.255.255")
        ):
            return False
        last = int(ip_str.rsplit(".", 1)[1])
        if last in (0, 255):
            return False
        return addr.is_private

    @classmethod
    def _parse_arp_output(cls, out: str) -> list[tuple[str, str]]:
        """Extract ``(ip, source)`` candidates from Windows ``arp -a`` output.

        Windows Mobile Hotspot (``192.168.137.1``) lists connected phones as
        ``static`` ARP entries, so both ``static`` and ``dynamic`` unicast
        private IPs are collected, prioritizing hotspot clients first.
        """
        hotspot: list[str] = []
        lan: list[str] = []
        seen: set[str] = set()
        current_iface = ""

        for line in out.splitlines():
            m_iface = _ARP_IFACE_RE.search(line)
            if m_iface:
                current_iface = m_iface.group(1)
                continue
            m_entry = _ARP_ENTRY_RE.match(line)
            if not m_entry:
                continue
            ip, mac, _kind = m_entry.groups()
            if mac.lower() == "ff-ff-ff-ff-ff-ff" or ip == current_iface:
                continue
            if not cls._is_valid_lan_ip(ip) or ip in seen:
                continue
            seen.add(ip)
            if current_iface.startswith(_HOTSPOT_PREFIX) or ip.startswith(_HOTSPOT_PREFIX):
                hotspot.append(ip)
            else:
                lan.append(ip)

        result: list[tuple[str, str]] = [(ip, "hotspot") for ip in hotspot]
        result.extend((ip, "wifi") for ip in lan)
        return result

    def get_network_candidates(self, saved_ip: str = "") -> list[tuple[str, str]]:
        """Return prioritized ``(ip, source)`` list: hotspot -> saved -> same Wi-Fi."""
        try:
            proc = subprocess.run(
                ["arp", "-a"],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=5,
                creationflags=_NO_WINDOW,
            )
            arp_entries = self._parse_arp_output(proc.stdout or "")
        except Exception:
            arp_entries = []

        hotspot = [(ip, src) for ip, src in arp_entries if src == "hotspot"]
        lan = [(ip, src) for ip, src in arp_entries if src != "hotspot"]

        ordered: list[tuple[str, str]] = []
        seen: set[str] = set()
        for ip, src in hotspot:
            if ip not in seen:
                seen.add(ip)
                ordered.append((ip, src))

        clean_saved = saved_ip.strip()
        if clean_saved and self._is_valid_lan_ip(clean_saved) and clean_saved not in seen:
            seen.add(clean_saved)
            ordered.append((clean_saved, "saved"))

        for ip, src in lan:
            if ip not in seen:
                seen.add(ip)
                ordered.append((ip, src))
        return ordered

    @staticmethod
    def probe_adb_port(ip: str, port: int, timeout: float = 1.8) -> bool:
        """Fast TCP reachability check before ``adb connect``."""
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                return True
        except OSError:
            return False

    def prune_offline_wifi(self) -> list[str]:
        """Disconnect stale ``offline`` Wi-Fi ADB targets."""
        removed: list[str] = []
        for d in self.list_devices():
            if d["is_wifi"] and d["state"] == "offline":
                self._run(["disconnect", d["serial"]], timeout=5)
                removed.append(d["serial"])
        return removed

    def pair_wifi(self, addr: str, code: str) -> tuple[bool, str]:
        """Pair with an Android 11+ device via Wireless Debugging pairing code."""
        clean_addr = addr.strip()
        clean_code = code.strip()
        if ":" not in clean_addr or not clean_code:
            return False, "enter IP:Port and 6-digit pairing code"
        rc, out, err = self._run(["pair", clean_addr, clean_code], timeout=20)
        msg = (out or err or "").strip() or f"pair {clean_addr} -> rc={rc}"
        ok = rc == 0 and "successfully paired" in msg.lower()
        return ok, msg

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
            and "cannot" not in out.lower()
        )
        return ok, msg

    def disconnect_wifi(self, ip: str, port: int = 5555) -> tuple[bool, str]:
        """``adb disconnect`` from ``ip:port``."""
        rc, out, err = self._run(["disconnect", f"{ip}:{port}"], timeout=10)
        msg = (out or err or "").strip() or f"disconnect {ip}:{port} -> rc={rc}"
        return rc == 0, msg

    def _check_connected_addr(self, addr: str) -> str | None:
        """Return device state for ``addr`` from ``adb devices -l`` (or None)."""
        for d in self.list_devices():
            if d["serial"] == addr:
                return str(d["state"])
        return None

    def discover_and_connect_wifi(
        self,
        preferred_serial: str = "",
        saved_ip: str = "",
        port: int = 5555,
    ) -> tuple[bool, str, str, int]:
        """Auto-discover and connect a wireless Pixel over Hotspot or same Wi-Fi.

        Order:
        1. Prune stale ``offline`` Wi-Fi entries & check if already connected.
        2. mDNS services (``_adb-tls-connect._tcp`` / ``_adb._tcp``).
        3. Parallel TCP port probe across Windows Hotspot (``192.168.137.*``),
           saved IP, and same-subnet LAN ARP neighbors.
        """
        self.prune_offline_wifi()

        # Already connected over Wi-Fi?
        existing = self.find_target_device(preferred_serial, saved_ip, port)
        if existing and existing["is_wifi"]:
            host, p = self.parse_host_port(existing["serial"], port)
            return True, f"already connected: {existing['serial']}", host, p

        # 1. Android 11+ Wireless Debugging / mDNS discovery.
        mdns = self.list_mdns_services()
        connect_svcs = [
            s
            for s in mdns
            if s["service"] in ("_adb-tls-connect._tcp", "_adb._tcp")
        ]
        connect_svcs.sort(
            key=lambda s: (
                0 if (preferred_serial and preferred_serial in s["instance"]) else 1,
                0 if self.is_hotspot_ip(s["ip"]) else 1,
                0 if s["service"] == "_adb-tls-connect._tcp" else 1,
            )
        )
        for svc in connect_svcs:
            ok, msg = self.connect_wifi(svc["ip"], svc["port"])
            if not ok:
                continue
            state = self._check_connected_addr(svc["addr"])
            if state == "device":
                return (
                    True,
                    f"connected via mDNS ({svc['addr']})",
                    svc["ip"],
                    svc["port"],
                )
            if state == "unauthorized":
                return (
                    False,
                    f"unauthorized at {svc['addr']} — tap Allow on phone",
                    svc["ip"],
                    svc["port"],
                )

        # 2. Fast parallel TCP probe across Windows Hotspot + saved IP + LAN.
        candidates = self.get_network_candidates(saved_ip)
        ports = [port] if port == 5555 else [port, 5555]
        checks = [(ip, p, src) for ip, src in candidates for p in ports]
        if checks:
            with ThreadPoolExecutor(max_workers=min(16, len(checks))) as pool:
                reachable_flags = list(
                    pool.map(lambda item: self.probe_adb_port(item[0], item[1]), checks)
                )
            for (ip, p, src), is_open in zip(checks, reachable_flags):
                if not is_open:
                    continue
                ok, _ = self.connect_wifi(ip, p)
                if not ok:
                    continue
                addr = f"{ip}:{p}"
                devices = self.list_devices()
                matched = next((d for d in devices if d["serial"] == addr), None)
                if not matched:
                    continue
                if matched["state"] == "unauthorized":
                    return (
                        False,
                        f"unauthorized at {addr} — tap Allow USB debugging on phone",
                        ip,
                        p,
                    )
                if matched["state"] == "device":
                    # If another non-Pixel device happens to expose 5555, skip it.
                    if matched["model"] and not self._is_pixel_like(matched):
                        self.disconnect_wifi(ip, p)
                        continue
                    label = "Windows Hotspot" if src == "hotspot" else src
                    return True, f"connected ({label}): {addr}", ip, p

        hotspot_ips = [ip for ip, src in candidates if src == "hotspot"]
        if hotspot_ips:
            return (
                False,
                f"hotspot client {hotspot_ips[0]} found, but ADB port {port} closed "
                "(enable Wireless Debugging + Pair Wireless, or run Enable Wi-Fi once over USB)",
                hotspot_ips[0],
                port,
            )
        return (
            False,
            "no wireless Pixel found on Hotspot or Wi-Fi (enable Wireless Debugging or USB tcpip)",
            "",
            port,
        )

    # ------------------------------------------------------------------ #
    # Device / display settings
    # ------------------------------------------------------------------ #
    def ensure_desktop_settings(self, serial: str) -> None:
        """Force freeform/desktop/universal-resizable behaviour, grant launcher permissions, and create bridge folders."""
        pkg = "com.pixeldex.launcher"
        acc = f"{pkg}/{pkg}.DexAccessibilityService"
        script = (
            "settings put global force_desktop_mode_on_external_displays 1; "
            "settings put global force_resizable_activities 1; "
            "settings put global enable_non_resizable_multi_window 1; "
            "settings put global enable_freeform_support 1; "
            "settings put global override_desktop_experience_features 1; "
            "wm set-multi-window-config --supportsNonResizable 1 --respectsActivityMinWidthHeight -1 2>/dev/null; "
            "wm set-letterbox-style --aspectRatio 0 --minAspectRatioForUnresizable 0 "
            "--isUserAppAspectRatioSettingsEnabled true --isUserAppAspectRatioFullscreenEnabled true 2>/dev/null; "
            f"appops set {pkg} SYSTEM_ALERT_WINDOW allow 2>/dev/null; "
            f"appops set {pkg} GET_USAGE_STATS allow 2>/dev/null; "
            f"cmd notification allow_listener {pkg}/{pkg}.DexNotificationListener 2>/dev/null; "
            f"CUR=$(settings get secure enabled_accessibility_services); "
            f"case \"$CUR\" in *{acc}*) ;; null|''|none) settings put secure enabled_accessibility_services {acc} ;; "
            f"*) settings put secure enabled_accessibility_services \"$CUR:{acc}\" ;; esac; "
            "settings put secure accessibility_enabled 1; "
            "mkdir -p /sdcard/Download/FromPC /sdcard/Download/ToPC"
        )
        self._run(["-s", serial, "shell", script], timeout=20)

    def configure_virtual_display(
        self,
        serial: str,
        display_id: int,
        width: int = 0,
        height: int = 0,
    ) -> None:
        """Force landscape & ignore portrait orientation locks on the virtual DeX display only."""
        d = int(display_id)
        marker = "/data/local/tmp/.pixeldex_compat_v2"
        script = (
            f"wm set-display-windowing-mode -d {d} 5 2>/dev/null; "
            f"wm set-ignore-orientation-request -d {d} true 2>/dev/null; "
            f"wm fixed-to-user-rotation -d {d} enabled 2>/dev/null; "
            f"wm user-rotation -d {d} lock 0 2>/dev/null; "
            f"if [ ! -f {marker} ]; then "
            "for p in com.facebook.katana com.facebook.orca com.instagram.android "
            "com.zhiliaoapp.musically com.ss.android.ugc.trill; do "
            "am compat enable OVERRIDE_ENABLE_COMPAT_IGNORE_REQUESTED_ORIENTATION $p 2>/dev/null; "
            "am compat enable OVERRIDE_ANY_ORIENTATION $p 2>/dev/null; "
            "am compat enable OVERRIDE_ANY_ORIENTATION_TO_USER $p 2>/dev/null; "
            "am compat enable OVERRIDE_USE_DISPLAY_LANDSCAPE_NATURAL_ORIENTATION $p 2>/dev/null; "
            "am compat enable FORCE_RESIZE_APP $p 2>/dev/null; "
            "done; "
            f"touch {marker}; "
            "fi; "
            "input keyevent WAKEUP"
        )
        self._run(["-s", serial, "shell", script], timeout=15)
        self.maximize_launcher_on_display(serial, d, width, height)

    def get_display_size(self, serial: str, display_id: int) -> tuple[int, int]:
        """Read the virtual display resolution via ``wm size -d``."""
        rc, out, _ = self._run(
            ["-s", serial, "shell", "wm", "size", "-d", str(int(display_id))],
            timeout=8,
        )
        match = re.search(r"Override size:\s*(\d+)x(\d+)", out)
        if not match:
            match = re.search(r"Physical size:\s*(\d+)x(\d+)", out)
        if not match:
            match = re.search(r"(\d+)x(\d+)", out)
        if match:
            return int(match.group(1)), int(match.group(2))
        return (1920, 1080)

    def maximize_launcher_on_display(
        self,
        serial: str,
        display_id: int,
        width: int = 0,
        height: int = 0,
    ) -> bool:
        """Launch the launcher fullscreen on ``display_id`` and resize its task if needed."""
        d = int(display_id)
        if width <= 0 or height <= 0:
            width, height = self.get_display_size(serial, d)
        w, h = int(width), int(height)
        rc, _, _ = self._run(
            [
                "-s",
                serial,
                "shell",
                "am",
                "start",
                "--display",
                str(d),
                "--windowingMode",
                "1",
                "-n",
                "com.pixeldex.launcher/.DesktopActivity",
            ],
            timeout=10,
        )

        def find_task() -> dict[str, Any] | None:
            for task in self.list_display_tasks(serial, d):
                if task["package"] == "com.pixeldex.launcher":
                    return task
            return None

        task = find_task()
        if task is None:
            time.sleep(0.35)
            task = find_task()
        if task is not None:
            if task.get("bounds") != (0, 0, w, h):
                self._run(
                    [
                        "-s",
                        serial,
                        "shell",
                        "am",
                        "task",
                        "resize",
                        str(task["task_id"]),
                        "0",
                        "0",
                        str(w),
                        str(h),
                    ],
                    timeout=10,
                )
            return True
        return rc == 0

    @staticmethod
    def _parse_stack_list_output(
        out: str, display_id: int | None = None
    ) -> list[dict[str, Any]]:
        """Parse Android 16 ``am stack list`` output into task dictionaries."""
        tasks: list[dict[str, Any]] = []
        current_root: int | None = None
        current_display: int | None = None
        for raw in out.splitlines():
            line = raw.strip()
            if "RootTask id=" in line:
                m_root = _ROOT_TASK_RE.search(line)
                if m_root:
                    current_root = int(m_root.group(1))
                    current_display = int(m_root.group(2))
                else:
                    current_root = None
                    current_display = None
                continue
            if current_root is None or current_display is None:
                continue
            m_task = _TASK_LINE_RE.search(line)
            if not m_task:
                continue
            package = m_task.group(2).strip()
            if not package or package == "unknown":
                continue
            if display_id is not None and current_display != int(display_id):
                continue
            m_bounds = _TASK_BOUNDS_RE.search(line)
            bounds: tuple[int, int, int, int] | None = None
            if m_bounds:
                bounds = (
                    int(m_bounds.group(1)),
                    int(m_bounds.group(2)),
                    int(m_bounds.group(3)),
                    int(m_bounds.group(4)),
                )
            tasks.append(
                {
                    "root_task_id": current_root,
                    "task_id": int(m_task.group(1)),
                    "display_id": current_display,
                    "package": package,
                    "bounds": bounds,
                    "visible": "visible=true" in line,
                }
            )
        return tasks

    def list_display_tasks(
        self, serial: str, display_id: int
    ) -> list[dict[str, Any]]:
        """Return app tasks currently present on ``display_id``."""
        _, out, _ = self._run(["-s", serial, "shell", "am", "stack", "list"], timeout=10)
        return self._parse_stack_list_output(out, display_id)

    def close_app_on_display(
        self, serial: str, display_id: int, package_name: str
    ) -> list[str]:
        """Close ``package_name`` on ``display_id`` and return remaining packages."""
        if not package_name or package_name == "com.pixeldex.launcher":
            return []
        d = int(display_id)
        tasks = self.list_display_tasks(serial, d)
        root_ids: list[int] = []
        for task in tasks:
            rid = int(task["root_task_id"])
            if task["package"] == package_name and rid not in root_ids:
                root_ids.append(rid)
        script = "".join(f"am stack remove {rid} 2>/dev/null; " for rid in root_ids)
        script += f"am force-stop {shlex.quote(package_name)} 2>/dev/null"
        self._run(["-s", serial, "shell", script], timeout=15)

        remaining: list[str] = []
        for task in self.list_display_tasks(serial, d):
            pkg = str(task["package"])
            if pkg != "com.pixeldex.launcher" and pkg not in remaining:
                remaining.append(pkg)
        self.broadcast_launcher(
            serial,
            "com.pixeldex.launcher.ACTION_TASKS_UPDATED",
            {"packages": ",".join(remaining)},
        )
        return remaining

    def close_all_apps_on_display(self, serial: str, display_id: int) -> int:
        """Close every non-launcher app on ``display_id``; return distinct count."""
        d = int(display_id)
        tasks = self.list_display_tasks(serial, d)
        root_ids: list[int] = []
        packages: list[str] = []
        for task in tasks:
            pkg = str(task["package"])
            if pkg == "com.pixeldex.launcher":
                continue
            rid = int(task["root_task_id"])
            if rid not in root_ids:
                root_ids.append(rid)
            if pkg not in packages:
                packages.append(pkg)
        parts: list[str] = [
            f"am stack remove {rid} 2>/dev/null" for rid in root_ids
        ]
        parts.extend(
            f"am force-stop {shlex.quote(pkg)} 2>/dev/null" for pkg in packages
        )
        parts.append(
            f"am start --display {d} --windowingMode 1 "
            "-n com.pixeldex.launcher/.DesktopActivity 2>/dev/null"
        )
        self._run(["-s", serial, "shell", " ; ".join(parts)], timeout=15)
        self.broadcast_launcher(
            serial,
            "com.pixeldex.launcher.ACTION_TASKS_UPDATED",
            {"packages": ""},
        )
        return len(packages)

    def resize_task_on_display(
        self,
        serial: str,
        display_id: int,
        package_name: str,
        left: int,
        top: int,
        right: int,
        bottom: int,
    ) -> bool:
        """Resize a task window on ``display_id`` via ``am task resize``."""
        d = int(display_id)
        tasks = self.list_display_tasks(serial, d)
        target: dict[str, Any] | None = None
        if package_name:
            for task in tasks:
                if task["package"] == package_name:
                    target = task
                    break
        else:
            for task in tasks:
                if task["package"] != "com.pixeldex.launcher" and task["visible"]:
                    target = task
                    break
        if target is None:
            return False
        l = max(0, int(left))
        t = max(0, int(top))
        r = max(l + 200, int(right))
        b = max(t + 160, int(bottom))
        rc, _, _ = self._run(
            [
                "-s",
                serial,
                "shell",
                "am",
                "task",
                "resize",
                str(target["task_id"]),
                str(l),
                str(t),
                str(r),
                str(b),
            ],
            timeout=10,
        )
        return rc == 0

    # ------------------------------------------------------------------ #
    # Wi-Fi status / toggle & launcher broadcasts
    # ------------------------------------------------------------------ #
    @staticmethod
    def _parse_wifi_status_output(out: str) -> dict[str, Any]:
        """Parse ``cmd wifi status`` -> ``{"enabled": bool, "ssid": str}``."""
        low = out.lower()
        if "wifi is disabled" in low:
            enabled = False
        else:
            enabled = "wifi is enabled" in low
        match = _WIFI_SSID_RE.search(out)
        ssid = match.group(1) if match else ""
        return {"enabled": enabled, "ssid": ssid}

    def get_wifi_status(self, serial: str) -> dict[str, Any]:
        """Query ``cmd wifi status`` on the device."""
        _, out, _ = self._run(
            ["-s", serial, "shell", "cmd", "wifi", "status"], timeout=5
        )
        return self._parse_wifi_status_output(out)

    def set_wifi_enabled(self, serial: str, enabled: bool) -> dict[str, Any]:
        """Enable/disable Wi-Fi via ``svc wifi`` and return the fresh status."""
        self._run(
            ["-s", serial, "shell", "svc", "wifi", "enable" if enabled else "disable"],
            timeout=8,
        )
        time.sleep(0.35)
        return self.get_wifi_status(serial)

    @staticmethod
    def _parse_bluetooth_status_output(out: str) -> dict[str, Any]:
        """Parse ``dumpsys bluetooth_manager`` output into enabled/connected/device."""
        low = out.lower()
        enabled = False
        if "enabled: true" in low or "state: on" in low:
            enabled = True
        elif "enabled: false" in low or "state: off" in low:
            enabled = False
        connected = "connectionstate: state_connected" in low or "mconnectionstate: 2" in low
        device = ""
        for line in out.splitlines():
            s = line.strip()
            if s.startswith("name:") and "active" in low:
                val = s.split(":", 1)[1].strip()
                if val and val.lower() not in ("null", "none"):
                    device = val
                    break
        return {"enabled": enabled, "connected": connected, "device": device}

    def get_bluetooth_status(self, serial: str) -> dict[str, Any]:
        """Query ``dumpsys bluetooth_manager`` (with settings fallback) on the device."""
        _, out, _ = self._run(
            ["-s", serial, "shell", "dumpsys", "bluetooth_manager"], timeout=5
        )
        parsed = self._parse_bluetooth_status_output(out)
        if not out.strip():
            _, val, _ = self._run(
                ["-s", serial, "shell", "settings", "get", "global", "bluetooth_on"],
                timeout=4,
            )
            parsed["enabled"] = val.strip() == "1"
        return parsed

    def set_bluetooth_enabled(self, serial: str, enabled: bool) -> dict[str, Any]:
        """Enable/disable Bluetooth via ``cmd bluetooth_manager`` and return fresh status."""
        cmd = "enable" if enabled else "disable"
        rc, _, _ = self._run(
            ["-s", serial, "shell", "cmd", "bluetooth_manager", cmd],
            timeout=8,
        )
        if rc != 0:
            self._run(
                ["-s", serial, "shell", "svc", "bluetooth", cmd],
                timeout=8,
            )
        time.sleep(0.45)
        return self.get_bluetooth_status(serial)

    def broadcast_launcher(
        self, serial: str, action: str, extras: dict[str, str]
    ) -> None:
        """Send a package-scoped broadcast to the Pixel DeX launcher."""
        args = [
            "-s",
            serial,
            "shell",
            "am",
            "broadcast",
            "-a",
            action,
            "-p",
            "com.pixeldex.launcher",
        ]
        for key, value in extras.items():
            args.extend(["--es", str(key), shlex.quote(str(value))])
        self._run(args, timeout=5)

    DEX_IME_ID = "com.pixeldex.launcher/.DexImeService"
    GBOARD_IME_ID = (
        "com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME"
    )

    def get_default_ime(self, serial: str) -> str:
        """Return current Android default input method ID."""
        _, out, _ = self._run(
            ["-s", serial, "shell", "settings", "get", "secure", "default_input_method"],
            timeout=5,
        )
        val = out.strip()
        return "" if val in ("", "null") else val

    def activate_dex_ime(self, serial: str) -> str:
        """Enable & select Pixel DeX's internal IME; return previous IME ID."""
        prev = self.get_default_ime(serial)
        if not prev or prev == self.DEX_IME_ID:
            prev = self.GBOARD_IME_ID
        self._run(
            [
                "-s",
                serial,
                "shell",
                f"ime enable {self.DEX_IME_ID} 2>/dev/null; ime set {self.DEX_IME_ID}",
            ],
            timeout=8,
        )
        return prev

    def restore_ime(self, serial: str, ime_id: str) -> None:
        """Restore the phone's default IME after closing Pixel DeX."""
        target = ime_id.strip() if ime_id else self.GBOARD_IME_ID
        if not target or target == self.DEX_IME_ID:
            target = self.GBOARD_IME_ID
        self._run(
            ["-s", serial, "shell", "ime", "set", target],
            timeout=8,
        )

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
