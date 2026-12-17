# -*- coding: utf-8 -*-
"""Clear messages for the user (tray, log)."""
from .outputs.base import OutputStatus

RTSS_MESSAGES = {
    OutputStatus.NOT_RUNNING:
        "RTSS is not running. Start RivaTuner Statistics Server (it sits in the tray).",
    OutputStatus.ACCESS_DENIED:
        "No access to RTSS. RTSS runs as administrator, so run Now Playing OSD "
        "as administrator too (right-click -> Run as administrator).",
    OutputStatus.NO_SLOT:
        "All RTSS OSD slots are taken by other apps. Close some of the apps "
        "that write text to RTSS.",
    OutputStatus.BAD_VERSION:
        "Unsupported RTSS version. Update RivaTuner Statistics Server.",
    OutputStatus.BUSY: "",
}

CONFIG_ERROR = "Error in config.ini: %s. Keeping the previous settings."
SAVE_ERROR = "Could not save config.ini: %s. The change is not applied."
WINDOW_FAILED = ("Could not create the safe window, so the text is not shown. Switch Output "
                 "mode to RTSS in the tray menu, and attach the log (tray: Open log) to a bug "
                 "report.")
ALREADY_RUNNING = "Now Playing OSD is already running (see the tray icon)."


def rtss_message(status):
    return RTSS_MESSAGES.get(status, "")
