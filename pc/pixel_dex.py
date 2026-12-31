"""Pixel DeX — Windows desktop client & bidirectional file bridge.

Main GUI + system tray application for driving a Google Pixel 6 as a DeX
style desktop through the bundled scrcpy build, plus a two-way file bridge
between the PC and the phone.

Design rules followed throughout this file:

* every ``subprocess`` call is hidden (``CREATE_NO_WINDOW``) via
  :class:`adb_helper.AdbHelper` / :class:`scrcpy_manager.ScrcpyManager`;
* worker threads never touch Tk widgets directly — they push closures into
  a queue which the Tk main loop drains with ``root.after(...)``;
* the UI never blocks: all ADB / scrcpy work happens on daemon threads.
"""

from __future__ import annotations

import argparse
import ctypes
import io
import os
import queue
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import tkinter as tk
from tkinter import filedialog, ttk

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

try:  # pragma: no cover - optional dependency
    import windnd

    HAS_WINDND = True
except Exception:  # pragma: no cover
    windnd = None
    HAS_WINDND = False


# --------------------------------------------------------------------------- #
# Theme
# --------------------------------------------------------------------------- #
BG = "#0F111A"
SURFACE = "#181C2B"
CARD = "#232940"
PRIMARY = "#3B82F6"
GREEN = "#10B981"
RED = "#EF4444"
TEXT = "#E5E7EB"
MUTED = "#9CA3AF"
ACCENT = "#8B5CF6"  # "DeX Running" pill
BORDER = "#2E3650"
LOG_BG = "#0B0D14"

UI_FONT = "Segoe UI"
MONO_FONT = "Consolas"

STATUS_COLORS: dict[str, str] = {
    "usb": GREEN,
    "wifi": PRIMARY,
    "running": ACCENT,
    "waiting": "#374151",
}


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
    """Draw the Pixel DeX app icon: blue rounded square, monitor, "DeX"."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    margin = max(4, size // 14)
    radius = max(8, size // 5)
    # Blue rounded square plate.
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=radius,
        fill=(59, 130, 246, 255),
    )
    # Dark monitor screen.
    screen = [
        size * 0.13,
        size * 0.17,
        size * 0.87,
        size * 0.71,
    ]
    draw.rounded_rectangle(screen, radius=size // 16, fill=(15, 17, 26, 255))

    # "DeX" word mark centred in the screen.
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

    # Monitor stand + base.
    draw.rectangle(
        [size * 0.44, size * 0.71, size * 0.56, size * 0.80], fill=(37, 99, 235, 255)
    )
    draw.rounded_rectangle(
        [size * 0.32, size * 0.81, size * 0.68, size * 0.86],
        radius=max(2, size // 48),
        fill=(30, 64, 175, 255),
    )

    # Green "online" dot.
    r = size * 0.055
    dx, dy = size * 0.775, size * 0.255
    draw.ellipse([dx - r, dy - r, dx + r, dy + r], fill=(16, 185, 129, 255))
    return img


# --------------------------------------------------------------------------- #
# Clipboard (image -> Windows clipboard without pywin32)
# --------------------------------------------------------------------------- #
def copy_image_to_clipboard(path: Path) -> bool:
    """Put the PNG at ``path`` on the Windows clipboard as a CF_DIB image.

    Returns ``True`` on success; the caller falls back to copying the file
    path as text when this fails.
    """
    try:
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="BMP")
        data = buf.getvalue()[14:]  # strip BITMAPFILEHEADER -> CF_DIB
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


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
class ScrollFrame(tk.Frame):
    """A vertically scrollable frame (canvas + scrollbar + inner frame)."""

    def __init__(self, master: tk.Misc, bg: str = BG) -> None:
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.inner.bind(
            "<Configure>",
            lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfigure(self._window, width=e.width),
        )
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    @staticmethod
    def _on_wheel(event: tk.Event) -> None:  # type: ignore[type-arg]
        event.widget.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _bind_wheel(self, _event: tk.Event) -> None:  # type: ignore[type-arg]
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _event: tk.Event) -> None:  # type: ignore[type-arg]
        self.canvas.unbind_all("<MouseWheel>")


# --------------------------------------------------------------------------- #
# Application
# --------------------------------------------------------------------------- #
class PixelDeXApp:
    """Main application: GUI, tray, watchers and the scrcpy session."""

    QUEUE_POLL_MS = 80

    def __init__(self, start_minimized: bool = False, auto_start: bool = False) -> None:
        self.cfg: dict[str, Any] = appconfig.load_config()
        self.helper = AdbHelper(appconfig.ADB_EXE or Path("adb"))
        self.scr = ScrcpyManager(appconfig.SCRCPY_EXE or Path("scrcpy"), self.helper)

        # --- threading plumbing ------------------------------------------ #
        self._ui_q: queue.Queue[Callable[[], None]] = queue.Queue()
        self._stop = threading.Event()
        self._dev_lock = threading.Lock()
        self._exiting = False
        self._launching = False

        # --- state (main thread only) ------------------------------------ #
        self.device: dict[str, Any] | None = None
        self.connection: str = "none"  # none | usb | wifi
        self.battery: dict[str, Any] | None = None
        self.session_running = False
        self.vd_id: int | None = None
        self.browser_dir: str = str(
            self.cfg.get("remote_to_pc_dir", "/sdcard/Download/ToPC")
        )
        self.browser_entries: list[dict[str, Any]] = []
        self.tray_icon: Any = None
        self._start_minimized = start_minimized
        self._auto_start = auto_start

        # --- icon --------------------------------------------------------- #
        self.icon_img: Image.Image = build_icon(256)
        self._icon_file: Path = Path(tempfile.gettempdir()) / "pixeldex_icon.png"
        try:
            self.icon_img.save(self._icon_file)
        except OSError:
            self._icon_file = Path()

        # --- window ------------------------------------------------------- #
        self.root = tk.Tk()
        self.root.title("Pixel DeX — Android 16 Desktop")
        self.root.geometry("760x640")
        self.root.minsize(700, 560)
        self.root.resizable(True, True)
        self.root.configure(bg=BG)
        try:
            self._tk_icon = tk.PhotoImage(file=str(self._icon_file))
            self.root.iconphoto(True, self._tk_icon)
        except Exception:
            self._tk_icon = None

        self._setup_styles()
        self._build_ui()
        self._setup_drop_target()
        self._setup_tray()

        # --- background watchers ------------------------------------------ #
        threading.Thread(
            target=self._device_watch_loop, name="device-watcher", daemon=True
        ).start()
        threading.Thread(
            target=self._topc_watch_loop, name="topc-watcher", daemon=True
        ).start()

        if self._start_minimized:
            self.root.withdraw()
        if self._auto_start:
            self.root.after(1500, self._auto_start_once)

    # ------------------------------------------------------------------ #
    # Queue plumbing (worker threads -> Tk main loop via root.after)
    # ------------------------------------------------------------------ #
    def _post(self, fn: Callable[[], None]) -> None:
        """Schedule ``fn`` to run on the Tk main thread."""
        self._ui_q.put(fn)

    def _post_log(self, msg: str) -> None:
        self._post(lambda m=msg: self._append_log(m))

    def _drain_queue(self) -> None:
        try:
            while True:
                fn = self._ui_q.get_nowait()
                try:
                    fn()
                except Exception as exc:  # pragma: no cover - defensive
                    print(f"[ui] callback error: {exc}")
        except queue.Empty:
            pass
        try:
            self.root.after(self.QUEUE_POLL_MS, self._drain_queue)
        except tk.TclError:
            pass  # window destroyed

    # ------------------------------------------------------------------ #
    # Styling
    # ------------------------------------------------------------------ #
    def _setup_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=0)
        style.configure(
            "TNotebook.Tab",
            background=CARD,
            foreground=MUTED,
            padding=(16, 9),
            font=(UI_FONT, 10),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", SURFACE)],
            foreground=[("selected", TEXT)],
        )
        style.configure(
            "TCombobox",
            fieldbackground=CARD,
            background=CARD,
            foreground=TEXT,
            bordercolor=BORDER,
            arrowcolor=TEXT,
            padding=5,
            font=(UI_FONT, 10),
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", CARD)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", CARD)],
            selectforeground=[("readonly", TEXT)],
        )
        style.configure(
            "Vertical.TScrollbar",
            background=CARD,
            troughcolor=SURFACE,
            bordercolor=SURFACE,
            arrowcolor=TEXT,
        )
        style.configure(
            "TButton",
            background=CARD,
            foreground=TEXT,
            padding=(12, 6),
            font=(UI_FONT, 9),
            bordercolor=BORDER,
        )
        style.map(
            "TButton",
            background=[("active", PRIMARY)],
            foreground=[("active", "#FFFFFF")],
        )
        # Dark dropdown popups.
        self.root.option_add("*TCombobox*Listbox.background", CARD)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", PRIMARY)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")
        self.root.option_add("*TCombobox*Listbox.font", (UI_FONT, 10))

    # ------------------------------------------------------------------ #
    # UI construction
    # ------------------------------------------------------------------ #
    @staticmethod
    def _button(
        parent: tk.Misc,
        text: str,
        command: Callable[[], None] | None = None,
        *,
        bg: str = CARD,
        fg: str = TEXT,
        hover: str = PRIMARY,
        bold: bool = False,
        size: int = 10,
        width: int = 0,
    ) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover,
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            font=(UI_FONT, size, "bold" if bold else "normal"),
            padx=14,
            pady=7,
            width=width,
        )

    def _label(
        self,
        parent: tk.Misc,
        text: str,
        *,
        size: int = 10,
        bold: bool = False,
        color: str = TEXT,
        bg: str | None = None,
        mono: bool = False,
        **kw: Any,
    ) -> tk.Label:
        return tk.Label(
            parent,
            text=text,
            font=(MONO_FONT if mono else UI_FONT, size, "bold" if bold else "normal"),
            fg=color,
            bg=bg or str(parent.cget("bg")),  # type: ignore[arg-type]
            anchor="w",
            **kw,
        )

    def _build_ui(self) -> None:
        self._build_header()
        self._build_action_row()
        self._build_notebook()

    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=SURFACE)
        header.pack(fill="x")
        inner = tk.Frame(header, bg=SURFACE)
        inner.pack(fill="x", padx=18, pady=12)

        left = tk.Frame(inner, bg=SURFACE)
        left.pack(side="left")
        self._label(left, "Pixel DeX", size=18, bold=True, bg=SURFACE).pack(anchor="w")
        self._label(
            left, "Pixel 6 • Android 16 Desktop", size=9, color=MUTED, bg=SURFACE
        ).pack(anchor="w")

        right = tk.Frame(inner, bg=SURFACE)
        right.pack(side="right", pady=4)
        self.battery_badge = tk.Label(
            right,
            text="--",
            font=(UI_FONT, 10, "bold"),
            fg=MUTED,
            bg=CARD,
            padx=10,
            pady=4,
            relief="flat",
        )
        self.battery_badge.pack(side="right", padx=(10, 0))
        self.status_pill = tk.Label(
            right,
            text="Waiting for Pixel 6...",
            font=(UI_FONT, 10, "bold"),
            fg="#FFFFFF",
            bg=STATUS_COLORS["waiting"],
            padx=12,
            pady=4,
            relief="flat",
        )
        self.status_pill.pack(side="right")

    def _build_action_row(self) -> None:
        row = tk.Frame(self.root, bg=BG)
        row.pack(fill="x", padx=18, pady=(12, 4))

        self.launch_btn = self._button(
            row,
            "Launch Pixel DeX",
            self._on_launch_click,
            bg=PRIMARY,
            fg="#FFFFFF",
            hover="#2563EB",
            bold=True,
            size=12,
        )
        self.launch_btn.pack(side="left", padx=(0, 8), ipady=4)

        self.wifi_btn = self._button(
            row, "Enable & Switch to Wi-Fi", self._on_enable_wifi
        )
        self.wifi_btn.pack(side="left", padx=4)

        self.connect_btn = self._button(row, "Connect Wi-Fi", self._on_connect_wifi)
        self.connect_btn.pack(side="left", padx=4)

        self.shot_btn = self._button(row, "Screenshot", self._on_screenshot)
        self.shot_btn.pack(side="left", padx=4)

    def _build_notebook(self) -> None:
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=18, pady=(8, 16))

        tab_desktop = tk.Frame(self.notebook, bg=SURFACE)
        tab_transfer = tk.Frame(self.notebook, bg=SURFACE)
        tab_log = tk.Frame(self.notebook, bg=SURFACE)
        self.notebook.add(tab_desktop, text="  Desktop & Controls  ")
        self.notebook.add(tab_transfer, text="  File Transfer  ")
        self.notebook.add(tab_log, text="  Activity Log  ")

        self._build_tab_desktop(tab_desktop)
        self._build_tab_transfer(tab_transfer)
        self._build_tab_log(tab_log)

    # ---------------------------- Tab 1 -------------------------------- #
    def _build_tab_desktop(self, parent: tk.Frame) -> None:
        scroll = ScrollFrame(parent, bg=SURFACE)
        scroll.pack(fill="both", expand=True)
        body = scroll.inner
        body.pack(fill="both", expand=True, padx=16, pady=14)

        # --- display row ---------------------------------------------- #
        self._label(body, "DISPLAY", size=9, bold=True, color=MUTED, bg=SURFACE).grid(
            row=0, column=0, columnspan=5, sticky="w", pady=(0, 6)
        )

        self.var_res = tk.StringVar(value=str(self.cfg.get("resolution", "Auto 1:1")))
        self.var_dpi = tk.StringVar(value=str(self.cfg.get("dpi", 200)))

        self._label(body, "Resolution", color=MUTED, bg=SURFACE).grid(
            row=1, column=0, sticky="w", padx=(0, 8)
        )
        res_box = ttk.Combobox(
            body,
            textvariable=self.var_res,
            values=("Auto 1:1", "1920x1080", "1860x1080", "2560x1440", "1600x900", "1280x720"),
            state="readonly",
            width=12,
        )
        res_box.grid(row=1, column=1, sticky="w", padx=(0, 18))
        res_box.bind("<<ComboboxSelected>>", lambda _e: self._save_cfg())

        self._label(body, "DPI", color=MUTED, bg=SURFACE).grid(
            row=1, column=2, sticky="w", padx=(0, 8)
        )
        dpi_box = ttk.Combobox(
            body,
            textvariable=self.var_dpi,
            values=("160", "180", "200", "220", "240", "280"),
            state="readonly",
            width=6,
        )
        dpi_box.grid(row=1, column=3, sticky="w", padx=(0, 18))
        dpi_box.bind("<<ComboboxSelected>>", lambda _e: self._save_cfg())

        self.apply_btn = self._button(
            body, "Apply & Restart Stream", self._on_apply_restart, bg=CARD
        )
        self.apply_btn.grid(row=1, column=4, sticky="e")
        self.apply_btn.configure(state="disabled")
        body.columnconfigure(4, weight=1)

        # --- session toggles ------------------------------------------ #
        self._label(
            body, "SESSION OPTIONS", size=9, bold=True, color=MUTED, bg=SURFACE
        ).grid(row=2, column=0, columnspan=5, sticky="w", pady=(16, 6))

        toggles: list[tuple[str, str]] = [
            ("audio_to_pc", "Audio on PC (Opus)"),
            ("window_borderless", "Borderless 1:1 Window (Zero Scaling Blur)"),
            ("full_range_color", "Full-Range Vivid Color (BT.709 / HEVC)"),
            ("turn_screen_off", "Keep Phone Screen Off (-S)"),
            ("stay_awake", "Keep Awake While Plugged (-w)"),
            ("fullscreen", "Start Fullscreen (1920x1080 1:1)"),
            ("auto_launch_usb", "Auto-Launch When Pixel 6 Plugged In (USB)"),
            ("auto_pull_topc", "Auto-Pull Phone /Download/ToPC -> PC"),
            ("start_custom_launcher", "Use Custom PixelDeX Launcher"),
        ]
        self.vars: dict[str, tk.BooleanVar] = {}
        for index, (key, text) in enumerate(toggles):
            var = tk.BooleanVar(value=bool(self.cfg.get(key, False)))
            self.vars[key] = var
            cb = tk.Checkbutton(
                body,
                text=text,
                variable=var,
                command=lambda k=key: self._on_toggle(k),
                bg=SURFACE,
                fg=TEXT,
                activebackground=SURFACE,
                activeforeground=TEXT,
                selectcolor=CARD,
                highlightthickness=0,
                bd=0,
                font=(UI_FONT, 10),
                cursor="hand2",
                anchor="w",
            )
            cb.grid(
                row=3 + index // 2,
                column=(index % 2) * 2,
                columnspan=2,
                sticky="w",
                pady=3,
                padx=(0, 12),
            )

        # --- input / quality row -------------------------------------- #
        row_base = 3 + (len(toggles) + 1) // 2
        self._label(
            body, "INPUT & QUALITY", size=9, bold=True, color=MUTED, bg=SURFACE
        ).grid(row=row_base, column=0, columnspan=5, sticky="w", pady=(16, 6))

        self.var_mouse = tk.StringVar(value=str(self.cfg.get("mouse_mode", "sdk")))
        self.var_kb = tk.StringVar(value=str(self.cfg.get("keyboard_mode", "uhid")))
        self.var_codec = tk.StringVar(value=str(self.cfg.get("video_codec", "h265")))
        self.var_bitrate = tk.StringVar(value=str(self.cfg.get("video_bitrate", "40M")))
        self.var_fps = tk.StringVar(value=str(self.cfg.get("max_fps", 60)))

        fields: list[tuple[str, tk.StringVar, tuple[str, ...], int]] = [
            ("Mouse", self.var_mouse, ("sdk", "uhid"), 6),
            ("Keyboard", self.var_kb, ("uhid", "sdk"), 6),
            ("Codec", self.var_codec, ("h265", "h264", "vp9"), 6),
            ("Bitrate", self.var_bitrate, ("16M", "24M", "40M", "60M", "80M"), 6),
            ("FPS", self.var_fps, ("30", "60", "90", "100"), 5),
        ]
        for i, (label, var, values, width) in enumerate(fields):
            cell = tk.Frame(body, bg=SURFACE)
            cell.grid(row=row_base + 1, column=i, sticky="w", padx=(0, 16), pady=2)
            self._label(cell, label, size=9, color=MUTED, bg=SURFACE).pack(anchor="w")
            box = ttk.Combobox(
                cell, textvariable=var, values=values, state="readonly", width=width
            )
            box.pack(anchor="w", pady=(2, 0))
            box.bind("<<ComboboxSelected>>", lambda _e: self._save_cfg())

        # --- Wi-Fi target --------------------------------------------- #
        row_wifi = row_base + 2
        self._label(
            body, "WI-FI TARGET", size=9, bold=True, color=MUTED, bg=SURFACE
        ).grid(row=row_wifi, column=0, columnspan=5, sticky="w", pady=(16, 6))

        wifi_row = tk.Frame(body, bg=SURFACE)
        wifi_row.grid(row=row_wifi + 1, column=0, columnspan=5, sticky="w")

        self._label(wifi_row, "IP", color=MUTED, bg=SURFACE).pack(side="left")
        self.var_wifi_ip = tk.StringVar(value=str(self.cfg.get("wifi_ip", "")))
        ip_entry = tk.Entry(
            wifi_row,
            textvariable=self.var_wifi_ip,
            width=16,
            bg=CARD,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            font=(UI_FONT, 10),
        )
        ip_entry.pack(side="left", padx=(6, 14), ipady=4)
        ip_entry.bind("<FocusOut>", lambda _e: self._save_cfg())
        ip_entry.bind("<Return>", lambda _e: self._save_cfg())

        self._label(wifi_row, "Port", color=MUTED, bg=SURFACE).pack(side="left")
        self.var_wifi_port = tk.StringVar(value=str(self.cfg.get("wifi_port", 5555)))
        port_entry = tk.Entry(
            wifi_row,
            textvariable=self.var_wifi_port,
            width=7,
            bg=CARD,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            font=(UI_FONT, 10),
        )
        port_entry.pack(side="left", padx=(6, 14), ipady=4)
        port_entry.bind("<FocusOut>", lambda _e: self._save_cfg())
        port_entry.bind("<Return>", lambda _e: self._save_cfg())

        self._button(wifi_row, "Save", self._save_cfg).pack(side="left")

        # --- cheat sheet ---------------------------------------------- #
        sheet = tk.Frame(body, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        sheet.grid(row=row_wifi + 2, column=0, columnspan=5, sticky="ew", pady=(18, 6))
        self._label(
            sheet, "Quick DeX Shortcut Cheat Sheet", size=10, bold=True, bg=CARD
        ).pack(anchor="w", padx=12, pady=(10, 4))
        for shortcut in (
            "Alt+F           Fullscreen toggle",
            "Alt+O           Turn display off",
            "Alt+Shift+O     Turn display on",
            "Ctrl+C / Ctrl+V Synced clipboard (PC <-> Phone)",
            "Drag file onto the DeX window   Push file to phone",
        ):
            self._label(sheet, shortcut, size=9, color=MUTED, bg=CARD, mono=True).pack(
                anchor="w", padx=12, pady=1
            )
        tk.Frame(sheet, bg=CARD).pack(pady=6)

    # ---------------------------- Tab 2 -------------------------------- #
    def _build_tab_transfer(self, parent: tk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        # --- PC -> Phone ------------------------------------------------ #
        top = tk.Frame(
            parent, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER
        )
        top.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 8))
        top.columnconfigure(0, weight=1)

        head = tk.Frame(top, bg=SURFACE)
        head.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        self._label(
            head,
            "Send to Phone  →  /sdcard/Download/FromPC",
            size=11,
            bold=True,
            bg=SURFACE,
        ).pack(side="left")
        btns = tk.Frame(head, bg=SURFACE)
        btns.pack(side="right")
        self._button(btns, "Send Files...", self._on_send_files).pack(
            side="left", padx=(0, 6)
        )
        self._button(btns, "Send Folder...", self._on_send_folder).pack(
            side="left", padx=(0, 6)
        )
        self._button(btns, "Open PC Transfers Folder", self._open_transfers).pack(
            side="left"
        )

        self.drop_zone = tk.Label(
            top,
            text="Drop files or folders here to push them to the phone",
            bg=LOG_BG,
            fg=MUTED,
            font=(UI_FONT, 11),
            relief="flat",
            highlightthickness=2,
            highlightbackground=PRIMARY,
            pady=26,
        )
        self.drop_zone.grid(row=1, column=0, sticky="ew", padx=12, pady=(4, 6))

        self.transfer_status = self._label(
            top, "Ready.", size=9, color=GREEN, bg=SURFACE
        )
        self.transfer_status.grid(row=2, column=0, sticky="w", padx=12, pady=(0, 10))

        # --- Phone -> PC ------------------------------------------------ #
        bottom = tk.Frame(
            parent, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER
        )
        bottom.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        bottom.columnconfigure(0, weight=1)
        bottom.rowconfigure(2, weight=1)

        head2 = tk.Frame(bottom, bg=SURFACE)
        head2.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        self._label(
            head2, "Pull from Phone  →  PC", size=11, bold=True, bg=SURFACE
        ).pack(side="left")
        self.browser_path_label = self._label(
            head2, self.browser_dir, size=9, color=MUTED, bg=SURFACE
        )
        self.browser_path_label.pack(side="right")

        quick = tk.Frame(bottom, bg=SURFACE)
        quick.grid(row=1, column=0, sticky="ew", padx=12, pady=(2, 6))
        quick_paths: list[tuple[str, str]] = [
            ("ToPC", str(self.cfg.get("remote_to_pc_dir", "/sdcard/Download/ToPC"))),
            ("Download", "/sdcard/Download"),
            (
                "FromPC",
                str(self.cfg.get("remote_from_pc_dir", "/sdcard/Download/FromPC")),
            ),
            ("DCIM/Camera", "/sdcard/DCIM/Camera"),
            ("Documents", "/sdcard/Documents"),
            (".. Up", "__UP__"),
        ]
        for text, path in quick_paths:
            self._button(quick, text, lambda p=path: self._goto_dir(p), size=9).pack(
                side="left", padx=(0, 6)
            )

        list_frame = tk.Frame(bottom, bg=SURFACE)
        list_frame.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 4))
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)

        self.file_list = tk.Listbox(
            list_frame,
            bg=LOG_BG,
            fg=TEXT,
            selectbackground=PRIMARY,
            selectforeground="#FFFFFF",
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            font=(MONO_FONT, 10),
            selectmode=tk.EXTENDED,
            activestyle="none",
        )
        self.file_list.grid(row=0, column=0, sticky="nsew")
        list_scroll = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.file_list.yview
        )
        list_scroll.grid(row=0, column=1, sticky="ns")
        self.file_list.configure(yscrollcommand=list_scroll.set)
        self.file_list.bind("<Double-1>", self._on_list_double_click)

        actions = tk.Frame(bottom, bg=SURFACE)
        actions.grid(row=3, column=0, sticky="ew", padx=12, pady=(4, 12))
        self._button(actions, "Refresh", self._on_refresh_browser).pack(
            side="left", padx=(0, 6)
        )
        self._button(
            actions,
            "Pull Selected to PC",
            self._on_pull_selected,
            bg=PRIMARY,
            fg="#FFFFFF",
            hover="#2563EB",
            bold=True,
        ).pack(side="left")
        self.browser_status = self._label(
            actions, "", size=9, color=MUTED, bg=SURFACE
        )
        self.browser_status.pack(side="right")

    # ---------------------------- Tab 3 -------------------------------- #
    def _build_tab_log(self, parent: tk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        head = tk.Frame(parent, bg=SURFACE)
        head.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        self._label(head, "Activity Log", size=11, bold=True, bg=SURFACE).pack(
            side="left"
        )
        self._button(head, "Clear", self._clear_log).pack(side="right")

        wrap = tk.Frame(parent, bg=SURFACE)
        wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)

        self.log_text = tk.Text(
            wrap,
            bg=LOG_BG,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            font=(MONO_FONT, 9),
            state="disabled",
            wrap="word",
            padx=10,
            pady=8,
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")
        log_scroll = ttk.Scrollbar(
            wrap, orient="vertical", command=self.log_text.yview
        )
        log_scroll.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=log_scroll.set)

    # ------------------------------------------------------------------ #
    # Logging
    # ------------------------------------------------------------------ #
    def _append_log(self, msg: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{stamp}] {msg}\n")
        try:
            line_count = int(self.log_text.index("end-1c").split(".")[0])
            if line_count > 2000:
                self.log_text.delete("1.0", f"{line_count - 500}.0")
        except (ValueError, tk.TclError):
            pass
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    # ------------------------------------------------------------------ #
    # Status header
    # ------------------------------------------------------------------ #
    def _refresh_status(self) -> None:
        if self.session_running or self.scr.is_running():
            text, color = "DeX Running", STATUS_COLORS["running"]
        elif self.connection == "usb":
            text, color = "USB Connected", STATUS_COLORS["usb"]
        elif self.connection == "wifi":
            text, color = "Wi-Fi Connected", STATUS_COLORS["wifi"]
        else:
            text, color = "Waiting for Pixel 6...", STATUS_COLORS["waiting"]
        self.status_pill.configure(text=text, bg=color)

        if self.battery:
            level = self.battery.get("level", "--")
            charging = bool(self.battery.get("charging"))
            self.battery_badge.configure(
                text=f"⚡ {level}%" if charging else f"{level}%",
                fg=GREEN if charging else MUTED,
            )
        else:
            self.battery_badge.configure(text="--", fg=MUTED)

        # Launch button + apply button states.
        if self.session_running:
            self.launch_btn.configure(
                text="Stop Pixel DeX", bg=RED, activebackground="#DC2626"
            )
            self.apply_btn.configure(state="normal")
        else:
            self.launch_btn.configure(
                text="Launch Pixel DeX", bg=PRIMARY, activebackground="#2563EB"
            )
            self.apply_btn.configure(state="disabled")

    def _apply_device_state(
        self,
        target: dict[str, Any] | None,
        battery: dict[str, Any] | None,
        is_usb: bool,
    ) -> None:
        with self._dev_lock:
            self.device = target
        if battery:
            self.battery = battery
        if target is None:
            self.connection = "none"
        else:
            self.connection = "usb" if is_usb else "wifi"
        self._refresh_status()

    def _remember_wifi_ip(self, ip: str) -> None:
        if self.cfg.get("wifi_ip") != ip:
            self.cfg["wifi_ip"] = ip
            self.var_wifi_ip.set(ip)
            appconfig.save_config(self.cfg)
            self._append_log(f"[device] cached Wi-Fi IP {ip}")

    # ------------------------------------------------------------------ #
    # Device watcher (2.5 s)
    # ------------------------------------------------------------------ #
    def _device_watch_loop(self) -> None:
        tick = 0
        prev_connected = False
        prev_usb = False
        while not self._stop.is_set():
            tick += 1
            try:
                cfg = self.cfg
                target = self.helper.find_target_device(
                    str(cfg.get("preferred_serial", "")),
                    str(cfg.get("wifi_ip", "")),
                    int(cfg.get("wifi_port", 5555)),
                )
                is_usb = bool(target) and not target["is_wifi"]

                battery: dict[str, Any] | None = None
                if target:
                    if tick % 3 == 1:
                        try:
                            battery = self.helper.get_battery_info(target["serial"])
                        except Exception:
                            battery = None
                    # Silently cache the latest Wi-Fi IP while USB is attached.
                    if is_usb and (not prev_usb or tick % 12 == 1):
                        try:
                            ip = self.helper.get_wifi_ip(target["serial"])
                        except Exception:
                            ip = None
                        if ip and ip != cfg.get("wifi_ip"):
                            self._post(lambda ip=ip: self._remember_wifi_ip(ip))

                if target and not prev_connected:
                    kind = "USB" if is_usb else f"Wi-Fi {target['serial']}"
                    self._post_log(f"[device] Pixel 6 connected over {kind}")
                if not target and prev_connected:
                    self._post_log("[device] Pixel 6 disconnected")

                # Auto-launch on USB plug-in.
                if (
                    target
                    and is_usb
                    and not prev_connected
                    and bool(cfg.get("auto_launch_usb", True))
                    and not self.scr.is_running()
                    and not self._launching
                ):
                    self._post_log(
                        "[device] USB plug-in detected — auto-launching Pixel DeX"
                    )
                    self._start_session_async()

                prev_connected = bool(target)
                prev_usb = is_usb
                self._post(
                    lambda t=target, b=battery, u=is_usb: self._apply_device_state(
                        t, b, u
                    )
                )
            except Exception as exc:
                self._post_log(f"[watch] device poll error: {exc}")
            self._stop.wait(2.5)

    # ------------------------------------------------------------------ #
    # ToPC auto-pull watcher (4 s)
    # ------------------------------------------------------------------ #
    def _topc_watch_loop(self) -> None:
        while not self._stop.is_set():
            self._stop.wait(4)
            if self._stop.is_set():
                break
            try:
                cfg = self.cfg
                if not bool(cfg.get("auto_pull_topc", True)):
                    continue
                with self._dev_lock:
                    dev = dict(self.device) if self.device else None
                if not dev:
                    continue
                pulled = self.helper.poll_topc_folder(
                    dev["serial"],
                    Path(str(cfg.get("pull_dir", ""))),
                    str(cfg.get("remote_to_pc_dir", "/sdcard/Download/ToPC")),
                )
                if pulled:
                    self._post_log("[topc] pulled from phone: " + ", ".join(pulled))
            except Exception as exc:
                self._post_log(f"[topc] watcher error: {exc}")

    # ------------------------------------------------------------------ #
    # Config helpers (main thread only)
    # ------------------------------------------------------------------ #
    def _sync_cfg(self) -> None:
        try:
            self.cfg["resolution"] = self.var_res.get()
            self.cfg["dpi"] = int(self.var_dpi.get())
            self.cfg["mouse_mode"] = self.var_mouse.get()
            self.cfg["keyboard_mode"] = self.var_kb.get()
            self.cfg["video_codec"] = self.var_codec.get()
            self.cfg["video_bitrate"] = self.var_bitrate.get()
            self.cfg["max_fps"] = int(self.var_fps.get())
            self.cfg["wifi_ip"] = self.var_wifi_ip.get().strip()
            try:
                self.cfg["wifi_port"] = int(self.var_wifi_port.get().strip())
            except ValueError:
                self.cfg["wifi_port"] = 5555
            for key, var in self.vars.items():
                self.cfg[key] = bool(var.get())
        except tk.TclError:
            pass

    def _save_cfg(self) -> None:
        self._sync_cfg()
        appconfig.save_config(self.cfg)

    def _on_toggle(self, key: str) -> None:
        self.cfg[key] = bool(self.vars[key].get())
        appconfig.save_config(self.cfg)

    # ------------------------------------------------------------------ #
    # Launch / stop session
    # ------------------------------------------------------------------ #
    def _on_launch_click(self) -> None:
        if self._launching:
            return
        if self.session_running or self.scr.is_running():
            self._stop_session_async()
        else:
            self._start_session_async()

    def _start_session_async(self) -> None:
        if self._launching or self.scr.is_running():
            return
        self._launching = True
        self._post(self._refresh_status)
        snapshot = dict(self.cfg)
        threading.Thread(
            target=self._launch_worker, args=(snapshot,), name="launch", daemon=True
        ).start()

    def _launch_worker(self, cfg: dict[str, Any]) -> None:
        try:
            target = self._get_target(cfg)
            if not target:
                self._post_log("[launch] Pixel 6 not connected — cannot start DeX")
                return
            serial = target["serial"]
            self._post_log(f"[launch] starting Pixel DeX session on {serial} ...")

            def on_event(event: tuple[str, Any]) -> None:
                self._post(lambda e=event: self._handle_scrcpy_event(e))

            if self.scr.start(serial, cfg, on_event):
                self._post(lambda: self._set_session(True))
        except Exception as exc:
            self._post_log(f"[launch] error: {exc}")
        finally:

            def clear_flag() -> None:
                self._launching = False
                self._refresh_status()

            self._post(clear_flag)

    def _set_session(self, flag: bool) -> None:
        self.session_running = flag
        if not flag:
            self.vd_id = None
        self._refresh_status()

    def _handle_scrcpy_event(self, event: tuple[str, Any]) -> None:
        kind, payload = event
        if kind == "log":
            self._append_log(str(payload))
        elif kind == "vd_ready":
            self.vd_id = int(payload)
            self._append_log(f"[scrcpy] virtual DeX display ready (id={payload})")
            self._refresh_status()
        elif kind == "exited":
            self.session_running = False
            self.vd_id = None
            self._launching = False
            self._append_log(f"[scrcpy] session exited (code {payload})")
            self._refresh_status()

    def _stop_session_async(self) -> None:
        self._post_log("[scrcpy] stopping Pixel DeX ...")
        threading.Thread(
            target=self._stop_worker, name="stop-session", daemon=True
        ).start()

    def _stop_worker(self) -> None:
        try:
            self.scr.stop()
        except Exception as exc:
            self._post_log(f"[stop] error: {exc}")
        finally:

            def done() -> None:
                self._set_session(False)
                self._append_log("[scrcpy] Pixel DeX stopped")

            self._post(done)

    def _on_apply_restart(self) -> None:
        if not (self.session_running or self.scr.is_running()):
            return
        self._post_log("[cfg] applying settings & restarting the stream ...")
        self._save_cfg()

        def worker() -> None:
            try:
                self.scr.stop()
            except Exception:
                pass
            time.sleep(0.5)
            self._start_session_async()

        threading.Thread(target=worker, name="apply-restart", daemon=True).start()

    def _auto_start_once(self) -> None:
        if self.scr.is_running() or self._launching:
            return
        target = self._get_target()
        if target:
            self._append_log(
                f"[auto] Pixel 6 found on {target['serial']} — starting DeX"
            )
            self._start_session_async()

    def _get_target(self, cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
        with self._dev_lock:
            cached = dict(self.device) if self.device else None
        if cached and cached.get("state") == "device":
            return cached
        cfg = cfg or self.cfg
        return self.helper.find_target_device(
            str(cfg.get("preferred_serial", "")),
            str(cfg.get("wifi_ip", "")),
            int(cfg.get("wifi_port", 5555)),
        )

    def _find_usb_serial(self, cfg: dict[str, Any]) -> str | None:
        devices = [
            d
            for d in self.helper.list_devices()
            if d["state"] == "device" and not d["is_wifi"]
        ]
        for d in devices:
            if d["serial"] == cfg.get("preferred_serial"):
                return d["serial"]
        for d in devices:
            hay = f"{d['model']} {d['product']}".lower()
            if "pixel" in hay or "oriole" in hay:
                return d["serial"]
        return devices[0]["serial"] if devices else None

    # ------------------------------------------------------------------ #
    # Wi-Fi actions
    # ------------------------------------------------------------------ #
    def _on_enable_wifi(self) -> None:
        self._save_cfg()
        cfg = dict(self.cfg)
        self._post_log("[wifi] enabling Wi-Fi adb over USB ...")
        threading.Thread(
            target=self._enable_wifi_worker,
            args=(cfg,),
            name="wifi-enable",
            daemon=True,
        ).start()

    def _enable_wifi_worker(self, cfg: dict[str, Any]) -> None:
        try:
            usb_serial = self._find_usb_serial(cfg)
            if not usb_serial:
                self._post_log("[wifi] no USB device found — plug the Pixel 6 in first")
                return
            ok, payload = self.helper.enable_wifi_adb(
                usb_serial, int(cfg.get("wifi_port", 5555))
            )
            if ok:
                ip = payload
                self._post(lambda ip=ip: self._remember_wifi_ip(ip))
                port = int(cfg.get("wifi_port", 5555))
                self._post_log(f"[wifi] connected over Wi-Fi: {ip}:{port}")
                # Invalidate the cached device so the next poll re-detects
                # the Wi-Fi target (no UI state is forced here).
                with self._dev_lock:
                    self.device = None
            else:
                self._post_log(f"[wifi] failed: {payload}")
        except Exception as exc:
            self._post_log(f"[wifi] error: {exc}")

    def _on_connect_wifi(self) -> None:
        self._save_cfg()
        cfg = dict(self.cfg)
        threading.Thread(
            target=self._connect_wifi_worker,
            args=(cfg,),
            name="wifi-connect",
            daemon=True,
        ).start()

    def _connect_wifi_worker(self, cfg: dict[str, Any]) -> None:
        ip = str(cfg.get("wifi_ip", ""))
        port = int(cfg.get("wifi_port", 5555))
        if not ip:
            self._post_log("[wifi] no Wi-Fi IP configured")
            return
        ok, msg = self.helper.connect_wifi(ip, port)
        self._post_log(f"[wifi] {msg}")
        if ok:
            # Force the next watcher tick to pick the Wi-Fi target up.
            with self._dev_lock:
                self.device = None

    # ------------------------------------------------------------------ #
    # Screenshot
    # ------------------------------------------------------------------ #
    def _on_screenshot(self) -> None:
        self._save_cfg()
        cfg = dict(self.cfg)
        threading.Thread(
            target=self._screenshot_worker,
            args=(cfg,),
            name="screenshot",
            daemon=True,
        ).start()

    def _screenshot_worker(self, cfg: dict[str, Any]) -> None:
        target = self._get_target(cfg)
        if not target:
            self._post_log("[shot] Pixel 6 not connected")
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = Path(str(cfg.get("pull_dir", ""))) / f"screenshot_{stamp}.png"
        self._post(lambda: self._set_transfer(f"Capturing {out_path.name} ..."))
        ok, msg = self.helper.take_screenshot(target["serial"], self.vd_id, out_path)
        if ok:
            path = Path(msg)
            self._post(lambda p=path: self._finish_screenshot(p))
        else:
            self._post(lambda m=msg: self._append_log(f"[shot] failed: {m}"))
            self._post(lambda: self._set_transfer("Ready."))

    def _finish_screenshot(self, path: Path) -> None:
        if copy_image_to_clipboard(path):
            self._append_log(f"[shot] saved & copied image to clipboard: {path}")
        else:
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(str(path))
                self._append_log(f"[shot] saved (copied path to clipboard): {path}")
            except tk.TclError:
                self._append_log(f"[shot] saved: {path}")
        self._set_transfer("Ready.")

    # ------------------------------------------------------------------ #
    # File transfer: PC -> phone
    # ------------------------------------------------------------------ #
    def _set_transfer(self, text: str) -> None:
        self.transfer_status.configure(text=text)

    def _setup_drop_target(self) -> None:
        if not HAS_WINDND:
            self._append_log("[dnd] windnd not installed — drag & drop disabled")
            return
        try:
            self.root.update_idletasks()
            # windnd accepts the Tk window itself (it calls winfo_id()).
            windnd.hook_dropfiles(self.root, self._on_drop_files)
            self._append_log(
                "[dnd] drag & drop active — drop files onto this window to push to the phone"
            )
        except Exception as exc:
            self._append_log(f"[dnd] hook failed: {exc}")

    def _on_drop_files(self, files: list[bytes]) -> None:
        paths: list[str] = []
        for item in files:
            try:
                paths.append(os.fsdecode(item))
            except Exception:
                continue
        if paths:
            threading.Thread(
                target=self._push_worker, args=(paths,), name="drop-push", daemon=True
            ).start()

    def _on_send_files(self) -> None:
        picked = filedialog.askopenfilenames(title="Send files to Pixel 6")
        if picked:
            threading.Thread(
                target=self._push_worker,
                args=(list(picked),),
                name="send-files",
                daemon=True,
            ).start()

    def _on_send_folder(self) -> None:
        picked = filedialog.askdirectory(title="Send folder to Pixel 6")
        if picked:
            threading.Thread(
                target=self._push_worker,
                args=([picked],),
                name="send-folder",
                daemon=True,
            ).start()

    def _push_worker(self, paths: list[str]) -> None:
        cfg = dict(self.cfg)
        target = self._get_target(cfg)
        if not target:
            self._post(lambda: self._set_transfer("Pixel 6 not connected."))
            self._post_log("[push] Pixel 6 not connected")
            return
        remote = str(cfg.get("remote_from_pc_dir", "/sdcard/Download/FromPC"))
        names = ", ".join(Path(p).name for p in paths[:4])
        if len(paths) > 4:
            names += f" (+{len(paths) - 4} more)"
        self._post(lambda n=names: self._set_transfer(f"Sending {n} ..."))
        self._post_log(f"[push] sending {len(paths)} item(s) to {remote}/ ...")
        pushed, errors = self.helper.push_paths(target["serial"], paths, remote)
        for err in errors:
            self._post_log(f"[push] {err}")
        self._post_log(f"[push] done — {pushed} item(s) pushed, {len(errors)} error(s)")
        self._post(
            lambda p=pushed, e=len(errors): self._set_transfer(
                f"Sent {p} item(s)" + (f", {e} error(s)" if e else "") + "."
            )
        )

    def _open_transfers(self) -> None:
        folder = Path(str(self.cfg.get("pull_dir", "")))
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except Exception as exc:
            self._post_log(f"[folder] cannot open {folder}: {exc}")

    # ------------------------------------------------------------------ #
    # File transfer: phone -> PC browser
    # ------------------------------------------------------------------ #
    def _goto_dir(self, path: str) -> None:
        if path == "__UP__":
            parts = [p for p in self.browser_dir.split("/") if p]
            if len(parts) > 1:
                path = "/" + "/".join(parts[:-1])
            else:
                path = "/"
        self.browser_dir = path
        self.browser_path_label.configure(text=path)
        self._on_refresh_browser()

    def _on_refresh_browser(self) -> None:
        cfg = dict(self.cfg)
        directory = self.browser_dir
        threading.Thread(
            target=self._refresh_browser_worker,
            args=(cfg, directory),
            name="browser-refresh",
            daemon=True,
        ).start()

    def _refresh_browser_worker(self, cfg: dict[str, Any], directory: str) -> None:
        target = self._get_target(cfg)
        if not target:
            self._post(lambda: self._set_browser_status("Pixel 6 not connected."))
            return
        self._post(lambda: self._set_browser_status("Loading ..."))
        entries = self.helper.list_remote_dir(target["serial"], directory)
        self._post(lambda e=entries: self._populate_browser(e))

    def _populate_browser(self, entries: list[dict[str, Any]]) -> None:
        self.browser_entries = entries
        self.file_list.delete(0, "end")
        for entry in entries:
            prefix = "📁 " if entry["is_dir"] else "📄 "
            self.file_list.insert("end", prefix + entry["name"])
        self._set_browser_status(f"{len(entries)} item(s)")

    def _set_browser_status(self, text: str) -> None:
        self.browser_status.configure(text=text)

    def _on_list_double_click(self, _event: tk.Event) -> None:  # type: ignore[type-arg]
        selection = self.file_list.curselection()
        if not selection:
            return
        entry = self.browser_entries[selection[0]]
        if entry["is_dir"]:
            self._goto_dir(entry["path"])
        else:
            threading.Thread(
                target=self._pull_paths_worker,
                args=([entry["path"]],),
                name="pull-one",
                daemon=True,
            ).start()

    def _on_pull_selected(self) -> None:
        selection = self.file_list.curselection()
        if not selection:
            self._set_browser_status("Nothing selected.")
            return
        paths = [self.browser_entries[i]["path"] for i in selection]
        threading.Thread(
            target=self._pull_paths_worker,
            args=(paths,),
            name="pull-selected",
            daemon=True,
        ).start()

    def _pull_paths_worker(self, remote_paths: list[str]) -> None:
        cfg = dict(self.cfg)
        target = self._get_target(cfg)
        if not target:
            self._post(lambda: self._set_browser_status("Pixel 6 not connected."))
            return
        local_dir = Path(str(cfg.get("pull_dir", "")))
        pulled: list[str] = []
        for remote in remote_paths:
            ok, msg = self.helper.pull_path(target["serial"], remote, local_dir)
            if ok:
                pulled.append(Path(remote).name)
                self._post_log(f"[pull] {Path(remote).name} → {local_dir}")
            else:
                self._post_log(f"[pull] failed {remote}: {msg}")
        if pulled:
            self._post(
                lambda p=len(pulled): self._set_browser_status(f"Pulled {p} item(s).")
            )
        else:
            self._post(lambda: self._set_browser_status("Pull failed."))

    # ------------------------------------------------------------------ #
    # System tray
    # ------------------------------------------------------------------ #
    def _setup_tray(self) -> None:
        if not HAS_PYSTRAY:
            self._append_log("[tray] pystray not available — tray icon disabled")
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
            threading.Thread(target=self._tray_run, name="tray", daemon=True).start()
        except Exception as exc:
            self.tray_icon = None
            self._append_log(f"[tray] failed to start: {exc}")

    def _tray_run(self) -> None:
        try:
            assert self.tray_icon is not None
            self.tray_icon.run()
        except Exception as exc:  # pragma: no cover - defensive
            self._post_log(f"[tray] loop error: {exc}")

    def _tray_show(self, _icon: Any = None) -> None:
        self._post(self._show_window)

    def _tray_launch(self, _icon: Any = None) -> None:
        def action() -> None:
            if not (self.session_running or self.scr.is_running() or self._launching):
                self._start_session_async()

        self._post(action)

    def _tray_stop(self, _icon: Any = None) -> None:
        def action() -> None:
            if self.session_running or self.scr.is_running():
                self._stop_session_async()

        self._post(action)

    def _tray_open(self, _icon: Any = None) -> None:
        self._post(self._open_transfers)

    def _tray_exit(self, _icon: Any = None) -> None:
        self._post(self._exit_app)

    def _show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        try:
            self.root.focus_force()
        except tk.TclError:
            pass
        self._append_log("[tray] window restored")

    def _on_close_request(self) -> None:
        """Clicking X minimises to the tray instead of quitting."""
        self.root.withdraw()
        self._append_log("Minimized to tray — USB auto-launch active")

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
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ #
    # Run
    # ------------------------------------------------------------------ #
    def run(self) -> None:
        self.root.protocol("WM_DELETE_WINDOW", self._on_close_request)
        self.root.after(self.QUEUE_POLL_MS, self._drain_queue)
        self._append_log(
            f"Pixel DeX ready — scrcpy: {appconfig.SCRCPY_EXE or 'not found'} | "
            f"adb: {appconfig.ADB_EXE or 'not found'}"
        )
        self._append_log("[watch] device watcher started (every 2.5s)")
        self.root.mainloop()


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
