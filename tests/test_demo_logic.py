import json

import pytest

from src import memory
from src.brain import GeminiBrain, build_plan_prompt
from src.demo_data import REQUESTS, check_record
from src.runner import annotate, final_check
from tests.fakes import FakeScreen


def test_final_check_accepts_harmless_formatting_differences():
    record = dict(REQUESTS[1]["esperado"], telefono="600 000 000", tipo="Reforma del Baño",
                  direccion="Calle de Prueba 12, Villa Ficticia", presupuesto="4.500")
    assert check_record(record, 1) == []


def test_final_check_reports_wrong_values():
    record = dict(REQUESTS[1]["esperado"], superficie="60", direccion="Calle de Prueba 120")
    assert [e.split(":")[0] for e in check_record(record, 1)] == ["direccion", "superficie"]


def test_final_check_without_saved_file(tmp_path):
    assert final_check(tmp_path / "no.json", 1) == ["no se guardó ningún registro"]


def test_memory_stores_order_but_no_data(tmp_path):
    path = tmp_path / "procedure.json"
    memory.save([{"action": "click", "label": "Cerrar aviso", "verdict": "correcto"},
                 {"action": "fill", "label": "Nombre", "value": "Marta", "verdict": "correcto"},
                 {"action": "fill", "label": "Roto", "value": "", "verdict": "fallo"},
                 {"action": "click", "label": "Guardar", "verdict": "correcto"}], path)
    assert memory.load(path) == ["Nombre", "Guardar"]
    assert "Marta" not in path.read_text(encoding="utf-8")
    assert memory.load(tmp_path / "otro.json") == []


def test_prompt_never_contains_the_expected_answers():
    prompt = build_plan_prompt("guarda la solicitud {con llaves}", [], ["Nombre"], "")
    assert "{con llaves}" in prompt
    for value in REQUESTS[1]["esperado"].values():
        assert value not in prompt.split("Contexto (JSON):")[1]


def test_gemini_request_is_bounded_and_not_stored():
    sent = {}

    class Interactions:
        def create(self, **kwargs):
            sent.update(kwargs)
            return type("R", (), {"output_text": json.dumps({"ok": True, "reason": "bien"})})()

    brain = GeminiBrain(client=type("C", (), {"interactions": Interactions()})(), model="modelo")
    assert brain.verify(FakeScreen().capture(), "algo").ok
    assert sent["store"] is False and sent["timeout"] > 0 and brain.calls == 1
    assert sent["input"][1]["mime_type"] == "image/png"


def brain_answering(*answers):
    replies = [json.dumps(a) for a in answers]

    class Interactions:
        def create(self, **kwargs):
            return type("R", (), {"output_text": replies.pop(0)})()

    return GeminiBrain(client=type("C", (), {"interactions": Interactions()})(), model="modelo")


def test_plan_joins_actions_with_their_boxes():
    brain = brain_answering({"steps": [{"action": "fill", "label": "Nombre", "value": "Ana"}]},
                            {"boxes": [{"label": "Nombre", "box_2d": [1, 2, 3, 4]}]})
    step = brain.plan("objetivo", FakeScreen().capture(), [], [], "").steps[0]
    assert (step.value, step.box_2d, brain.calls) == ("Ana", [1, 2, 3, 4], 2)


def test_hidden_controls_are_left_for_the_next_plan():
    brain = brain_answering({"steps": [{"action": "click", "label": "Cerrar"}, {"action": "fill", "label": "B"}]},
                            {"boxes": [{"label": "Cerrar", "box_2d": [1, 1, 2, 2]}]})
    assert [s.label for s in brain.plan("o", FakeScreen().capture(), [], [], "").steps] == ["Cerrar"]


def test_plan_is_rejected_if_a_control_is_not_located():
    brain = brain_answering({"steps": [{"action": "click", "label": "A"}]}, {"boxes": []})
    with pytest.raises(ValueError):
        brain.plan("objetivo", FakeScreen().capture(), [], [], "")


def test_missing_key_is_said_clearly(monkeypatch):
    monkeypatch.setattr("src.brain.load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        GeminiBrain()


def test_annotation_does_not_modify_the_capture():
    image = FakeScreen().capture()
    marked = annotate(image, [{"n": 1, "box_2d": [400, 400, 600, 600]}])
    assert marked.getbbox() and image.getpixel((500, 250)) == (255, 255, 255)
    assert marked.getpixel((500, 250)) != (255, 255, 255)


def test_slow_or_invalid_answers_are_retried(monkeypatch):
    monkeypatch.setattr("src.brain.RETRY_PAUSE", 0)
    replies = [TimeoutError("lento"), "esto no es JSON", json.dumps({"ok": True, "reason": "bien"})]

    class Interactions:
        def create(self, **kwargs):
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return type("R", (), {"output_text": reply})()

    brain = GeminiBrain(client=type("C", (), {"interactions": Interactions()})(), model="modelo")
    assert brain.verify(FakeScreen().capture(), "algo").ok and brain.calls == 3


def test_emergency_stop_cancels_the_retries():
    from src.agent import Stopped

    brain = brain_answering()
    brain.stop.set()
    with pytest.raises(Stopped):
        brain.verify(FakeScreen().capture(), "algo")
    assert brain.calls == 0


def test_verification_uses_its_own_model():
    used = []

    class Interactions:
        def create(self, **kwargs):
            used.append(kwargs["model"])
            return type("R", (), {"output_text": json.dumps({"ok": True, "reason": "bien"})})()

    brain = GeminiBrain(client=type("C", (), {"interactions": Interactions()})(), model="planificador")
    brain.verify_model = "verificador"
    brain.verify(FakeScreen().capture(), "algo")
    assert used == ["verificador"]


def test_the_wait_requested_by_the_api_is_respected():
    from src import brain

    assert brain.retry_delay(Exception("429 Please retry in 20s or upgrade")) == 21
    assert brain.retry_delay(Exception("otra cosa")) == brain.RETRY_PAUSE


def test_requests_wait_when_the_minute_quota_is_full(monkeypatch):
    monkeypatch.setattr("src.brain.REQUESTS_PER_MINUTE", 2)
    brain, waits = brain_answering(), []
    brain._pause = waits.append
    for _ in range(3):
        brain._respect_quota("cuota-de-prueba")
    assert len(waits) == 1 and 55 < waits[0] <= 61


def test_the_other_model_answers_when_one_is_down(monkeypatch):
    monkeypatch.setattr("src.brain.RETRY_PAUSE", 0)
    used = []

    class Interactions:
        def create(self, **kwargs):
            used.append(kwargs["model"])
            if kwargs["model"] == "verificador":
                raise RuntimeError("503 high demand")
            return type("R", (), {"output_text": json.dumps({"ok": True, "reason": "bien"})})()

    brain = GeminiBrain(client=type("C", (), {"interactions": Interactions()})(), model="planificador")
    brain.verify_model = "verificador"
    assert brain.verify(FakeScreen().capture(), "algo").ok
    assert used == ["verificador", "planificador"]
    used.clear()
    assert brain.verify(FakeScreen().capture(), "otra").ok
    assert used == ["planificador"]  # la siguiente ya no insiste en el que falló
    monkeypatch.setattr("src.brain.COOLDOWN_SECONDS", 0)
    used.clear()
    brain.verify(FakeScreen().capture(), "más tarde")
    assert used[0] == "verificador"  # pasado el plazo, vuelve a probarlo


def test_panel_state_from_log_lines():
    from src.panel import STATES, final_state
    assert final_state("Resultado: ok. todos los pasos verificados") == "ok"
    assert final_state("Resultado: failed. algo") == "error" and final_state("Error: sin clave") == "error"
    assert final_state("Paso 1: fill «Nombre»") is None
    assert all(final_state(f"Resultado: {s}.") in STATES for s in ("ok", "dry_run", "failed", "stopped"))
