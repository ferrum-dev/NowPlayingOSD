# -*- coding: utf-8 -*-
"""Lossless Scaling: a screen-capturing scaler over the game.

While it scales, it puts a fullscreen window of class "LosslessScaling" over the game and
draws the captured, scaled frame in it. With DXGI capture the frame includes every window
under that one. If the safe window sits above it, the text shows twice: once in the
captured frame and once as the window itself. So while it scales with DXGI capture, the
safe window goes right under its window, and only the captured copy is seen.
With WGC capture only the game window is captured, and the safe window stays on top
(it is brought back over the scaler's window if that one starts later).

Excluding the window from capture (SetWindowDisplayAffinity) also removes the copy,
but Lossless Scaling then shows blocky artifacts (tested), so it isn't used.
"""
import logging
import os
import xml.etree.ElementTree as ET

from . import win32

log = logging.getLogger(__name__)

if win32.IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as wt

    win32.user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
    win32.user32.FindWindowW.restype = wt.HWND
    win32.user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]

WINDOW_CLASS = "LosslessScaling"
SETTINGS = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Lossless Scaling", "Settings.xml")


def capture_api(xml_text, exe_path):
    """CaptureApi ("DXGI", "WGC", ...) of the profile for exe_path, else of the Default one.

    Profiles list exes in <Path> separated by ';'. Unknown or broken settings → ""."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return ""
    exe_path = (exe_path or "").lower()
    default = ""
    for profile in root.iter("Profile"):
        api = (profile.findtext("CaptureApi") or "").strip().upper()
        paths = [p.strip().lower() for p in (profile.findtext("Path") or "").split(";")]
        if exe_path and exe_path in paths:
            return api
        if (profile.findtext("Title") or "").strip() == "Default":
            default = api
    return default


class SettingsCache:
    """Settings.xml, reread when it changes."""

    def __init__(self, path=SETTINGS):
        self.path = path
        self._mtime = None
        self._text = ""

    def text(self):
        try:
            mtime = os.stat(self.path).st_mtime_ns
        except OSError:
            return ""
        if mtime != self._mtime:
            try:
                with open(self.path, encoding="utf-8-sig") as f:
                    self._text = f.read()
            except OSError as e:
                log.debug("Lossless Scaling settings: %s", e)
                self._text = ""
            self._mtime = mtime
        return self._text


def _intersects(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def scaler_window(monitor):
    """Visible Lossless Scaling output window on this monitor (left, top, right, bottom), or 0."""
    if not win32.IS_WINDOWS:
        return 0
    user32 = win32.user32
    hwnd = user32.FindWindowW(WINDOW_CLASS, None)
    if not hwnd or not user32.IsWindowVisible(hwnd):
        return 0
    r = wt.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return 0
    return hwnd if _intersects((r.left, r.top, r.right, r.bottom), monitor) else 0
