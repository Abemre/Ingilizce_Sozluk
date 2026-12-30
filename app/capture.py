from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import threading
import time
from typing import Callable

import pyperclip
from pynput import keyboard

_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012
_MOD_ALT = 0x0001
_MOD_CONTROL = 0x0002
_MOD_SHIFT = 0x0004
_MOD_WIN = 0x0008
_MOD_NOREPEAT = 0x4000


def validate_hotkey(hotkey_str: str) -> bool:
    """Return True if pynput can parse the hotkey combination."""
    try:
        parsed = keyboard.HotKey.parse(hotkey_str.strip())
        return bool(parsed)
    except Exception:
        return False


def format_hotkey_display(hotkey_str: str) -> str:
    """Convert '<ctrl>+<shift>+z' into 'Ctrl + Shift + Z'."""
    parts = [p.strip().strip("<>").upper() for p in hotkey_str.split("+") if p.strip()]
    pretty = {"CTRL": "Ctrl", "SHIFT": "Shift", "ALT": "Alt", "CMD": "Win"}
    return " + ".join(pretty.get(p, p) for p in parts)


def _parse_win32_hotkey(hotkey_str: str) -> tuple[int, int] | None:
    """Convert '<ctrl>+<shift>+z' into Win32 (modifiers, vk_code) if supported."""
    tokens = [t.strip().strip("<>").lower() for t in hotkey_str.split("+") if t.strip()]
    if not tokens:
        return None

    modifiers = 0
    vk: int | None = None

    for tok in tokens:
        if tok in ("ctrl", "control"):
            modifiers |= _MOD_CONTROL
        elif tok == "shift":
            modifiers |= _MOD_SHIFT
        elif tok == "alt":
            modifiers |= _MOD_ALT
        elif tok in ("cmd", "win", "super"):
            modifiers |= _MOD_WIN
        elif vk is None:
            if len(tok) == 1 and ("a" <= tok <= "z" or "0" <= tok <= "9"):
                vk = ord(tok.upper())
            elif tok.startswith("f") and tok[1:].isdigit():
                fnum = int(tok[1:])
                if 1 <= fnum <= 24:
                    vk = 0x70 + (fnum - 1)
            elif tok == "space":
                vk = 0x20
            else:
                return None
        else:
            return None

    if vk is None:
        return None
    return modifiers, vk


class SelectionCaptureService:
    """Listens for a global hotkey and captures the currently selected text via clipboard."""

    _SENTINEL = "__PY_DICT_CAPTURE_SENTINEL_9f3c__"

    def __init__(
        self,
        on_captured: Callable[[str], None] | None = None,
        on_triggered: Callable[[], None] | None = None,
        hotkey_id: int = 1,
    ) -> None:
        self._on_captured = on_captured
        self._on_triggered = on_triggered
        self._hotkey_id = hotkey_id
        self._listener: keyboard.GlobalHotKeys | None = None
        self._win_thread: threading.Thread | None = None
        self._win_thread_id: int | None = None
        self._win_ready = threading.Event()
        self._win_registered = False
        self._controller = keyboard.Controller()
        self._lock = threading.Lock()
        self._hotkey = "<ctrl>+<shift>+z"

    @property
    def hotkey(self) -> str:
        return self._hotkey

    def start(self, hotkey_str: str) -> None:
        self.stop()
        if not validate_hotkey(hotkey_str):
            raise ValueError(f"Geçersiz kısayol formatı: {hotkey_str}")
        self._hotkey = hotkey_str.strip()

        if sys.platform == "win32":
            parsed = _parse_win32_hotkey(self._hotkey)
            if parsed is not None:
                mods, vk = parsed
                self._win_ready.clear()
                self._win_registered = False
                self._win_thread = threading.Thread(
                    target=self._run_win32_hotkey_loop,
                    args=(mods, vk),
                    daemon=True,
                )
                self._win_thread.start()
                self._win_ready.wait(timeout=1.0)
                if self._win_registered:
                    return
                self._stop_win32_thread()

        self._listener = keyboard.GlobalHotKeys({self._hotkey: self._handle_hotkey})
        self._listener.daemon = True
        self._listener.start()

    def stop(self) -> None:
        self._stop_win32_thread()
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def _stop_win32_thread(self) -> None:
        if self._win_thread is not None and self._win_thread_id is not None:
            try:
                ctypes.windll.user32.PostThreadMessageW(
                    self._win_thread_id, _WM_QUIT, 0, 0
                )
            except Exception:
                pass
            self._win_thread.join(timeout=1.0)
        self._win_thread = None
        self._win_thread_id = None
        self._win_registered = False

    def _run_win32_hotkey_loop(self, modifiers: int, vk: int) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._win_thread_id = kernel32.GetCurrentThreadId()

        hotkey_id = self._hotkey_id
        ok = bool(user32.RegisterHotKey(None, hotkey_id, modifiers | _MOD_NOREPEAT, vk))
        self._win_registered = ok
        self._win_ready.set()
        if not ok:
            return

        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == _WM_HOTKEY and msg.wParam == hotkey_id:
                    self._handle_hotkey()
        finally:
            user32.UnregisterHotKey(None, hotkey_id)

    def _handle_hotkey(self) -> None:
        threading.Thread(target=self._capture_worker, daemon=True).start()

    def _wait_and_release_modifiers(self) -> None:
        if sys.platform == "win32":
            user32 = ctypes.windll.user32
            deadline = time.monotonic() + 0.35
            while time.monotonic() < deadline:
                ctrl_down = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
                shift_down = bool(user32.GetAsyncKeyState(0x10) & 0x8000)
                alt_down = bool(user32.GetAsyncKeyState(0x12) & 0x8000)
                if not (ctrl_down or shift_down or alt_down):
                    break
                time.sleep(0.02)

        modifiers = (
            keyboard.Key.shift,
            keyboard.Key.shift_l,
            keyboard.Key.shift_r,
            keyboard.Key.alt,
            keyboard.Key.alt_l,
            keyboard.Key.alt_r,
            keyboard.Key.ctrl,
            keyboard.Key.ctrl_l,
            keyboard.Key.ctrl_r,
        )
        for key in modifiers:
            try:
                self._controller.release(key)
            except Exception:
                pass

    def _capture_worker(self) -> None:
        if not self._lock.acquire(blocking=False):
            return
        try:
            if self._on_triggered is not None:
                self._on_triggered()
            elif self._on_captured is not None:
                text = self.capture_selected_text()
                self._on_captured(text)
        finally:
            self._lock.release()

    def capture_selected_text(self) -> str:
        """Simulate Ctrl+C safely, read selected text, and restore the previous clipboard."""
        previous_clipboard: str | None = None
        try:
            previous_clipboard = pyperclip.paste()
        except Exception:
            previous_clipboard = None

        try:
            pyperclip.copy(self._SENTINEL)
        except Exception:
            return ""

        self._wait_and_release_modifiers()
        time.sleep(0.05)

        with self._controller.pressed(keyboard.Key.ctrl):
            self._controller.press("c")
            self._controller.release("c")

        captured = ""
        deadline = time.monotonic() + 0.45
        while time.monotonic() < deadline:
            time.sleep(0.03)
            try:
                current = pyperclip.paste()
            except Exception:
                continue
            if current and current != self._SENTINEL:
                captured = current
                break

        if previous_clipboard is not None:
            try:
                pyperclip.copy(previous_clipboard)
            except Exception:
                pass
        else:
            try:
                pyperclip.copy("")
            except Exception:
                pass

        return " ".join(captured.strip().split())
