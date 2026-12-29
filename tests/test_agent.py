import threading

import pytest

from src.models import Step, to_pixels
from tests.fakes import FakeActuator, FakeBrain, FakeScreen, fill, make_agent, step


def test_every_step_is_executed_and_verified():
    brain = FakeBrain([[fill("A", "uno"), step("click", "Guardar", 0, 0, expect="guardado")]])
    agent, actuator = make_agent(brain)
    result = agent.run("objetivo")
    assert result.status == "ok"
    assert actuator.actions == [("fill", 600, 450, "uno"), ("click", 100, 200)]
    assert len(brain.verified) == 2
    assert "«uno»" in brain.verified[0] and brain.verified[1] == "guardado"


def test_failed_verification_replans_from_what_is_left():
    brain = FakeBrain([[fill("A"), fill("B")], [step("click", "Cerrar", 1, 1), fill("B")]],
                      verdicts=[True, False, True, True])
    agent, actuator = make_agent(brain)
    result = agent.run("objetivo")
    assert result.status == "ok" and result.replans == 1
    assert len(brain.plan_calls) == 2
    assert "no se ve" in brain.plan_calls[1]["failure"]
    assert len(brain.plan_calls[1]["done"]) == 1
    assert [a[0] for a in actuator.actions] == ["fill", "fill", "click", "fill"]


def test_gives_up_after_max_replans():
    brain = FakeBrain([[fill("A")]] * 4, verdicts=[False] * 4)
    agent, actuator = make_agent(brain)
    result = agent.run("objetivo")
    assert result.status == "failed" and result.replans == 3
    assert len(actuator.actions) == 4


def test_an_incomplete_plan_is_not_reported_as_success():
    brain = FakeBrain([[fill("A")], [fill("B")]], verdicts=[True, False, True, True])
    agent, actuator = make_agent(brain, done_when="guardado")
    result = agent.run("objetivo")
    assert result.status == "ok" and result.replans == 0
    assert "aún no se cumple" in brain.plan_calls[1]["failure"]
    assert brain.verified[1] == brain.verified[-1] == "guardado"


def test_a_goal_that_never_happens_ends_in_failure():
    brain = FakeBrain([[fill("A")]] * 4, verdicts=[True, False] * 4)
    agent, _ = make_agent(brain, done_when="guardado")
    assert agent.run("objetivo").status == "failed"


def test_dry_run_sends_no_input_and_claims_no_success():
    brain = FakeBrain([[fill("A"), fill("B")]])
    agent, actuator = make_agent(brain)
    result = agent.run("objetivo", dry_run=True)
    assert result.status == "dry_run"
    assert actuator.actions == [] and brain.verified == []
    assert {s["verdict"] for s in result.steps} == {"no verificado"}


def test_stop_before_start_does_nothing():
    stop = threading.Event()
    stop.set()
    brain = FakeBrain([[fill("A")]])
    agent, actuator = make_agent(brain, stop=stop)
    assert agent.run("objetivo").status == "stopped"
    assert brain.plan_calls == [] and actuator.actions == []


def test_stop_during_execution_halts_the_next_step():
    stop = threading.Event()

    class StoppingActuator(FakeActuator):
        def fill(self, x, y, text):
            super().fill(x, y, text)
            stop.set()

    brain = FakeBrain([[fill("A"), fill("B")]])
    agent, actuator = make_agent(brain, actuator=StoppingActuator(), stop=stop)
    assert agent.run("objetivo").status == "stopped"
    assert len(actuator.actions) == 1 and brain.verified == []


def test_points_outside_the_window_are_never_clicked():
    brain = FakeBrain([[fill("A", x=1500)], [fill("A")]])
    agent, actuator = make_agent(brain)
    result = agent.run("objetivo")
    assert result.status == "ok" and result.replans == 1
    assert len(actuator.actions) == 1


def test_model_error_is_reported_not_swallowed():
    class Broken(FakeBrain):
        def plan(self, *args):
            raise TimeoutError("sin respuesta")

    agent, _ = make_agent(Broken([]))
    result = agent.run("objetivo")
    assert result.status == "failed" and "sin respuesta" in result.detail


@pytest.mark.parametrize("x,y", [(-1, 0), (0, 1001)])
def test_to_pixels_rejects_out_of_range(x, y):
    with pytest.raises(ValueError):
        to_pixels(x, y, (0, 0, 100, 100))


def test_the_click_goes_to_the_center_of_the_box():
    assert Step(action="click", label="A", box_2d=[100, 200, 300, 600]).center == (400, 200)


def test_to_pixels_stays_inside_the_window():
    assert to_pixels(1000, 1000, (10, 20, 300, 200)) == (309, 219)


def test_coordinates_are_computed_after_waiting_for_focus():
    events = []

    class Screen(FakeScreen):
        def rect(self):
            events.append("rect")
            return super().rect()

    class Waiting(FakeActuator):
        def wait_ready(self):
            events.append("wait")

    agent, _ = make_agent(FakeBrain([[fill("Nombre", "Ana")]]), actuator=Waiting())
    agent.screen = Screen()
    agent.run("objetivo")
    assert events.index("wait") < events.index("rect")
