"""Run from source without a console window: pythonw start.pyw (or double-click)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from nowplaying_osd.app import main  # noqa: E402

sys.exit(main())
