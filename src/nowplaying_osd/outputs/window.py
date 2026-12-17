# -*- coding: utf-8 -*-
"""Safe window: a separate transparent always-on-top window, nothing injected into the game.

WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST:
clicks pass through, no focus stealing, not in the taskbar or Alt+Tab.
The image (premultiplied BGRA) goes through UpdateLayeredWindow → full Unicode.
Visible in windowed and borderless modes, not in exclusive fullscreen.

Drag mode: the window temporarily stops being click-through, a frame is drawn,
WM_NCHITTEST → HTCAPTION allows mouse dragging. Turning the mode off returns
(origin, size) from set_drag_mode, and the engine saves the new position.
"""
import ctypes
import logging
import threading
import time

from .. import render, win32
from ..layout import window_origin
from .base import Output, OutputStatus

log = logging.getLogger(__name__)

WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008
GWL_EXSTYLE = -20
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW, SWP_FRAMECHANGED = 1, 2, 0x10, 0x40, 0x20
ULW_ALPHA = 2
AC_SRC_OVER, AC_SRC_ALPHA = 0, 1
WM_DESTROY, WM_NCHITTEST, WM_EXITSIZEMOVE, WM_APP, WM_CLOSE = 0x2, 0x84, 0x232, 0x8000, 0x10
WM_MOUSEACTIVATE, MA_NOACTIVATE = 0x21, 3
HTCAPTION = 2
WM_UPDATE = WM_APP + 1
WM_RESTACK = WM_APP + 2
BELOW_LOG_QUIET = 30.0  # z-order changes closer together than this go to DEBUG (a flapping scaler)
CLASS_NAME = "NowPlayingOSDWindow"

if win32.IS_WINDOWS:
    from ctypes import wintypes as wt

    user32, kernel32 = win32.user32, win32.kernel32
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON), ("hCursor", wt.HANDLE),
                    ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                    ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                    ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", ctypes.c_long),
                    ("biHeight", ctypes.c_long), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                    ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]

    user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
    user32.CreateWindowExW.restype = wt.HWND
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT),
                                           ctypes.POINTER(wt.SIZE), wt.HDC,
                                           ctypes.POINTER(wt.POINT), wt.COLORREF,
                                           ctypes.POINTER(BLENDFUNCTION), wt.DWORD]
    user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wt.UINT]
    user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    user32.IsWindow.argtypes = [wt.HWND]
    user32.IsWindowVisible.argtypes = [wt.HWND]
    gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT,
                                       ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
    gdi32.CreateDIBSection.restype = wt.HBITMAP
    gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    gdi32.CreateCompatibleDC.restype = wt.HDC
    gdi32.SelectObject.argtypes = [wt.HDC, wt.HANDLE]
    gdi32.SelectObject.restype = wt.HANDLE
    gdi32.DeleteObject.argtypes = [wt.HANDLE]
    gdi32.DeleteDC.argtypes = [wt.HDC]
    kernel32.GetModuleHandleW.restype = wt.HMODULE
    user32.GetDC.argtypes = [wt.HWND]
    user32.GetDC.restype = wt.HDC
    user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    user32.LoadCursorW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
    user32.LoadCursorW.restype = wt.HANDLE
    user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    user32.DestroyWindow.argtypes = [wt.HWND]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]


def set_dpi_awareness():
    """Per-monitor DPI aware v2 (otherwise coordinates drift on monitors with different scaling)."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):  # pragma: no cover - old Windows
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except OSError:
            pass


def _with_border(img):
    from PIL import ImageDraw
    img = img.copy()
    d = ImageDraw.Draw(img)
    w, h = img.size
    d.rectangle((0, 0, w - 1, h - 1), outline=(255, 200, 0, 255), width=2)
    return img


class WindowOutput(Output):
    name = "window"

    def __init__(self, style_factory):
        """style_factory(layout) → render.Style (the style depends on alignment)."""
        self.style_factory = style_factory
        self.hwnd = None
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._pending = None  # (image, x, y)
        self._visible = False
        self._drag = False
        self._size = (0, 0)
        self._cache_key = None
        self._cache_img = None
        self._below = 0  # window to stay right under (a scaler), 0: on top of everything
        self._below_logged = None  # time.monotonic() of the last INFO about _below
        self._thread = threading.Thread(target=self._run, name="osd-window", daemon=True)
        self._thread.start()
        self._ready.wait(3)

    # ----- window thread -----

    def _run(self):
        hinst = kernel32.GetModuleHandleW(None)
        self._wndproc = WNDPROC(self._proc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.lpszClassName = CLASS_NAME
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32646))  # IDC_SIZEALL
        user32.RegisterClassExW(ctypes.byref(wc))
        ex = (WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
              | WS_EX_TOPMOST)
        self.hwnd = user32.CreateWindowExW(ex, CLASS_NAME, "Now Playing OSD", WS_POPUP,
                                           0, 0, 1, 1, None, None, hinst, None)
        if not self.hwnd:
            log.error("CreateWindowEx failed: error %d", ctypes.get_last_error())
        self._ready.set()
        if not self.hwnd:
            return  # no window, no messages to wait for
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _proc(self, hwnd, msg, wparam, lparam):
        if msg == WM_UPDATE:
            self._apply()
            return 0
        if msg == WM_RESTACK:
            if user32.IsWindowVisible(hwnd):
                self._stack(show=False)
            return 0
        if msg == WM_NCHITTEST and self._drag:
            return HTCAPTION
        if msg == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE
        if msg == WM_CLOSE:
            user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _apply(self):
        with self._lock:
            pending, self._pending = self._pending, None
        if pending is None:
            return
        img, x, y = pending
        if img is None:
            user32.ShowWindow(self.hwnd, SW_HIDE)
            return
        if self._drag:
            img = _with_border(img)
        self._blit(img, x, y)
        self._stack(show=True)

    def _stack(self, show):
        """Over fullscreen borderless windows (or right under a scaler), without activation.

        If the scaler window is already gone, or SetWindowPos fails for another reason,
        go to the top instead, so the window is still shown."""
        flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | (SWP_SHOWWINDOW if show else 0)
        below = self._below
        if below and user32.IsWindow(below):
            if user32.SetWindowPos(self.hwnd, below, 0, 0, 0, 0, flags):
                return
        if not user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags) and show:
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)

    def _blit(self, img, x, y):
        w, h = img.size
        data = render.to_premultiplied_bgra(img)
        bih = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        screen = user32.GetDC(None)
        mem = gdi32.CreateCompatibleDC(screen)
        bmp = gdi32.CreateDIBSection(screen, ctypes.byref(bih), 0, ctypes.byref(bits), None, 0)
        try:
            if not bmp or not bits.value:  # out of GDI memory: writing to NULL would crash
                log.warning("CreateDIBSection %dx%d failed: error %d", w, h,
                            ctypes.get_last_error())
                return
            ctypes.memmove(bits, data, len(data))
            old = gdi32.SelectObject(mem, bmp)
            blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
            ok = user32.UpdateLayeredWindow(
                self.hwnd, screen, ctypes.byref(wt.POINT(x, y)), ctypes.byref(wt.SIZE(w, h)),
                mem, ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), ULW_ALPHA)
            if not ok:
                log.warning("UpdateLayeredWindow: error %d", ctypes.get_last_error())
            gdi32.SelectObject(mem, old)
        finally:
            if bmp:
                gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mem)
            user32.ReleaseDC(None, screen)
        self._size = (w, h)

    def _post(self, img, x=0, y=0):
        with self._lock:
            self._pending = (img, x, y)
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_UPDATE, 0, 0)

    # ----- Output -----

    def image_for(self, text, layout, target):
        style = self.style_factory(layout)
        key = (text, style, target.dpi)
        if key != self._cache_key:
            self._cache_img = render.render(text, style, scale=target.dpi / 96)
            self._cache_key = key
        return self._cache_img

    def show(self, text, layout, target):
        if not self.hwnd:
            return OutputStatus.NOT_RUNNING
        img = self.image_for(text, layout, target)
        if self._drag:  # while dragging, the user sets the position
            x, y = self.current_origin()
        else:
            x, y = window_origin(layout, target.monitor, img.size)
        self._post(img, x, y)
        self._visible = True
        return OutputStatus.OK

    def hide(self):
        if self._visible and not self._drag:
            self._post(None)
            self._visible = False

    def close(self):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
            self._thread.join(2)
            self.hwnd = None

    def place_below(self, hwnd):
        """Keep the window right under hwnd (still topmost if hwnd is), 0: on top of everything.

        Used for Lossless Scaling, see scalers.py. Returns True if it changed."""
        hwnd = hwnd or 0
        if hwnd == self._below:
            return False
        was_below, self._below = bool(self._below), hwnd
        if bool(hwnd) != was_below:
            now = time.monotonic()
            quiet = (self._below_logged is not None
                     and now - self._below_logged < BELOW_LOG_QUIET)
            if not quiet:
                self._below_logged = now
            log.log(logging.DEBUG if quiet else logging.INFO, "safe window %s",
                    "under the scaler window" if hwnd else "on top")
        return True

    def restack(self):
        """Reapply the z-order without redrawing (a topmost window came over this one)."""
        if self.hwnd and self._visible:
            user32.PostMessageW(self.hwnd, WM_RESTACK, 0, 0)

    # ----- dragging -----

    def current_origin(self):
        r = wt.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        return r.left, r.top

    def set_drag_mode(self, enabled):
        """Turns dragging on/off. Returns (origin, size) when turning off."""
        if not self.hwnd or enabled == self._drag:
            return None
        ex = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        ex = ex & ~WS_EX_TRANSPARENT if enabled else ex | WS_EX_TRANSPARENT
        user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, ex)
        self._drag = enabled
        self._cache_key = None  # redraw with / without the frame
        if not enabled:
            return self.current_origin(), self._size
        return None

    @property
    def drag_mode(self):
        return self._drag
