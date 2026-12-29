"""Ejecución completa (runner), línea de órdenes, medición y motores, con Windows y modelo falsos."""
import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

import main
import src.engines
from src import memory, runner
from src.demo_data import FIELDS, REQUESTS
from src.models import Plan, Step, Verdict
from tests.fakes import FakeScreen


class Brain:
    model = verify_model = "falso"
    calls = 3

    def __init__(self, box=None):
        self.box = box or [500, 500, 500, 500]

    def plan(self, *args):
        return Plan(steps=[Step(action="click", label="Guardar solicitud", box_2d=self.box)])

    def verify(self, image, expectation):
        return Verdict(ok=True, reason="visto")


class Process:
    def __init__(self, command, cwd=None):
        self.output = Path(command[command.index("--salida") + 1])
        self.ended = False
        Process.last = self

    def terminate(self):
        self.ended = True


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Sin procesos, ventanas, ratón ni memoria reales. `record` es lo que «guarda» la app."""
    from src import windows

    state = {"record": REQUESTS[1]["esperado"], "learned": [], "focused": 0}

    class Window(FakeScreen):
        def __init__(self, title):
            pass

        def focus(self):
            state["focused"] += 1

    class Actuator:
        def __init__(self, window, stop, log, focus_wait):
            state["focus_wait"] = focus_wait

        def wait_ready(self):
            pass

        def click(self, x, y):
            if state["record"] is not None:
                Process.last.output.write_text(json.dumps(state["record"]), encoding="utf-8")

    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner.subprocess, "Popen", Process)
    monkeypatch.setattr(windows, "Window", Window)
    monkeypatch.setattr(windows, "Actuator", Actuator)
    monkeypatch.setattr(windows, "watch_emergency_stop", lambda *a: None)
    monkeypatch.setattr(src.engines, "create_brain", lambda engine: Brain())
    monkeypatch.setattr(memory, "load", lambda: ["Nombre del cliente"])
    monkeypatch.setattr(memory, "save", lambda steps: state["learned"].extend(steps))
    return state


def evidence(run_dir):
    return json.loads((run_dir / "evidencia.json").read_text(encoding="utf-8"))


def test_real_run_is_checked_against_the_saved_record_and_learned(world):
    result, run_dir = runner.run_demo(real=True, log=lambda _: None)
    data = evidence(run_dir)
    assert result.status == "ok" and data["modo"] == "real" and data["comprobacion_final"] == []
    assert world["learned"] and world["focused"] == 1 and world["focus_wait"] == 30
    assert Process.last.ended
    assert "el registro guardado es correcto" in (run_dir / "ejecucion.log").read_text(encoding="utf-8")


def test_a_wrong_record_fails_even_if_the_model_says_yes(world):
    world["record"] = dict(REQUESTS[1]["esperado"], superficie="60")
    result, run_dir = runner.run_demo(real=True, log=lambda _: None)
    assert result.status == "failed" and "superficie" in result.detail and not world["learned"]
    assert "| ERROR     | registro" in (run_dir / "ejecucion.log").read_text(encoding="utf-8")


def test_simulation_marks_the_capture_and_can_keep_the_window(world):
    result, run_dir = runner.run_demo(log=lambda _: None, keep_window=True, surprise=True)
    assert result.status == "dry_run" and (run_dir / "simulacion.png").exists()
    assert world["focused"] == 0 and not Process.last.ended
    runner.close_demo_windows()
    assert Process.last.ended


@pytest.mark.parametrize("arguments, expected", [([], False), (["--real", "--solicitud", "2", "--imprevisto"], True)])
def test_cli_passes_the_options(monkeypatch, arguments, expected):
    from src.agent import Result

    seen = {}

    def fake_run(**options):
        seen.update(options)
        return Result(status="ok" if options["real"] else "dry_run"), Path(".")

    monkeypatch.setattr(runner, "run_demo", fake_run)
    monkeypatch.setattr(sys, "argv", ["main.py", "--cli", *arguments])
    assert main.main() == 0
    assert seen["real"] is expected and seen["surprise"] is expected


def test_cli_returns_error_code_and_opens_the_panel_by_default(monkeypatch):
    from src.agent import Result
    from src import measure, panel

    opened = []
    monkeypatch.setattr(runner, "run_demo", lambda **o: (Result(status="failed"), Path(".")))
    monkeypatch.setattr(panel, "Panel", lambda engine: type("P", (), {"mainloop": lambda s: opened.append(engine)})())
    monkeypatch.setattr(measure, "measure", lambda engine: opened.append(f"medir {engine}"))
    for argv, code in ((["--cli"], 1), ([], 0), (["--medir", "--motor", "ollama"], 0)):
        monkeypatch.setattr(sys, "argv", ["main.py", *argv])
        assert main.main() == code
    assert opened == ["gemini", "medir ollama"]


def test_engines_build_the_right_brain():
    assert type(src.engines.create_brain("ollama")).__name__ == "OllamaBrain"
    with pytest.raises(ValueError):
        src.engines.create_brain("otro")


def test_ollama_sends_to_the_local_server(monkeypatch):
    from src import ollama_brain

    sent = {}

    def fake_open(request, timeout):
        sent.update(url=request.full_url, timeout=timeout)
        return io.BytesIO(b'{"message": {"content": "{}"}}')

    monkeypatch.setattr(ollama_brain.urllib.request, "urlopen", fake_open)
    assert ollama_brain.post({"model": "m"})["message"]["content"] == "{}"
    assert sent["url"].startswith("http://127.0.0.1") and sent["timeout"] > 0


def test_ollama_reports_server_down_stop_and_bad_answers():
    from src.agent import Stopped
    from src.ollama_brain import OllamaBrain

    def down(body):
        raise ConnectionRefusedError("apagado")

    brain = OllamaBrain(send=down)
    with pytest.raises(RuntimeError, match="Ollama no responde"):
        brain.verify(FakeScreen().capture(), "algo")
    brain = OllamaBrain(send=lambda body: {"message": {"content": ""}})
    details = []
    brain.detail = details.append
    with pytest.raises(ValueError):
        brain.verify(FakeScreen().capture(), "algo")
    assert brain.calls == 3 and len(details) == 3
    brain.stop.set()
    with pytest.raises(Stopped):
        brain.verify(FakeScreen().capture(), "algo")


class Measured:
    model = "falso"

    def __init__(self, fail=False):
        self.fail = fail

    def plan(self, *args):
        if self.fail:
            raise TimeoutError("sin respuesta")
        labels = [label for _, label in FIELDS] + ["Guardar solicitud"]
        return Plan(steps=[Step(action="click", label=label, box_2d=[0, 0, 1000, 1000]) for label in labels])

    def verify(self, image, condition):
        return Verdict(ok=True, reason="sí")


@pytest.mark.parametrize("fail", [False, True])
def test_measure_writes_aim_checks_and_errors(tmp_path, monkeypatch, fail):
    from src import measure, windows

    class Window:
        def __init__(self, title):
            pass

        def capture(self):
            return Image.new("RGB", (800, 600), "white")

    monkeypatch.setattr(measure, "ROOT", tmp_path)
    monkeypatch.setattr(measure, "create_brain", lambda engine: Measured(fail))
    monkeypatch.setattr(windows, "Window", Window)
    messages = []
    data = json.loads(measure.measure("gemini", 1, messages.append).read_text(encoding="utf-8"))
    assert len(data["punteria"]) == 8 and len(data["verificacion"]) == 6
    assert data["errores"] == (1 if fail else 0)
    assert any("puntería" in m for m in messages)


def test_measure_records_a_missing_window(tmp_path, monkeypatch):
    from src import measure, windows
    from src.agent import Aborted

    def missing(title):
        raise Aborted("no se encontró la ventana")

    monkeypatch.setattr(measure, "ROOT", tmp_path)
    monkeypatch.setattr(measure, "create_brain", lambda engine: Measured())
    monkeypatch.setattr(windows, "Window", missing)
    data = json.loads(measure.measure("gemini", 1, lambda _: None).read_text(encoding="utf-8"))
    assert data["errores"] == 1 and data["punteria"] == []
