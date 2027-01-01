# -*- coding: utf-8 -*-
"""Active game: foreground window → process → exe, client area size, monitor.

Only reads window information (GetForegroundWindow, GetClientRect, MonitorFromWindow).
Nothing is injected into the game process and its memory is not read.
"""
import ctypes
import os

from . import win32
from .outputs.base import Target

if win32.IS_WINDOWS:
    from ctypes import wintypes as wt

    user32 = win32.user32
    user32.GetForegroundWindow.restype = wt.HWND
    user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    user32.GetWindowThreadProcessId.restype = wt.DWORD
    user32.IsWindowVisible.argtypes = [wt.HWND]
    user32.IsIconic.argtypes = [wt.HWND]
    user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
    user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
    user32.MonitorFromWindow.restype = wt.HANDLE
    user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
    user32.MonitorFromPoint.restype = wt.HANDLE
    user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.c_void_p]
    user32.EnumDisplayMonitors.argtypes = [wt.HDC, ctypes.c_void_p, ctypes.c_void_p,
                                           wt.LPARAM]
    try:
        _shcore = ctypes.WinDLL("shcore")
        _shcore.GetDpiForMonitor.argtypes = [wt.HANDLE, ctypes.c_int,
                                             ctypes.POINTER(wt.UINT), ctypes.POINTER(wt.UINT)]
    except OSError:  # pragma: no cover
        _shcore = None

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                    ("dwFlags", wt.DWORD)]

    MONITOR_DEFAULTTONEAREST = 2
    MONITOR_DEFAULTTOPRIMARY = 1

# Not games, although RTSS attaches to them (3D acceleration) and they can go fullscreen (video).
NOT_GAMES = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe",
                       "vivaldi.exe", "duckduckgo.exe", "yandex.exe", "browser.exe",
                       "discord.exe", "telegram.exe", "steamwebhelper.exe", "steam.exe",
                       "claude.exe", "code.exe", "explorer.exe", "aimp.exe", "quodlibet.exe",
                       "vlc.exe", "mpc-hc64.exe", "mpc-be64.exe", "obs64.exe", "spotify.exe",
                       "epicgameslauncher.exe", "galaxyclient.exe", "battle.net.exe",
                       "anki.exe"})

# Processes not treated as games (desktop, taskbar, the overlay itself).
SHELL_EXES = frozenset({"explorer.exe", "shellexperiencehost.exe", "searchhost.exe",
                        "startmenuexperiencehost.exe", "applicationframehost.exe",
                        "textinputhost.exe", "lockapp.exe"})


def _rect_tuple(r):
    return (r.left, r.top, r.right, r.bottom)


def monitor_info(hmon):
    """(full monitor area, dpi)."""
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(mi)
    user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
    dpi = 96
    if _shcore:
        x, y = wt.UINT(), wt.UINT()
        if _shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(x), ctypes.byref(y)) == 0:
            dpi = x.value
    return _rect_tuple(mi.rcMonitor), dpi


def monitors():
    """List of HMONITOR in enumeration order (1 = first)."""
    result = []
    proto = ctypes.WINFUNCTYPE(wt.BOOL, wt.HANDLE, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)

    def cb(hmon, _hdc, _rect, _lp):
        result.append(hmon)
        return True

    user32.EnumDisplayMonitors(None, None, proto(cb), 0)
    return result


def primary_monitor():
    return user32.MonitorFromPoint(wt.POINT(0, 0), MONITOR_DEFAULTTOPRIMARY)


QUNS_RUNNING_D3D_FULL_SCREEN = 3


def exclusive_fullscreen():
    """Windows reports that an exclusive fullscreen Direct3D app is running.
    Normal windows aren't visible over it, so RTSS is needed."""
    state = ctypes.c_int(0)
    try:
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
            return False
    except (AttributeError, OSError):
        return False
    return state.value == QUNS_RUNNING_D3D_FULL_SCREEN


def on_screen(hwnd):
    """The window still exists and is neither hidden nor minimized."""
    return bool(win32.IS_WINDOWS and hwnd and user32.IsWindowVisible(hwnd)
                and not user32.IsIconic(hwnd))


def covers(window_rect, monitor_rect):
    """The window's client area covers the whole monitor (borderless or fullscreen).
    In a normal maximized window, the title bar and taskbar cut it down."""
    wl, wt_, wr, wb = window_rect
    ml, mt, mr, mb = monitor_rect
    return wl <= ml and wt_ <= mt and wr >= mr and wb >= mb


def looks_like_game(exe, fullscreen, rtss_3d, known=()):
    """Whether to show the safe window over this app."""
    if not exe:
        return False
    if exe in known:
        return True
    if exe in NOT_GAMES:
        return False
    return fullscreen or rtss_3d


def foreground(own_pid=None, monitor_choice="game", rtss_3d_pids=frozenset(), known=()):
    """Target for the foreground window, or None if it is one of our own windows.

    Our own window is in front while the tray menu is open (pystray makes its window the
    foreground one to show the menu): the caller keeps the target it had, so tray actions
    apply to the game the user came from, on that game's monitor.
    rtss_3d_pids: processes RTSS attached to as 3D apps;
    known: exes from [game:...] sections and config.ini lists (always games)."""
    own_pid = own_pid or os.getpid()
    hwnd = user32.GetForegroundWindow()
    exe = exe_path = ""
    cw = ch = 0
    pid = wt.DWORD()
    wrect = (0, 0, 0, 0)
    if hwnd:
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own_pid:
            return None
        exe_path = win32.process_exe(pid.value) or ""
        exe = win32.exe_name(exe_path)
        if exe in SHELL_EXES:
            exe = exe_path = ""
        r = wt.RECT()
        if user32.GetClientRect(hwnd, ctypes.byref(r)):
            cw, ch = r.right - r.left, r.bottom - r.top
            origin = wt.POINT(0, 0)
            if user32.ClientToScreen(hwnd, ctypes.byref(origin)):
                wrect = (origin.x, origin.y, origin.x + cw, origin.y + ch)

    if monitor_choice == "primary":
        hmon = primary_monitor()
    elif monitor_choice.isdigit():
        mons = monitors()
        idx = int(monitor_choice) - 1
        hmon = mons[idx] if 0 <= idx < len(mons) else primary_monitor()
    else:
        hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST) if hwnd \
            else primary_monitor()
    area, dpi = monitor_info(hmon)
    own_mon = area
    if hwnd:
        own_mon = monitor_info(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST))[0]
    game = looks_like_game(exe, covers(wrect, own_mon), pid.value in rtss_3d_pids, known)
    return Target(exe=exe, exe_path=exe_path, hwnd=hwnd or 0, client_w=cw, client_h=ch,
                  monitor=area, dpi=dpi, is_game=game,
                  exclusive=bool(exe) and exclusive_fullscreen(),
                  rtss_attached=pid.value in rtss_3d_pids)
