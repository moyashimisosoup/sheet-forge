"""Set system DPI awareness before any Tk root is created on Windows."""
import os

def configure_dpi():
    if os.name!="nt":return
    import ctypes
    try:
        # Tk 8.6 uses a system-scale layout. Avoid forcing per-monitor v2 on it.
        result=ctypes.windll.shcore.SetProcessDpiAwareness(1)
        if result in (0,-2147024891):return
    except (AttributeError,OSError):pass
    try:ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError,OSError):pass
