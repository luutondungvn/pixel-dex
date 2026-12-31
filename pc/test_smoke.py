"""Lightweight syntax & import verification for the Pixel DeX client.

Run with::

    python pc/test_smoke.py

It never opens a GUI window.  It checks:

1. every module compiles (``py_compile``),
2. ``config`` / ``adb_helper`` / ``scrcpy_manager`` import cleanly,
3. the JSON config round-trips (load -> mutate -> save -> load),
4. the bundled ``scrcpy.exe`` and ``adb.exe`` were discovered,
5. ``adb devices`` can be listed (devices may or may not be attached).

Exit code ``0`` means everything passed.
"""

from __future__ import annotations

import py_compile
import sys
import traceback
from pathlib import Path

HERE: Path = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, fn) -> None:  # type: ignore[no-untyped-def]
    """Run ``fn`` and record a PASS/FAIL result (never raises)."""
    try:
        fn()
    except Exception:
        RESULTS.append((name, False, traceback.format_exc(limit=3)))
    else:
        RESULTS.append((name, True, ""))


# --------------------------------------------------------------------------- #
# 1. Syntax compilation (no imports executed)
# --------------------------------------------------------------------------- #
def test_syntax() -> None:
    for module in ("config.py", "adb_helper.py", "scrcpy_manager.py", "ime_guard.py", "pixel_dex.py"):
        py_compile.compile(str(HERE / module), doraise=True)


# --------------------------------------------------------------------------- #
# 2. Imports (GUI-free modules only)
# --------------------------------------------------------------------------- #
def test_imports() -> None:
    import config  # noqa: F401
    import adb_helper  # noqa: F401
    import scrcpy_manager  # noqa: F401
    import ime_guard  # noqa: F401

    assert config.PROJECT_ROOT.is_dir()


# --------------------------------------------------------------------------- #
# 3. Config round-trip
# --------------------------------------------------------------------------- #
def test_config_roundtrip() -> None:
    import config

    original_bytes: bytes | None = None
    if config.CONFIG_PATH.is_file():
        original_bytes = config.CONFIG_PATH.read_bytes()

    try:
        cfg = config.load_config()
        assert cfg["preferred_serial"] == "19011FDF600HG3"
        assert cfg["wifi_port"] == 5555

        cfg["max_fps"] = 42
        cfg["resolution"] = "1280x720"
        config.save_config(cfg)

        reloaded = config.load_config()
        assert reloaded["max_fps"] == 42, reloaded["max_fps"]
        assert reloaded["resolution"] == "1280x720", reloaded["resolution"]
        # Unknown keys are ignored on load and dropped on save.
        reloaded["bogus_key"] = "nope"
        config.save_config(reloaded)
        assert "bogus_key" not in config.load_config()
    finally:
        if original_bytes is not None:
            config.CONFIG_PATH.write_bytes(original_bytes)
        elif config.CONFIG_PATH.is_file():
            config.CONFIG_PATH.unlink()


# --------------------------------------------------------------------------- #
# 4. Bundled tool detection
# --------------------------------------------------------------------------- #
def test_bundled_tools() -> None:
    import config

    assert config.SCRCPY_EXE is not None, "scrcpy.exe not found"
    assert config.SCRCPY_EXE.is_file(), f"missing {config.SCRCPY_EXE}"
    assert config.SCRCPY_EXE.name.lower() == "scrcpy.exe"
    assert config.ADB_EXE is not None, "adb.exe not found"
    assert config.ADB_EXE.is_file(), f"missing {config.ADB_EXE}"
    assert config.ADB_EXE.name.lower() == "adb.exe"


# --------------------------------------------------------------------------- #
# 5. ADB device listing
# --------------------------------------------------------------------------- #
def test_adb_device_listing() -> None:
    import config
    from adb_helper import AdbHelper

    assert config.ADB_EXE is not None, "adb.exe not found"
    helper = AdbHelper(config.ADB_EXE)
    helper.ensure_server()
    devices = helper.list_devices()
    assert isinstance(devices, list), type(devices)
    for entry in devices:
        assert set(entry) >= {"serial", "state", "model", "product", "is_wifi"}, entry
        assert isinstance(entry["is_wifi"], bool)
    # The bundled adb must hide its console window on Windows.
    import subprocess

    assert hasattr(subprocess, "CREATE_NO_WINDOW")


# --------------------------------------------------------------------------- #
# 6. Wireless discovery parsers (Windows Hotspot, same Wi-Fi, mDNS)
# --------------------------------------------------------------------------- #
def test_wireless_helpers() -> None:
    from adb_helper import AdbHelper

    # Serial classification (including Android 11+ mDNS TLS serials).
    assert not AdbHelper.is_wifi_serial("19011FDF600HG3")
    assert AdbHelper.is_wifi_serial("192.168.137.106:5555")
    assert AdbHelper.is_wifi_serial("adb-19011FDF600HG3-abc123._adb-tls-connect._tcp")
    assert AdbHelper.is_hotspot_ip("192.168.137.106:5555")
    assert not AdbHelper.is_hotspot_ip("192.168.3.11:5555")

    # IP:Port parsing.
    assert AdbHelper.parse_host_port("192.168.137.106:39481", 5555) == ("192.168.137.106", 39481)
    assert AdbHelper.parse_host_port("192.168.137.106", 5555) == ("192.168.137.106", 5555)

    # Windows ARP parser: Hotspot static entry prioritized before LAN dynamic; broadcast/multicast skipped.
    sample_arp = """
Interface: 192.168.137.1 --- 0x10
  Internet Address      Physical Address      Type
  192.168.137.106       32-87-41-61-5f-ba     static
  192.168.137.255       ff-ff-ff-ff-ff-ff     static
  224.0.0.251           01-00-5e-00-00-fb     static

Interface: 192.168.3.79 --- 0x18
  Internet Address      Physical Address      Type
  192.168.2.1           cc-2d-e0-05-39-5e     dynamic
  192.168.3.11          b6-f5-db-a6-f6-b4     dynamic
  255.255.255.255       ff-ff-ff-ff-ff-ff     static
"""
    parsed = AdbHelper._parse_arp_output(sample_arp)
    assert parsed == [
        ("192.168.137.106", "hotspot"),
        ("192.168.2.1", "wifi"),
        ("192.168.3.11", "wifi"),
    ], parsed

    # mDNS services parser.
    sample_mdns = """List of discovered mdns services
adb-19011FDF600HG3-xy12\t_adb-tls-connect._tcp\t192.168.137.106:41203
studio-pair\t_adb-tls-pairing._tcp\t192.168.137.106:37891
"""
    svcs = AdbHelper._parse_mdns_output(sample_mdns)
    assert len(svcs) == 2 and svcs[0]["port"] == 41203 and svcs[1]["service"] == "_adb-tls-pairing._tcp", svcs


# --------------------------------------------------------------------------- #
# 7. Dual Material You / Liquid Glass WebView2 UI assets & config keys
# --------------------------------------------------------------------------- #
def test_dual_theme_ui() -> None:
    import config
    import webview  # noqa: F401

    ui_dir = HERE / "ui"
    for name in ("index.html", "styles.css", "refraction.js", "app.js"):
        f = ui_dir / name
        assert f.is_file() and f.stat().st_size > 100, f"missing UI asset: {f}"

    html = (ui_dir / "index.html").read_text(encoding="utf-8")
    css = (ui_dir / "styles.css").read_text(encoding="utf-8")
    assert 'data-set-design="material-you"' in html
    assert 'data-set-design="liquid-glass"' in html
    assert "[data-design='material-you']" in css
    assert "[data-design='liquid-glass']" in css
    assert "prefers-reduced-transparency" in css
    assert "prefers-reduced-motion" in css
    assert config.DEFAULT_CONFIG["ui_theme"] in ("material_you", "liquid_glass")
    assert config.DEFAULT_CONFIG["ui_mode"] in ("dark", "light")


# --------------------------------------------------------------------------- #
# 8. ADB control bridge parsers & SDK keyboard default
# --------------------------------------------------------------------------- #
def test_bridge_helpers() -> None:
    import config
    from adb_helper import AdbHelper

    assert config.DEFAULT_CONFIG["keyboard_mode"] == "sdk"

    sample_stack = """
RootTask id=100 bounds=[0,0][1080,2400] displayId=0 userId=0
  configuration={windowingMode=1 activityType=standard}
  taskId=101: com.facebook.orca/com.facebook.orca.auth.StartScreenActivity bounds=[0,0][1080,2400] userId=0 visible=true
  taskId=102: com.instagram.android/.MainActivity bounds=[0,0][1080,1200] userId=0 visible=false
RootTask id=3591 bounds=[0,0][1920,1080] displayId=45 userId=0
  configuration={windowingMode=5 activityType=standard}
  taskId=3591: com.pixeldex.launcher/.DesktopActivity bounds=[0,0][1920,1080] userId=0 visible=true
  taskId=3592: unknown/.Unknown bounds=[0,0][10,10] userId=0 visible=false
  taskId=3593: com.whatsapp/.HomeActivity bounds=[10,20][900,700] userId=0 visible=false
"""
    parsed = AdbHelper._parse_stack_list_output(sample_stack)
    assert len(parsed) == 4, parsed
    assert parsed[0] == {
        "root_task_id": 100,
        "task_id": 101,
        "display_id": 0,
        "package": "com.facebook.orca",
        "bounds": (0, 0, 1080, 2400),
        "visible": True,
    }, parsed[0]
    assert parsed[1]["package"] == "com.instagram.android"
    assert parsed[1]["bounds"] == (0, 0, 1080, 1200)
    assert parsed[1]["visible"] is False
    assert parsed[2] == {
        "root_task_id": 3591,
        "task_id": 3591,
        "display_id": 45,
        "package": "com.pixeldex.launcher",
        "bounds": (0, 0, 1920, 1080),
        "visible": True,
    }, parsed[2]
    assert parsed[3]["task_id"] == 3593
    assert parsed[3]["bounds"] == (10, 20, 900, 700)
    assert parsed[3]["visible"] is False

    vd_tasks = AdbHelper._parse_stack_list_output(sample_stack, 45)
    assert len(vd_tasks) == 2, vd_tasks
    assert all(t["display_id"] == 45 for t in vd_tasks)
    assert all(t["package"] != "unknown" for t in vd_tasks)

    wifi_on = AdbHelper._parse_wifi_status_output(
        'Wifi is enabled\nWifi is connected to "Home Wi-Fi 5G"\n'
    )
    assert wifi_on == {"enabled": True, "ssid": "Home Wi-Fi 5G"}, wifi_on
    wifi_off = AdbHelper._parse_wifi_status_output("Wifi is disabled\n")
    assert wifi_off == {"enabled": False, "ssid": ""}, wifi_off

    bt_on = AdbHelper._parse_bluetooth_status_output(
        "Bluetooth Status\n  enabled: true\n  state: ON\n  mConnectionState: 2\n"
    )
    assert bt_on["enabled"] is True and bt_on["connected"] is True, bt_on
    bt_off = AdbHelper._parse_bluetooth_status_output("enabled: false\nstate: OFF\n")
    assert bt_off == {"enabled": False, "connected": False, "device": ""}, bt_off
    assert hasattr(AdbHelper, "get_bluetooth_status")
    assert hasattr(AdbHelper, "set_bluetooth_enabled")

    # Internal IME & PC IME guard wiring
    from ime_guard import ScrcpyImeGuard

    assert hasattr(AdbHelper, "activate_dex_ime")
    assert hasattr(AdbHelper, "restore_ime")
    assert hasattr(AdbHelper, "get_default_ime")
    assert hasattr(ScrcpyImeGuard, "start") and hasattr(ScrcpyImeGuard, "stop")


# --------------------------------------------------------------------------- #
def main() -> int:
    check("syntax: all modules compile", test_syntax)
    check("imports: config / adb_helper / scrcpy_manager", test_imports)
    check("config: JSON round-trip", test_config_roundtrip)
    check("tools: bundled scrcpy.exe & adb.exe detected", test_bundled_tools)
    check("adb: device listing works", test_adb_device_listing)
    check("wireless: hotspot/LAN ARP, mDNS & serial helpers", test_wireless_helpers)
    check("ui: WebView2 Material You & Liquid Glass assets", test_dual_theme_ui)
    check("bridge: stack list, Wi-Fi parser & SDK keyboard default", test_bridge_helpers)

    failed = 0
    for name, ok, detail in RESULTS:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        if not ok:
            failed += 1
            print(detail)
    print(f"\n{len(RESULTS) - failed}/{len(RESULTS)} checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
