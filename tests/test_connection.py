"""Botón «Probar conexión»: sin red ni clave."""
import json

import pytest

from src import panel as panel_module
from src.brain import GeminiBrain


@pytest.fixture
def panel(monkeypatch):
    class Now:
        def __init__(self, target, daemon=None):
            self.start = target

    window = panel_module.Panel()
    window.withdraw()
    monkeypatch.setattr(panel_module.threading, "Thread", Now)
    monkeypatch.setattr(window, "after", lambda ms, function: function())
    yield window
    window.destroy()


def states(panel):
    return [widget.cget("state") for widget in [panel.start_button, *panel.blockable]]


def test_a_failed_test_disables_everything_except_engine_and_retry(panel, monkeypatch):
    monkeypatch.setattr(panel_module, "test_gemini", lambda: (False, "Error: sin conexión con Gemini. 503"))
    panel.check_gemini()
    assert set(states(panel)) == {"disabled"} and panel.test_button.cget("state") == "normal"
    assert "Sin conexión" in panel.status.cget("text") and "503" in panel.log_box.get("1.0", "end")

    panel.engine.set(panel_module.ENGINES["ollama"])  # el motor local no depende de Gemini
    panel._choose_engine()
    assert set(states(panel)) == {"normal"} and "Preparado" in panel.status.cget("text")
    assert panel.test_button.cget("state") == "disabled"  # no hay nada que probar de Gemini

    panel.engine.set(panel_module.ENGINES["gemini"])
    panel._choose_engine()
    assert set(states(panel)) == {"disabled"} and "Sin conexión" in panel.status.cget("text")


def test_a_later_success_enables_them_again(panel, monkeypatch):
    answers = [(False, "Error: x"), (True, "Conexión con Gemini correcta ✔")]
    monkeypatch.setattr(panel_module, "test_gemini", lambda: answers.pop(0))
    panel.check_gemini()
    panel.check_gemini()
    assert set(states(panel)) == {"normal"} and "responde" in panel.status.cget("text")


def brain_with(reply):
    class Interactions:
        def create(self, **kwargs):
            if isinstance(reply, Exception):
                raise reply
            return type("R", (), {"output_text": reply})()

    return GeminiBrain(client=type("C", (), {"interactions": Interactions()})(), model="modelo")


def test_any_valid_answer_means_connected_and_it_is_logged(tmp_path, monkeypatch):
    monkeypatch.setattr(panel_module, "ROOT", tmp_path)
    monkeypatch.setattr(panel_module, "GeminiBrain", lambda: brain_with(json.dumps({"ok": False, "reason": "no"})))
    assert panel_module.test_gemini()[0] is True
    assert "ÉXITO" in (tmp_path / "runs" / "vergil.log").read_text(encoding="utf-8")


def test_failure_explains_why_without_showing_the_key(tmp_path, monkeypatch):
    monkeypatch.setattr("src.brain.RETRY_PAUSE", 0)
    monkeypatch.setenv("GEMINI_API_KEY", "clave-secreta")
    monkeypatch.setattr(panel_module, "ROOT", tmp_path)
    monkeypatch.setattr(panel_module, "GeminiBrain",
                        lambda: brain_with(RuntimeError("401 clave-secreta no válida")))
    ok, message = panel_module.test_gemini()
    assert not ok and "401" in message and "clave-secreta" not in message
