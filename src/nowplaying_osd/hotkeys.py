# -*- coding: utf-8 -*-
"""Global hotkeys via RegisterHotKey.

The game's keyboard input is not intercepted (no hooks): Windows sends WM_HOTKEY
to the thread that registered the combination. That thread has its own message queue.
"""
import ctypes
import logging
import threading

from . import win32

log = logging.getLogger(__name__)

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

MODIFIERS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT,
             "shift": MOD_SHIFT, "win": MOD_WIN}

VK = {"up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
      "pageup": 0x21, "pgup": 0x21, "pagedown": 0x22, "pgdn": 0x22,
      "home": 0x24, "end": 0x23, "insert": 0x2D, "ins": 0x2D, "delete": 0x2E, "del": 0x2E,
      "space": 0x20, "tab": 0x09, "enter": 0x0D, "backspace": 0x08, "pause": 0x13,
      "scrolllock": 0x91, "numlock": 0x90,
      "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE}
VK.update({"f%d" % i: 0x70 + i - 1 for i in range(1, 25)})
VK.update({"num%d" % i: 0x60 + i for i in range(10)})

# Actions where auto-repeat while held is useful.
REPEATABLE = {"move_up", "move_down", "move_left", "move_right"}


class HotkeyError(ValueError):
    pass


def parse(text):
    """'Ctrl+Alt+Up' → (modifiers, vk). Empty string → None."""
    text = (text or "").strip()
    if not text:
        return None
    parts = [p.strip().lower() for p in text.replace(" ", "").split("+")]
    if not all(parts):
        raise HotkeyError("bad key combination %r" % text)
    *mods, key = parts
    m = 0
    for name in mods:
        if name not in MODIFIERS:
            raise HotkeyError("unknown modifier %r in %r" % (name, text))
        m |= MODIFIERS[name]
    if key in VK:
        vk = VK[key]
    elif len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    else:
        raise HotkeyError("unknown key %r in %r" % (key, text))
    if not m:
        raise HotkeyError("combination %r without Ctrl/Alt/Shift/Win would steal the game's key"
                          % text)
    return m, vk


class HotkeyThread(threading.Thread):
    """Registers combinations and calls callback(action) from its own thread."""

    def __init__(self, bindings, callback):
        super().__init__(name="hotkeys", daemon=True)
        self.bindings = bindings  # {action: "Ctrl+Alt+Up"}
        self.callback = callback
        self.errors = []
        self._tid = None
        self._ready = threading.Event()

    def run(self):
        from ctypes import wintypes
        kernel32, user32 = win32.kernel32, win32.user32
        self._tid = kernel32.GetCurrentThreadId()
        actions = {}
        for i, (action, text) in enumerate(sorted(self.bindings.items()), start=1):
            try:
                parsed = parse(text)
            except HotkeyError as e:
                self.errors.append("[hotkeys] %s: %s" % (action, e))
                continue
            if not parsed:
                continue
            mods, vk = parsed
            if action not in REPEATABLE:
                mods |= MOD_NOREPEAT
            if user32.RegisterHotKey(None, i, mods, vk):
                actions[i] = action
            else:
                self.errors.append("[hotkeys] %s: combination %s is already taken by another app"
                                   % (action, text))
        self._ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam in actions:
                    try:
                        self.callback(actions[msg.wParam])
                    except Exception:
                        log.exception("hotkey handling error")
        finally:
            for i in actions:
                user32.UnregisterHotKey(None, i)

    def wait_ready(self, timeout=2.0):
        self._ready.wait(timeout)
        return self.errors

    def stop(self, timeout=1.0):
        """Ends the thread and waits until it has unregistered its combinations, so a new
        HotkeyThread can register the same ones right away."""
        if self._tid:
            win32.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        if self.is_alive() and threading.current_thread() is not self:
            self.join(timeout)
