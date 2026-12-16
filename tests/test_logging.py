import faulthandler
import logging
import os
import threading

from nowplaying_osd import app


def test_log_rotates_with_crash_log_enabled(tmp_path):
    """faulthandler must not hold the main log open: on Windows the rotation rename would fail
    and every later record would be lost."""
    log_path = str(tmp_path / "nowplaying_osd.log")
    root = logging.getLogger()
    old_handlers, old_level, old_hook = root.handlers[:], root.level, threading.excepthook
    try:
        app.setup_logging(logging.INFO, log_path)
        root.handlers[0].maxBytes = 2000
        app.enable_crash_log(log_path)
        for i in range(100):
            logging.getLogger("test").info("line %d %s", i, "x" * 50)
        for h in root.handlers:
            h.close()
        assert os.path.exists(log_path + ".1")
        with open(log_path, encoding="utf-8") as f:
            assert "line 99 " in f.read()
    finally:
        faulthandler.disable()
        app.enable_crash_log.file.close()
        root.handlers[:] = old_handlers
        root.setLevel(old_level)
        threading.excepthook = old_hook
