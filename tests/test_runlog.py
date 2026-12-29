"""El registro de depuración: estados, fecha y escenarios de fallo. Sin ratón, red ni clave."""
import re

from src.runlog import OK, RunLog
from tests.fakes import FakeBrain, fill, make_agent


def record_run(brain, **kwargs):
    events = []
    agent, _ = make_agent(brain, event=lambda *entry: events.append(entry), **kwargs)
    result = agent.run("objetivo")
    return result, events


def states(events, stage):
    return [state for state, where, _ in events if where == stage]


def test_each_step_goes_from_pending_to_success():
    result, events = record_run(FakeBrain([[fill("Nombre", "Ana")]]))
    assert result.status == "ok"
    assert states(events, "plan") == ["PENDIENTE", "ÉXITO"]
    assert states(events, "paso 1") == ["PENDIENTE", "ÉXITO"]


def test_failed_verification_is_an_error_followed_by_a_replan():
    _, events = record_run(FakeBrain([[fill("Nombre", "Ana")], [fill("Nombre", "Ana")]], [False, True]))
    assert states(events, "paso 1") == ["PENDIENTE", "ERROR"]
    assert states(events, "replan") == ["AVISO"]
    assert states(events, "paso 2") == ["PENDIENTE", "ÉXITO"]


def test_model_crash_keeps_traceback_and_lists_steps_not_done():
    class Broken(FakeBrain):
        def verify(self, image, expectation):
            raise TimeoutError("el modelo no responde")

    result, events = record_run(Broken([[fill("Nombre", "Ana"), fill("Teléfono", "600")]]))
    assert result.status == "failed"
    error = next(message for state, stage, message in events if state == "ERROR" and stage == "paso 1")
    assert "TimeoutError: el modelo no responde" in error and "Traceback" in error
    assert [m for s, stage, m in events if stage == "sin hacer"] == ["fill «Teléfono»: no se llegó a ejecutar"]


def test_lines_have_date_and_state_and_never_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "clave-secreta-123")
    path = tmp_path / "ejecucion.log"
    RunLog("run1", path).write(OK, "plan", "usé clave-secreta-123 y AIza" + "x" * 30 + "\nsegunda línea")
    text = path.read_text(encoding="utf-8")
    assert re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} \| run1 \| ÉXITO +\| plan +\| ", text)
    assert "clave-secreta-123" not in text and "AIza" not in text
    assert "\n    segunda línea" in text


def test_missing_key_is_logged_instead_of_crashing(tmp_path, monkeypatch):
    import src.engines
    from src import runner

    def no_key(engine):
        raise RuntimeError("Falta GEMINI_API_KEY")

    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(src.engines, "create_brain", no_key)
    messages = []
    result, run_dir = runner.run_demo(log=messages.append)
    assert result.status == "failed"
    text = (run_dir / "ejecucion.log").read_text(encoding="utf-8")
    assert "| ERROR" in text and "Falta GEMINI_API_KEY" in text and "FIN" in text
    assert any(m.startswith("Resultado: failed") for m in messages)
    assert (tmp_path / "runs" / "vergil.log").exists()
