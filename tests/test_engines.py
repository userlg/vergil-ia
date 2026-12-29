import json

import pytest

from src.engines import create_brain
from src.measure import point_inside, summarize
from src.ollama_brain import OllamaBrain
from tests.fakes import FakeScreen


def reply(data):
    return {"message": {"content": json.dumps(data)}}


def test_ollama_uses_the_same_contract_as_gemini():
    sent = []
    answers = [reply({"steps": [{"action": "fill", "label": "Nombre", "value": "Ana"}]}),
               reply({"boxes": [{"label": "Nombre", "box_2d": [1, 2, 3, 4]}]})]
    brain = OllamaBrain(model="local", send=lambda body: sent.append(body) or answers.pop(0))
    step = brain.plan("objetivo", FakeScreen().capture(), [], [], "").steps[0]
    assert (step.value, step.box_2d, brain.calls) == ("Ana", [1, 2, 3, 4], 2)
    assert sent[0]["model"] == "local" and sent[0]["messages"][0]["images"] and "properties" in sent[0]["format"]


def test_ollama_not_running_is_said_clearly():
    def down(body):
        raise ConnectionRefusedError("rechazada")

    with pytest.raises(RuntimeError, match="Ollama no responde"):
        OllamaBrain(send=down).verify(FakeScreen().capture(), "algo")


def test_invalid_local_answers_are_retried():
    answers = [{"message": {"content": "no es JSON"}}, reply({"ok": True, "reason": "bien"})]
    brain = OllamaBrain(send=lambda body: answers.pop(0))
    assert brain.verify(FakeScreen().capture(), "algo").ok and brain.calls == 2


def test_engine_selection():
    assert isinstance(create_brain("ollama"), OllamaBrain)
    with pytest.raises(ValueError):
        create_brain("otro")


def test_measurement_scoring():
    assert point_inside(5, 5, (0, 0, 10, 10)) and not point_inside(5, 11, (0, 0, 10, 10))
    text = summarize({"motor": "x", "modelo": "m", "punteria": [True, False], "verificacion": [True],
                      "segundos": [1.0, 3.0], "errores": 0})
    assert "puntería 1/2" in text and "2.0 s" in text
