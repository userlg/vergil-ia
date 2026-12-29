"""El actuador real con la API de Windows sustituida: comprueba que no envía nada cuando no debe."""
import sys
import threading

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")


class Recorder:
    def __init__(self):
        self.sent = []

    def __getattr__(self, name):
        return lambda *args: self.sent.append(name)


class FakeWindow:
    def __init__(self, foreground=True, owns=True):
        self.user32, self.kernel32 = Recorder(), Recorder()
        self._foreground, self._owns = foreground, owns

    def is_foreground(self):
        return self._foreground

    def owns_point(self, x, y):
        return self._owns


@pytest.mark.parametrize("options", [{"foreground": False}, {"owns": False}])
def test_no_input_outside_the_demo_window(options):
    from src.agent import Aborted
    from src.windows import Actuator

    window = FakeWindow(**options)
    with pytest.raises(Aborted):
        Actuator(window, threading.Event()).click(10, 10)
    assert window.user32.sent == []


def test_no_input_after_emergency_stop():
    from src.agent import Stopped
    from src.windows import Actuator

    stop, window = threading.Event(), FakeWindow()
    stop.set()
    with pytest.raises(Stopped):
        Actuator(window, stop).click(10, 10)
    assert window.user32.sent == []


class Screen(Recorder):
    """user32 falso con una pantalla de 1920x1080."""

    def SendInput(self, *args):
        self.sent.append("SendInput")
        return 3

    def GetSystemMetrics(self, index):
        return {76: 0, 77: 0, 78: 1920, 79: 1080}[index]


class LateWindow(FakeWindow):
    """Recupera el foco después de `after` consultas, como si la persona volviera a hacer clic."""

    def __init__(self, after):
        super().__init__()
        self.user32, self.checks, self.after = Screen(), 0, after

    def is_foreground(self):
        self.checks += 1
        return self.checks > self.after

    def flash(self):
        pass

    def caret_y(self):
        return 10

    def foreground_name(self):
        return "otro.exe"


def test_waits_for_the_person_to_give_focus_back():
    from src.windows import Actuator

    window, messages = LateWindow(after=3), []
    actuator = Actuator(window, threading.Event(), log=messages.append, focus_wait=5)
    actuator.wait_ready()
    actuator.click(10, 10)
    assert window.user32.sent == ["SetCursorPos", "SendInput"]
    assert "otro.exe" in messages[0]


def test_gives_up_without_input_if_focus_never_returns():
    from src.agent import Aborted
    from src.windows import Actuator

    window = LateWindow(after=10**9)
    with pytest.raises(Aborted):
        actuator = Actuator(window, threading.Event(), log=lambda _: None, focus_wait=0.3)
        actuator.wait_ready()
        actuator.click(10, 10)
    assert window.user32.sent == []


def test_never_pastes_when_the_caret_stays_in_another_field():
    from src.agent import Aborted
    from src.windows import Actuator

    window = LateWindow(after=0)  # el cursor de texto se queda arriba (y=10)
    with pytest.raises(Aborted):
        Actuator(window, threading.Event()).fill(10, 200, "600 000 000")
    assert window.user32.sent.count("SendInput") == 2  # dos intentos de clic
    assert "keybd_event" not in window.user32.sent and "SetClipboardData" not in window.user32.sent
