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
    for module in ("config.py", "adb_helper.py", "scrcpy_manager.py", "pixel_dex.py"):
        py_compile.compile(str(HERE / module), doraise=True)


# --------------------------------------------------------------------------- #
# 2. Imports (GUI-free modules only)
# --------------------------------------------------------------------------- #
def test_imports() -> None:
    import config  # noqa: F401
    import adb_helper  # noqa: F401
    import scrcpy_manager  # noqa: F401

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
def main() -> int:
    check("syntax: all modules compile", test_syntax)
    check("imports: config / adb_helper / scrcpy_manager", test_imports)
    check("config: JSON round-trip", test_config_roundtrip)
    check("tools: bundled scrcpy.exe & adb.exe detected", test_bundled_tools)
    check("adb: device listing works", test_adb_device_listing)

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
