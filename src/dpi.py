import ctypes
import sys


def set_dpi_awareness() -> None:
    """Hace que las coordenadas de Windows sean píxeles físicos. Llamar antes de crear ventanas."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()
