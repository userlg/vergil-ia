"""Simulación en vivo por lotes, con la demo y la IA falsas."""
import threading

import pytest

from src import runner, virtual, windows
from src.agent import Agent, Aborted, Result, Stopped
from src.models import Plan, Step, Verdict


class Live:
    def __init__(self, stop, command=None):
        self.title, self.released, self.terminated = "demo", False, False

    def release(self):
        self.released = True

    def terminate(self):
        self.terminated = True


@pytest.fixture
def batch(monkeypatch):
    monkeypatch.setattr(virtual, "LiveDemo", Live)
    monkeypatch.setattr(windows, "watch_emergency_stop", lambda stop, finished, log: None)

    def run(results, count, stop=None):
        lines, asked = [], []

        def fake(**options):
            asked.append(options["request_id"])
            options["log"]("Resultado: ruido interno")
            return Result(status=results(options["request_id"], options["stop"])), None

        monkeypatch.setattr(runner, "run_demo", fake)
        done = runner.run_batch(count, stop=stop, log=lines.append)
        return done, asked, lines

    yield run
    runner.close_demo_windows()


def test_a_batch_of_a_hundred_counts_the_correct_ones(batch):
    done, asked, lines = batch(lambda n, stop: "failed" if n == 40 else "ok", 500)
    assert done == (99, 100) and asked == list(range(1, 101))
    assert lines[-1] == "Resultado: failed. 99 de 100 solicitudes correctas" and "ruido" not in str(lines)


def test_three_failures_in_a_row_stop_the_batch(batch):
    done, asked, lines = batch(lambda n, stop: "failed", 20)
    assert done == (0, 20) and asked == [1, 2, 3] and any("Tres fallos" in line for line in lines)


def test_the_emergency_stop_ends_the_batch(batch):
    def stop_at_two(n, stop):
        if n == 2:
            stop.set()
            return "stopped"
        return "ok"

    done, asked, lines = batch(stop_at_two, 5)
    assert done == (1, 5) and asked == [1, 2] and lines[-1].startswith("Resultado: stopped")


@pytest.mark.parametrize("touched, ok", [("Nombre del cliente", True), ("Teléfono", False)])
def test_live_hands_check_the_aim_without_asking_the_model(touched, ok):
    class Brain:
        verified = 0

        def plan(self, *args):
            return Plan(steps=[Step(action="fill", label="Nombre del cliente", value="Ana", box_2d=[1, 1, 2, 2])])

        def verify(self, image, condition):
            Brain.verified += 1
            return Verdict(ok=True, reason="sí")

    class Screen:
        def capture(self):
            return None

        def rect(self):
            return 0, 0, 800, 600

    class Hands:
        def wait_ready(self):
            pass

        def fill(self, x, y, value):
            return {"ok": True, "control": touched, "motivo": "escrito"}

    result = Agent(Brain(), Screen(), Hands(), threading.Event(), log=lambda t: None, settle=0).run("objetivo")
    assert (result.steps[0]["verdict"] == "correcto") is ok and Brain.verified == 0
    if not ok:
        assert "en lugar de" in result.steps[0]["reason"]


def test_the_channel_to_the_demo_reports_stop_silence_and_closure(monkeypatch):
    import sys

    echo = [sys.executable, "-c", "import sys\nfor line in sys.stdin: print('{\"ok\": true}', flush=True)"]
    live = virtual.LiveDemo(threading.Event(), command=echo)
    live.load(1, "r.json", False)
    assert live.fill(1, 2, "ñ")["ok"] and live.click(1, 2)["ok"]
    live.wait_ready()
    live.release()
    live.terminate()
    live.process.wait(5)
    live.release()  # ya cerrada: no falla
    with pytest.raises(Aborted, match="cerró"):
        live.click(1, 2)

    mute = [sys.executable, "-c", "import time; time.sleep(20)"]
    monkeypatch.setattr(virtual, "TIMEOUT", 0.2)
    live = virtual.LiveDemo(threading.Event(), command=mute)
    with pytest.raises(Aborted, match="no responde"):
        live.click(1, 2)
    live.stop.set()
    with pytest.raises(Stopped):
        live.click(1, 2)
    live.release()
    live.terminate()
