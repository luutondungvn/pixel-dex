"""Lifecycle management for the scrcpy virtual-display session."""

from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable

from adb_helper import AdbHelper
from config import get_monitor_size, get_monitor_workarea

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

            mode_label = "Wi-Fi" if ":" in serial else "USB"
            res_setting = str(cfg.get("resolution", "Auto 1:1"))
            borderless = bool(cfg.get("window_borderless", True))
            fullscreen = bool(cfg.get("fullscreen", False))
            wx, wy, ww, wh = get_monitor_workarea()
            mw, mh = get_monitor_size()
            if res_setting == "Auto 1:1":
                vd_res = f"{mw}x{mh}" if (fullscreen or not borderless) else f"{ww}x{wh}"
            else:
                vd_res = res_setting

            cmd: list[str] = [
                str(self.scrcpy_path),
                "-s",
                serial,
                f"--new-display={vd_res}/{cfg.get('dpi', 200)}",
                "--vd-name=PixelDeX",
                f"--window-title=Pixel DeX ({mode_label})",
                f"--video-codec={cfg.get('video_codec', 'h265')}",
                f"--video-bit-rate={cfg.get('video_bitrate', '40M')}",
                f"--max-fps={cfg.get('max_fps', 60)}",
                f"--mouse={cfg.get('mouse_mode', 'sdk')}",
                f"--keyboard={cfg.get('keyboard_mode', 'uhid')}",
                f"--push-target={cfg.get('remote_from_pc_dir', '/sdcard/Download/FromPC')}/",
            ]
            if cfg.get("full_range_color", True):
                cmd.append("--video-codec-options=i-frame-interval=1,color-range=1,color-standard=1")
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
                cmd.append("--audio-codec=opus")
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

    def _reset_locked(self) -> None:
        self.proc = None
        self.active_serial = None
        self.vd_id = None
        self.running = False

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
                            self.adb_helper.wake_device(serial)
                        except Exception:
                            pass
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
