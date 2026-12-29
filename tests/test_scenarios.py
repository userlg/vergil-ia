"""Las pruebas manuales, automatizadas sobre la app real: sin ratón, teclado, red ni clave.

El «modelo» es un guion y el «actuador» aplica cada acción a los widgets de la propia app.
"""
import json
import threading

import pytest

from src.agent import Aborted, Agent
from src.demo_data import FIELDS, REQUESTS, check_record
from src.models import Plan, Step, Verdict
from tests.fakes import FakeScreen


def pos(index):
    """Cada control tiene una posición propia: así el actuador sabe cuál se ha pulsado."""
    return [index * 100 + 50] * 4


LABELS = [label for _, label in FIELDS]
CONTROLS = LABELS + ["Guardar solicitud", "Cerrar aviso"]


def step(action, label, value=""):
    y = pos(CONTROLS.index(label))[0]
    return Step(action=action, label=label, value=value, box_2d=[y, 500, y, 500])


class ScriptedBrain:
    """Planifica mirando la app, como haría el modelo con la captura."""

    def __init__(self, app, request_id):
        self.app, self.expected, self.failures = app, REQUESTS[request_id]["esperado"], []

    def plan(self, goal, image, done, hint, failure):
        self.failures.append(failure)
        if self.app.popup:
            return Plan(steps=[step("click", "Cerrar aviso")])
        missing = [step("fill", label, self.expected[key]) for key, label in FIELDS
                   if self.app.entries[key].get() != self.expected[key]]
        return Plan(steps=missing + [step("click", "Guardar solicitud")])

    def verify(self, image, condition):
        ok = not self.app.popup
        if "contiene exactamente" in condition:
            key = next(k for k, label in FIELDS if f"«{label}»" in condition)
            ok = ok and self.app.entries[key].get() == self.expected[key]
        elif "guardada" in condition:
            ok = self.app.status.cget("text") != ""
        return Verdict(ok=ok, reason="cumplido" if ok else "no se cumple")


class WidgetActuator:
    def __init__(self, app, after_action=lambda n: None):
        self.app, self.count, self.after_action = app, 0, after_action

    def wait_ready(self):
        pass

    def _label(self, y):
        y_norm = round((y - 200) * 1000 / 500)
        return CONTROLS[(y_norm - 50) // 100]

    def fill(self, x, y, text):
        label = self._label(y)
        if not self.app.popup:  # un aviso encima impide escribir
            key = next(k for k, name in FIELDS if name == label)
            entry = self.app.entries[key]
            entry.delete(0, "end")
            entry.insert(0, text)
            if key == "tipo":
                self.app._maybe_surprise()
                self.app.after(80, self.app.quit)
                self.app.mainloop()
        self._done()

    def click(self, x, y):
        if self._label(y) == "Cerrar aviso":
            self.app.close_popup()
        else:
            self.app.save()
        self._done()

    def _done(self):
        self.count += 1
        self.after_action(self.count)


@pytest.fixture
def app(tmp_path):
    from src.demo_app import DemoApp

    window = DemoApp(1, tmp_path / "solicitud.json", "escenario")
    window.withdraw()
    yield window
    window.destroy()


def run(app, request_id=1, stop=None, actuator=None):
    brain, events = ScriptedBrain(app, request_id), []
    agent = Agent(brain, FakeScreen(), actuator or WidgetActuator(app), stop or threading.Event(),
                  log=lambda _: None, settle=0, done_when="La solicitud quedó guardada.",
                  event=lambda *e: events.append(e))
    return agent.run("registrar"), brain, events


def saved(app):
    return json.loads(app.output.read_text(encoding="utf-8"))


@pytest.mark.parametrize("request_id", [1, 2])
def test_both_requests_end_saved_and_correct(app, request_id):
    result, _, _ = run(app, request_id)
    assert result.status == "ok" and result.replans == 0
    assert check_record(saved(app), request_id) == []


def test_surprise_popup_is_closed_after_replanning(app):
    app.surprise_pending = True
    result, brain, events = run(app)
    assert result.status == "ok" and result.replans >= 1
    assert any("Cerrar aviso" in s["label"] for s in result.steps)
    assert ("AVISO", "replan") in [(state, stage) for state, stage, _ in events]
    assert check_record(saved(app), 1) == []


def test_escape_halfway_stops_writing_and_saves_nothing(app):
    stop = threading.Event()
    actuator = WidgetActuator(app, after_action=lambda n: stop.set() if n == 3 else None)
    result, _, events = run(app, stop=stop, actuator=actuator)
    assert result.status == "stopped" and actuator.count == 3
    assert not app.output.exists()
    assert app.entries["tipo"].get() == ""
    assert any(state == "PARADO" for state, _, _ in events)
    assert [stage for state, stage, _ in events].count("sin hacer") == 5


def test_focus_lost_in_the_middle_of_a_step_ends_in_error(app):
    class LosesFocus(WidgetActuator):
        def fill(self, x, y, text):
            if self.count == 2:
                raise Aborted("la ventana de la demo perdió el foco: no se envía nada")
            super().fill(x, y, text)

    result, _, events = run(app, actuator=LosesFocus(app))
    assert result.status == "failed" and "perdió el foco" in result.detail
    assert ("ERROR", "paso 3") in [(state, stage) for state, stage, _ in events]
    assert not app.output.exists()
