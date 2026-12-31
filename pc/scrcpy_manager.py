"""Lifecycle management for the scrcpy virtual-display session."""

from __future__ import annotations

import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from adb_helper import AdbHelper
from config import get_monitor_size, get_monitor_workarea
from ime_guard import ScrcpyImeGuard

#: Keyword used to suppress console windows on Windows.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

#: ``New display: <name> (id=123)`` emitted by scrcpy 3.x/5.x.
_VD_RE = re.compile(r"New display:.*\(id=(\d+)\)")

#: Callback type for session events: ``("log"|"vd_ready"|"exited", payload)``.
EventCallback = Callable[[tuple[str, Any]], None]


class ScrcpyManager:
    """Start/stop a single scrcpy process and stream its output as events."""

    def __init__(self, scrcpy_path: Path, adb_helper: AdbHelper) -> None:
        self.scrcpy_path = Path(scrcpy_path)
        self.adb_helper = adb_helper
        self.proc: subprocess.Popen[str] | None = None
        self.active_serial: str | None = None
        self.vd_id: int | None = None
        self.running: bool = False
        self._lock = threading.Lock()
        self._bridge_proc: subprocess.Popen[str] | None = None
        self._bridge_stop = threading.Event()
        self._sync_event = threading.Event()
        self._vd_size: tuple[int, int] = (1920, 1080)
        self._ime_guard: ScrcpyImeGuard | None = None
        self._prev_ime: str | None = None

    # ------------------------------------------------------------------ #
    def is_running(self) -> bool:
        """True while the scrcpy child process is alive."""
        proc = self.proc
        return proc is not None and proc.poll() is None

    # ------------------------------------------------------------------ #
    def start(self, serial: str, cfg: dict[str, Any], on_event: EventCallback) -> bool:
        """Launch scrcpy with a fresh virtual DeX display.

        Returns ``True`` when the process was started; details are reported
        asynchronously through ``on_event``.
        """
        with self._lock:
            self.stop_locked()
            self._bridge_stop = threading.Event()

            # Make sure the phone behaves like a desktop.
            try:
                self.adb_helper.ensure_desktop_settings(serial)
            except Exception as exc:  # pragma: no cover - defensive
                on_event(("log", f"[scrcpy] desktop settings failed: {exc}"))

            # Custom launcher availability.
            use_launcher = bool(cfg.get("start_custom_launcher", False))
            pkg = str(cfg.get("custom_launcher_pkg", ""))
            if use_launcher and pkg:
                try:
                    if not self.adb_helper.is_package_installed(serial, pkg):
                        use_launcher = False
                        on_event(
                            ("log", f"[scrcpy] launcher {pkg} not installed - skipping")
                        )
                except Exception:
                    use_launcher = False

            if AdbHelper.is_hotspot_ip(serial):
                mode_label = "Hotspot"
            elif AdbHelper.is_wifi_serial(serial):
                mode_label = "Wi-Fi"
            else:
                mode_label = "USB"
            res_setting = str(cfg.get("resolution", "Auto 1:1"))
            borderless = bool(cfg.get("window_borderless", True))
            fullscreen = bool(cfg.get("fullscreen", False))
            wx, wy, ww, wh = get_monitor_workarea()
            mw, mh = get_monitor_size()
            if res_setting == "Auto 1:1":
                vd_res = f"{mw}x{mh}" if (fullscreen or not borderless) else f"{ww}x{wh}"
            else:
                vd_res = res_setting
            m_res = re.search(r"(\d+)x(\d+)", vd_res)
            if m_res:
                self._vd_size = (int(m_res.group(1)), int(m_res.group(2)))
            else:
                self._vd_size = (1920, 1080)

            bitrate = str(cfg.get("video_bitrate", "40M"))
            if AdbHelper.is_wifi_serial(serial) and bitrate.upper().endswith("M"):
                try:
                    mbps = float(bitrate[:-1])
                except ValueError:
                    mbps = 0.0
                if mbps > 16:
                    on_event(
                        (
                            "log",
                            f"[scrcpy] wireless mode: capped bitrate {bitrate} -> 16M for low latency",
                        )
                    )
                    bitrate = "16M"

            cmd: list[str] = [
                str(self.scrcpy_path),
                "-s",
                serial,
                f"--new-display={vd_res}/{cfg.get('dpi', 200)}",
                "--no-vd-system-decorations",
                "--vd-name=PixelDeX",
                f"--window-title=Pixel DeX ({mode_label})",
                f"--video-codec={cfg.get('video_codec', 'h265')}",
                f"--video-bit-rate={bitrate}",
                f"--max-fps={cfg.get('max_fps', 60)}",
                f"--mouse={cfg.get('mouse_mode', 'sdk')}",
                "--mouse-bind=++++:bhsn",
                f"--keyboard={cfg.get('keyboard_mode', 'sdk')}",
                f"--push-target={cfg.get('remote_from_pc_dir', '/sdcard/Download/FromPC')}/",
            ]
            if cfg.get("full_range_color", True):
                cmd.append("--video-codec-options=i-frame-interval=2,color-range=1,color-standard=1")
            render_driver = str(cfg.get("render_driver", "direct3d11")).strip()
            if render_driver:
                cmd.append(f"--render-driver={render_driver}")
            if borderless and not fullscreen:
                cmd.extend([
                    "--window-borderless",
                    f"--window-x={wx}",
                    f"--window-y={wy}",
                    f"--window-width={ww}",
                    f"--window-height={wh}",
                ])
            if cfg.get("audio_to_pc", True):
                cmd.extend(["--audio-codec=opus", "--audio-buffer=30"])
            else:
                cmd.append("--no-audio")
            if cfg.get("stay_awake", True):
                cmd.append("--stay-awake")
            if cfg.get("turn_screen_off", True):
                cmd.append("--turn-screen-off")
            if fullscreen:
                cmd.append("--fullscreen")
            if use_launcher:
                cmd.append(f"--start-app={pkg}")

            on_event(("log", "[scrcpy] launching: " + " ".join(cmd)))
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    creationflags=_NO_WINDOW,
                )
            except OSError as exc:
                self._reset_locked()
                on_event(("log", f"[scrcpy] failed to start: {exc}"))
                on_event(("exited", -1))
                return False

            self.proc = proc
            self.active_serial = serial
            self.vd_id = None
            self.running = True

        threading.Thread(
            target=self._reader,
            args=(proc, serial, on_event),
            name="scrcpy-reader",
            daemon=True,
        ).start()
        return True

    # ------------------------------------------------------------------ #
    def stop(self) -> None:
        """Gracefully terminate scrcpy (terminate -> wait 2s -> kill)."""
        with self._lock:
            self.stop_locked()

    def stop_locked(self) -> None:
        """Same as :meth:`stop` but expects the lock to be held already."""
        self._stop_bridge()
        proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except Exception:
                    pass
            except Exception:
                pass
        self._reset_locked()

    def _stop_bridge(self) -> None:
        self._bridge_stop.set()
        self._sync_event.set()
        if self._ime_guard is not None:
            try:
                self._ime_guard.stop()
            except Exception:
                pass
            self._ime_guard = None
        if self.active_serial and self._prev_ime:
            try:
                self.adb_helper.restore_ime(self.active_serial, self._prev_ime)
            except Exception:
                pass
            self._prev_ime = None
        proc = self._bridge_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except Exception:
                    pass
            except Exception:
                pass
        self._bridge_proc = None

    def _reset_locked(self) -> None:
        self._stop_bridge()
        self.proc = None
        self.active_serial = None
        self.vd_id = None
        self.running = False

    # ------------------------------------------------------------------ #
    # ADB control bridge (launcher actions -> PC -> adb)
    # ------------------------------------------------------------------ #
    def _start_bridge(
        self,
        serial: str,
        display_id: int,
        on_event: EventCallback,
    ) -> None:
        stop_event = self._bridge_stop
        if stop_event.is_set():
            stop_event = threading.Event()
            self._bridge_stop = stop_event
        self._sync_event.clear()
        threading.Thread(
            target=self._bridge_loop,
            args=(serial, int(display_id), on_event, stop_event),
            name="adb-bridge",
            daemon=True,
        ).start()
        threading.Thread(
            target=self._window_sync_loop,
            args=(serial, int(display_id), on_event, stop_event),
            name="window-sync",
            daemon=True,
        ).start()

    def _window_sync_loop(
        self,
        serial: str,
        display_id: int,
        on_event: EventCallback,
        stop_event: threading.Event,
    ) -> None:
        last_spec: str | None = None
        while not stop_event.is_set():
            try:
                tasks = self.adb_helper.list_display_tasks(serial, display_id)
                visible_above: list[tuple[str, tuple[int, int, int, int]]] = []
                seen: set[str] = set()
                for task in tasks:
                    pkg = str(task.get("package", ""))
                    if pkg == "com.pixeldex.launcher":
                        if task.get("visible"):
                            break
                        continue
                    if not task.get("visible") or pkg in seen:
                        continue
                    b = task.get("bounds")
                    if not b or len(b) != 4:
                        continue
                    if (b[2] - b[0]) < 260 or (b[3] - b[1]) < 180:
                        continue
                    seen.add(pkg)
                    visible_above.append((pkg, (int(b[0]), int(b[1]), int(b[2]), int(b[3]))))
                spec = ";".join(
                    f"{pkg}:{b[0]},{b[1]},{b[2]},{b[3]}" for pkg, b in visible_above
                )
                if spec != last_spec:
                    last_spec = spec
                    self.adb_helper.broadcast_launcher(
                        serial,
                        "com.pixeldex.launcher.ACTION_WINDOWS_SYNC",
                        {"windows": spec},
                    )
            except Exception:
                pass
            self._sync_event.wait(0.35)
            self._sync_event.clear()

    def _bridge_loop(
        self,
        serial: str,
        display_id: int,
        on_event: EventCallback,
        stop_event: threading.Event,
    ) -> None:
        # Push the current Wi-Fi state to the launcher on every launch.
        try:
            st = self.adb_helper.get_wifi_status(serial)
            self.adb_helper.broadcast_launcher(
                serial,
                "com.pixeldex.launcher.ACTION_WIFI_STATE",
                {
                    "enabled": "true" if st["enabled"] else "false",
                    "ssid": st["ssid"],
                    "warn": "",
                },
            )
        except Exception:
            pass
        if stop_event.is_set():
            return

        seen_keys: set[tuple[str, str]] = set()
        cmd = [
            str(self.adb_helper.adb_path),
            "-s",
            serial,
            "shell",
            "logcat -v raw -T $(date +%s).000 -s PixelDeXCmd:I",
        ]
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                creationflags=_NO_WINDOW,
            )
        except OSError as exc:
            on_event(("log", f"[bridge] failed to launch logcat: {exc}"))
            return
        self._bridge_proc = proc
        if stop_event.is_set():
            try:
                proc.terminate()
            except Exception:
                pass
        try:
            if proc.stdout is not None:
                for raw in proc.stdout:
                    if stop_event.is_set():
                        break
                    line = raw.strip()
                    if not line.startswith("CMD|"):
                        continue
                    parts = line.split("|", 5)
                    if len(parts) < 6:
                        continue
                    _tag, boot_ms, seq, action, arg1, arg2 = parts
                    if seq == "0":
                        continue
                    key = (boot_ms, seq)
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    self._dispatch_bridge_cmd(
                        serial,
                        display_id,
                        action.strip().upper(),
                        arg1.strip(),
                        arg2.strip(),
                        on_event,
                    )
        except Exception as exc:
            if not stop_event.is_set():
                on_event(("log", f"[bridge] reader error: {exc}"))
        finally:
            if self._bridge_proc is proc:
                self._bridge_proc = None

    def _dispatch_bridge_cmd(
        self,
        serial: str,
        vd_id: int,
        action: str,
        arg1: str,
        arg2: str,
        on_event: EventCallback,
    ) -> None:
        display = int(arg1) if arg1.lstrip("-").isdigit() else int(vd_id)

        def spawn(fn: Callable[..., Any], *args: Any) -> None:
            def runner() -> None:
                try:
                    fn(*args)
                except Exception as exc:
                    on_event(("log", f"[bridge] {action} failed: {exc}"))

            threading.Thread(target=runner, daemon=True).start()

        if action == "CLOSE_APP":
            pkg = arg2

            def close_app() -> None:
                self.adb_helper.close_app_on_display(serial, display, pkg)
                self._sync_event.set()
                on_event(("log", f"[bridge] closed {pkg}"))

            spawn(close_app)
        elif action == "CLOSE_ALL":

            def close_all() -> None:
                count = self.adb_helper.close_all_apps_on_display(serial, display)
                self._sync_event.set()
                on_event(("log", f"[bridge] closed all apps ({count})"))

            spawn(close_all)
        elif action == "RESIZE_TASK":
            pkg, sep, coords = arg2.partition(":")
            if not sep:
                pkg, coords = "", arg2
            nums = coords.split(",")
            if len(nums) != 4:
                return
            try:
                left, top, right, bottom = (int(v) for v in nums)
            except ValueError:
                return

            def resize_task() -> None:
                self.adb_helper.resize_task_on_display(
                    serial,
                    display,
                    pkg,
                    left,
                    top,
                    right,
                    bottom,
                )
                self._sync_event.set()

            spawn(resize_task)
        elif action == "MAXIMIZE_DESKTOP":

            def maximize_desktop() -> None:
                self.adb_helper.maximize_launcher_on_display(
                    serial,
                    display,
                    self._vd_size[0],
                    self._vd_size[1],
                )
                self._sync_event.set()

            spawn(maximize_desktop)
        elif action == "SYNC_WINDOWS":
            self._sync_event.set()
        elif action == "WIFI_TOGGLE":
            mode = arg1.lower()
            force = arg2

            def wifi_toggle() -> None:
                if (
                    mode == "disable"
                    and AdbHelper.is_wifi_serial(serial)
                    and force != "1"
                ):
                    st = self.adb_helper.get_wifi_status(serial)
                    self.adb_helper.broadcast_launcher(
                        serial,
                        "com.pixeldex.launcher.ACTION_WIFI_STATE",
                        {
                            "enabled": "true",
                            "ssid": st["ssid"],
                            "warn": "wireless_active",
                        },
                    )
                else:
                    st = self.adb_helper.set_wifi_enabled(serial, mode == "enable")
                    self.adb_helper.broadcast_launcher(
                        serial,
                        "com.pixeldex.launcher.ACTION_WIFI_STATE",
                        {
                            "enabled": "true" if st["enabled"] else "false",
                            "ssid": st["ssid"],
                            "warn": "",
                        },
                    )

            spawn(wifi_toggle)
        elif action == "WIFI_STATUS":

            def wifi_status() -> None:
                st = self.adb_helper.get_wifi_status(serial)
                self.adb_helper.broadcast_launcher(
                    serial,
                    "com.pixeldex.launcher.ACTION_WIFI_STATE",
                    {
                        "enabled": "true" if st["enabled"] else "false",
                        "ssid": st["ssid"],
                        "warn": "",
                    },
                )

            spawn(wifi_status)
        elif action == "BLUETOOTH_TOGGLE":
            mode = arg1.lower()

            def bluetooth_toggle() -> None:
                st = self.adb_helper.set_bluetooth_enabled(serial, mode == "enable")
                self.adb_helper.broadcast_launcher(
                    serial,
                    "com.pixeldex.launcher.ACTION_BLUETOOTH_STATE",
                    {
                        "enabled": "true" if st["enabled"] else "false",
                        "connected": "true" if st["connected"] else "false",
                        "device": st["device"],
                    },
                )

            spawn(bluetooth_toggle)
        elif action == "BLUETOOTH_STATUS":

            def bluetooth_status() -> None:
                st = self.adb_helper.get_bluetooth_status(serial)
                self.adb_helper.broadcast_launcher(
                    serial,
                    "com.pixeldex.launcher.ACTION_BLUETOOTH_STATE",
                    {
                        "enabled": "true" if st["enabled"] else "false",
                        "connected": "true" if st["connected"] else "false",
                        "device": st["device"],
                    },
                )

            spawn(bluetooth_status)

    # ------------------------------------------------------------------ #
    def _reader(
        self,
        proc: subprocess.Popen[str],
        serial: str,
        on_event: EventCallback,
    ) -> None:
        """Daemon thread: parse scrcpy stdout until the process exits."""
        try:
            if proc.stdout is not None:
                for raw in proc.stdout:
                    line = raw.rstrip("\r\n")
                    if not line:
                        continue
                    match = _VD_RE.search(line)
                    if match:
                        self.vd_id = int(match.group(1))
                        try:
                            self.adb_helper.configure_virtual_display(
                                serial,
                                self.vd_id,
                                self._vd_size[0],
                                self._vd_size[1],
                            )
                        except Exception:
                            try:
                                self.adb_helper.wake_device(serial)
                            except Exception:
                                pass
                        try:
                            self._start_bridge(serial, self.vd_id, on_event)
                        except Exception as exc:
                            on_event(("log", f"[bridge] failed to start: {exc}"))
                        try:
                            self._prev_ime = self.adb_helper.activate_dex_ime(serial)
                            on_event(("log", "[ime] activated Pixel DeX keyboard (EN/VI Telex)"))
                        except Exception as exc:
                            on_event(("log", f"[ime] failed to activate DexImeService: {exc}"))
                        try:
                            self._ime_guard = ScrcpyImeGuard(
                                proc.pid, on_log=lambda m: on_event(("log", m))
                            )
                            self._ime_guard.start()
                        except Exception as exc:
                            on_event(("log", f"[ime-guard] failed to start: {exc}"))
                        on_event(("vd_ready", self.vd_id))
                    on_event(("log", f"[scrcpy] {line}"))
        except Exception as exc:  # pragma: no cover - defensive
            on_event(("log", f"[scrcpy] reader error: {exc}"))
        finally:
            try:
                returncode = proc.poll()
                if returncode is None:
                    returncode = proc.wait(timeout=5)
            except Exception:
                returncode = -1
            if self.proc is proc:
                with self._lock:
                    if self.proc is proc:
                        self._reset_locked()
            on_event(("exited", returncode))


__all__ = ["ScrcpyManager"]
