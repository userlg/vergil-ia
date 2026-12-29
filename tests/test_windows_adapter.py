"""Adaptador de Windows. Las lecturas usan una ventana propia; ratón, teclado y portapapeles son falsos."""
import ctypes
import sys
import threading
import time
import uuid

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")


@pytest.fixture
def real_window():
    """Ventana Tk propia: se puede capturar y consultar sin enviarle nada."""
    import tkinter as tk

    from src.windows import Window

    title = f"prueba {uuid.uuid4().hex[:6]}"
    root = tk.Tk()
    root.title(title)
    root.geometry("300x200+50+50")
    root.configure(bg="#FF0000")
    root.update()
    yield root, Window(title, timeout=2)
    root.destroy()


def test_capture_has_the_size_and_pixels_of_the_window(real_window):
    root, window = real_window
    _, _, width, height = window.rect()
    image = window.capture()
    assert image.size == (width, height)
    assert image.getpixel((width // 2, height // 2)) == (255, 0, 0)


def test_window_queries_do_not_fail(real_window):
    root, window = real_window
    left, top, width, height = window.rect()
    assert window.foreground_name()
    assert window.caret_y() is None or isinstance(window.caret_y(), int)
    assert window.is_foreground() in (True, False)
    assert window.owns_point(left + width // 2, top + height // 2) in (True, False)
    window.flash()


def test_focus_gives_up_with_a_clear_message(real_window):
    from src.agent import Aborted

    _, window = real_window
    window.is_foreground = lambda: False
    window.user32 = type("U", (), {"SetForegroundWindow": lambda self, h: 0})()
    with pytest.raises(Aborted, match="primer plano"):
        window.focus(timeout=0.2)


def test_missing_and_minimized_windows_are_reported(real_window):
    from src.agent import Aborted
    from src.windows import Window

    with pytest.raises(Aborted, match="no se encontró"):
        Window(f"no existe {uuid.uuid4().hex}", timeout=0.2)
    root, window = real_window
    root.iconify()
    root.update()
    with pytest.raises(Aborted, match="minimizada"):
        window.rect()


class FakeClipboard:
    """user32 y kernel32 falsos: guardan lo que se habría enviado."""

    def __init__(self, text="lo que tenía el usuario", busy=False, click_result=3):
        self.text, self.busy, self.click_result = text, busy, click_result
        self.keys, self.writes, self.buffers = [], [], {}

    def GetSystemMetrics(self, index):
        return {76: 0, 77: 0, 78: 1920, 79: 1080}[index]

    def SetCursorPos(self, x, y):
        return 1

    def SendInput(self, *args):
        return self.click_result

    def keybd_event(self, code, scan, flags, extra):
        self.keys.append((code, flags))

    def OpenClipboard(self, owner):
        return not self.busy

    def CloseClipboard(self):
        return 1

    def EmptyClipboard(self):
        return 1

    def GetClipboardData(self, fmt):
        if self.text is None:
            return 0
        self.buffers[1] = ctypes.create_unicode_buffer(self.text)
        return 1

    def GlobalLock(self, handle):
        return ctypes.addressof(self.buffers[handle])

    def GlobalUnlock(self, handle):
        return 1

    def GlobalAlloc(self, flags, size):
        self.buffers[2] = ctypes.create_string_buffer(size)
        return 2

    def SetClipboardData(self, fmt, handle):
        self.writes.append(ctypes.wstring_at(ctypes.addressof(self.buffers[handle])))


def actuator_with(api):
    from src.windows import Actuator

    window = type("W", (), {"user32": api, "kernel32": api, "is_foreground": lambda self: True,
                            "owns_point": lambda self, x, y: True, "caret_y": lambda self: None})()
    return Actuator(window, threading.Event())


def test_fill_pastes_the_text_and_restores_the_clipboard():
    api = FakeClipboard()
    actuator_with(api).fill(10, 10, "Marta Ejemplo")
    assert api.writes == ["Marta Ejemplo", "lo que tenía el usuario"]
    assert [code for code, flags in api.keys if flags == 0] == [0x11, 0x41, 0x11, 0x56]  # Ctrl+A, Ctrl+V


def test_fill_with_nothing_to_restore():
    api = FakeClipboard(text=None)
    actuator_with(api).fill(10, 10, "x")
    assert api.writes == ["x"]


def test_busy_clipboard_and_rejected_click_stop_the_step():
    from src.agent import Aborted

    with pytest.raises(Aborted, match="portapapeles"):
        actuator_with(FakeClipboard(busy=True)).fill(10, 10, "x")
    with pytest.raises(Aborted, match="rechazó el clic"):
        actuator_with(FakeClipboard(click_result=1)).click(10, 10)


@pytest.mark.parametrize("escape, cursor", [(True, (500, 500)), (False, (0, 0))])
def test_escape_or_top_left_corner_trigger_the_emergency_stop(monkeypatch, escape, cursor):
    from src import windows

    class User32:
        def GetAsyncKeyState(self, key):
            return 0x8000 if escape else 0

        def GetCursorPos(self, pointer):
            pointer._obj.x, pointer._obj.y = cursor
            return 1

    monkeypatch.setattr(windows, "_load", lambda: (User32(), None, None))
    stop, messages = threading.Event(), []
    windows.watch_emergency_stop(stop, threading.Event(), messages.append).join(timeout=2)
    assert stop.is_set() and "Parada de emergencia" in messages[0]


def test_watcher_ends_with_the_run():
    from src.windows import watch_emergency_stop

    finished = threading.Event()
    finished.set()
    thread = watch_emergency_stop(threading.Event(), finished)
    thread.join(timeout=2)
    assert not thread.is_alive()


def test_stop_while_waiting_for_focus():
    from src.agent import Stopped
    from src.windows import Actuator

    stop = threading.Event()
    window = type("W", (), {"user32": None, "kernel32": None, "is_foreground": lambda self: False,
                            "foreground_name": lambda self: "otro.exe", "flash": lambda self: None})()
    threading.Timer(0.2, stop.set).start()
    started = time.monotonic()
    with pytest.raises(Stopped):
        Actuator(window, stop, log=lambda _: None, focus_wait=10).wait_ready()
    assert time.monotonic() - started < 3
