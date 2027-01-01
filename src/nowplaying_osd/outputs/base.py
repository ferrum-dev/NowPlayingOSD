# -*- coding: utf-8 -*-
"""Common text output interface."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Target:
    """Where output goes: the game's active window.

    client_w/client_h: size of the game's client area (for RTSS coordinates),
    monitor: (left, top, right, bottom) of the whole game monitor in physical pixels,
    dpi: the monitor's DPI.
    """
    exe: str = ""
    exe_path: str = ""  # full path of exe, "" if unknown
    hwnd: int = 0
    client_w: int = 0
    client_h: int = 0
    monitor: tuple = (0, 0, 1920, 1080)
    dpi: int = 96
    is_game: bool = False  # show the safe window over this app
    exclusive: bool = False  # exclusive Direct3D fullscreen: window not visible, RTSS needed
    rtss_attached: bool = False  # RTSS found a 3D API in this process, so it can draw there


class OutputStatus:
    OK = "ok"
    NOT_RUNNING = "not_running"      # RTSS is not running
    ACCESS_DENIED = "access_denied"  # administrator rights needed
    NO_SLOT = "no_slot"              # all OSD slots are taken
    BUSY = "busy"                    # RTSS is rendering now, retry later
    BAD_VERSION = "bad_version"


class Output:
    name = "base"

    def show(self, text, layout, target):
        """Show text (str, lines separated by \\n). Returns OutputStatus."""
        raise NotImplementedError

    def hide(self):
        """Remove the text (release the slot / hide the window)."""
        raise NotImplementedError

    def close(self):
        self.hide()
