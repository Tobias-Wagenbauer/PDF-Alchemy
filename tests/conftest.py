import os
import sys

# Must be set before any Qt module creates a QApplication.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

if sys.platform == "win32":
    import ctypes

    # Qt's Windows platform initializes OLE, the offscreen one doesn't; without
    # it printer drivers raise (handled) COM errors that faulthandler reports.
    ctypes.windll.ole32.OleInitialize(None)
