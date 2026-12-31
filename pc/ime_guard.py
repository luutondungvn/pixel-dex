"""Windows WH_KEYBOARD_LL IME guard for isolating scrcpy from PC IMEs.

Prevents third-party Vietnamese input methods (EVKey, UniKey, OpenKey) and the
Windows built-in IME from intercepting keys typed into the Pixel DeX window.
Keystrokes are forwarded directly to scrcpy via ``PostMessageW`` as raw US
keyboard messages while leaving every other Windows application untouched.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys
import threading
from typing import Callable

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012

LLKHF_EXTENDED = 0x01
LLKHF_INJECTED = 0x10

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_CAPITAL = 0x14
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_PACKET = 0xE7

_MODIFIER_VKS = frozenset(
    {
        VK_SHIFT,
        VK_CONTROL,
        VK_MENU,
        VK_CAPITAL,
        VK_LWIN,
        VK_RWIN,
        VK_LSHIFT,
        VK_RSHIFT,
        VK_LCONTROL,
        VK_RCONTROL,
        VK_LMENU,
        VK_RMENU,
    }
)


def _is_typing_vk(vk: int) -> bool:
    """True for printable / text-editing keys handled by Pixel DeX's internal IME."""
    if 0x41 <= vk <= 0x5A:  # A-Z
        return True
    if 0x30 <= vk <= 0x39:  # 0-9
        return True
    if vk in (VK_SPACE, VK_BACK, VK_RETURN):
        return True
    if 0x60 <= vk <= 0x6F:  # Numpad
        return True
    if 0xBA <= vk <= 0xDF:  # OEM punctuation
        return True
    return False


def _needs_wm_char(vk: int, shift_down: bool) -> bool:
    """Send WM_CHAR only for punctuation/shifted digits so SDL/scrcpy never double-types."""
    if 0x41 <= vk <= 0x5A or vk in (VK_SPACE, VK_BACK, VK_RETURN):
        return False
    if 0x30 <= vk <= 0x39:
        return shift_down
    return 0xBA <= vk <= 0xDF or 0x6A <= vk <= 0x6F


if sys.platform == "win32":
    LRESULT = ctypes.c_ssize_t

    class _KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wt.DWORD),
            ("scanCode", wt.DWORD),
            ("flags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    _HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)

    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
    _imm32 = ctypes.windll.imm32

    _user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, wt.HINSTANCE, wt.DWORD]
    _user32.SetWindowsHookExW.restype = wt.HANDLE
    _user32.CallNextHookEx.argtypes = [wt.HANDLE, ctypes.c_int, wt.WPARAM, wt.LPARAM]
    _user32.CallNextHookEx.restype = LRESULT
    _user32.UnhookWindowsHookEx.argtypes = [wt.HANDLE]
    _user32.UnhookWindowsHookEx.restype = wt.BOOL
    _user32.GetForegroundWindow.argtypes = []
    _user32.GetForegroundWindow.restype = wt.HWND
    _user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wt.DWORD
    _user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _user32.PostMessageW.restype = wt.BOOL
    _user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
    _user32.PostThreadMessageW.restype = wt.BOOL
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
    _user32.GetMessageW.restype = wt.BOOL
    _user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
    _user32.TranslateMessage.restype = wt.BOOL
    _user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
    _user32.DispatchMessageW.restype = LRESULT
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    _user32.GetKeyState.argtypes = [ctypes.c_int]
    _user32.GetKeyState.restype = ctypes.c_short
    _user32.LoadKeyboardLayoutW.argtypes = [wt.LPCWSTR, wt.UINT]
    _user32.LoadKeyboardLayoutW.restype = wt.HKL
    _user32.ToUnicodeEx.argtypes = [
        wt.UINT,
        wt.UINT,
        ctypes.POINTER(ctypes.c_ubyte),
        wt.LPWSTR,
        ctypes.c_int,
        wt.UINT,
        wt.HKL,
    ]
    _user32.ToUnicodeEx.restype = ctypes.c_int
    _kernel32.GetCurrentThreadId.argtypes = []
    _kernel32.GetCurrentThreadId.restype = wt.DWORD
    _imm32.ImmAssociateContextEx.argtypes = [wt.HWND, wt.HANDLE, wt.DWORD]
    _imm32.ImmAssociateContextEx.restype = wt.BOOL


class ScrcpyImeGuard:
    """Isolates a single ``scrcpy.exe`` PID from Windows & third-party IMEs."""

    def __init__(
        self,
        target_pid: int,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        self.target_pid = int(target_pid)
        self._on_log = on_log
        self._thread: threading.Thread | None = None
        self._thread_id: int = 0
        self._hook: int | None = None
        self._hook_proc: object | None = None
        self._detached_hwnds: set[int] = set()
        self._us_hkl: int = 0
        self._running = False
        self._stop_event = threading.Event()

    def _log(self, msg: str) -> None:
        if self._on_log is not None:
            try:
                self._on_log(msg)
            except Exception:
                pass

    def start(self) -> bool:
        if sys.platform != "win32" or self.target_pid <= 0 or self._running:
            return False
        self._stop_event.clear()
        self._running = True
        self._thread = threading.Thread(
            target=self._run, name="ime-guard", daemon=True
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        if not self._running:
            return
        self._stop_event.set()
        self._running = False
        if sys.platform == "win32" and self._thread_id:
            try:
                _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.5)
        self._thread = None
        self._thread_id = 0

    def _is_target_foreground(self) -> int:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return 0
        pid = wt.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) != self.target_pid:
            return 0
        hval = int(hwnd)
        if hval not in self._detached_hwnds:
            self._detached_hwnds.add(hval)
            try:
                _imm32.ImmAssociateContextEx(hwnd, None, 0)
            except Exception:
                pass
        return hval

    @staticmethod
    def _down(vk: int) -> bool:
        return bool(_user32.GetAsyncKeyState(vk) & 0x8000)

    def _to_us_ascii(self, vk: int, scan_code: int) -> str:
        if not self._us_hkl:
            self._us_hkl = int(_user32.LoadKeyboardLayoutW("00000409", 0)) or 0
        state = (ctypes.c_ubyte * 256)()
        if self._down(VK_SHIFT):
            state[VK_SHIFT] = 0x80
        if _user32.GetKeyState(VK_CAPITAL) & 1:
            state[VK_CAPITAL] = 0x01
        buf = ctypes.create_unicode_buffer(8)
        n = _user32.ToUnicodeEx(
            vk, scan_code, state, buf, len(buf), 0, wt.HKL(self._us_hkl)
        )
        if n == 1:
            ch = buf.value[0]
            if 32 < ord(ch) < 127:
                return ch
        return ""

    def _callback(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code >= 0 and not self._stop_event.is_set():
            fg = self._is_target_foreground()
            if fg:
                kb = ctypes.cast(l_param, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                vk = int(kb.vkCode)
                flags = int(kb.flags)
                injected = bool(flags & LLKHF_INJECTED)

                # Block injected Unicode packets (e.g. EVKey64 / UniKey output)
                if injected and vk == VK_PACKET:
                    return 1

                if not injected and _is_typing_vk(vk):
                    if vk in _MODIFIER_VKS or vk in (VK_TAB, VK_ESCAPE):
                        return _user32.CallNextHookEx(None, n_code, w_param, l_param)
                    if (
                        self._down(VK_CONTROL)
                        or self._down(VK_MENU)
                        or self._down(VK_LWIN)
                        or self._down(VK_RWIN)
                    ):
                        return _user32.CallNextHookEx(None, n_code, w_param, l_param)

                    is_up = w_param in (WM_KEYUP, WM_SYSKEYUP)
                    ext = 1 if (flags & LLKHF_EXTENDED) else 0
                    scan = int(kb.scanCode) & 0xFF
                    lp = 1 | (scan << 16) | (ext << 24) | ((0xC0 << 24) if is_up else 0)
                    _user32.PostMessageW(
                        wt.HWND(fg), WM_KEYUP if is_up else WM_KEYDOWN, vk, lp
                    )
                    if not is_up and _needs_wm_char(vk, self._down(VK_SHIFT)):
                        ch = self._to_us_ascii(vk, scan)
                        if ch:
                            _user32.PostMessageW(wt.HWND(fg), WM_CHAR, ord(ch), lp)
                    return 1
        return _user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _run(self) -> None:
        self._thread_id = int(_kernel32.GetCurrentThreadId())
        proc = _HOOKPROC(self._callback)
        self._hook_proc = proc
        hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, proc, None, 0)
        if not hook:
            self._log("[ime-guard] failed to install WH_KEYBOARD_LL hook")
            self._running = False
            return
        self._hook = int(hook)
        self._log(
            f"[ime-guard] active for scrcpy PID {self.target_pid} (PC IME/EVKey bypassed)"
        )
        msg = wt.MSG()
        try:
            while not self._stop_event.is_set():
                ret = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            try:
                _user32.UnhookWindowsHookEx(hook)
            except Exception:
                pass
            self._hook = None
            self._hook_proc = None
            self._running = False
            self._log("[ime-guard] stopped")


__all__ = ["ScrcpyImeGuard"]
