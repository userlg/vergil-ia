"""Dobles de prueba: ni API, ni ratón, ni teclado."""
import threading

from PIL import Image

from src.agent import Agent
from src.models import Plan, Step, Verdict


def step(action, label, x, y, **kwargs):
    return Step(action=action, label=label, box_2d=[y, x, y, x], **kwargs)


def fill(label, value="v", x=500, y=500):
    return step("fill", label, x, y, value=value)


class FakeBrain:
    def __init__(self, plans, verdicts=None):
        self.plans, self.verdicts = list(plans), list(verdicts or [])
        self.plan_calls, self.verified = [], []

    def plan(self, goal, image, done, hint, failure):
        self.plan_calls.append({"done": list(done), "hint": hint, "failure": failure})
        return Plan(steps=self.plans.pop(0))

    def verify(self, image, expectation):
        self.verified.append(expectation)
        ok = self.verdicts.pop(0) if self.verdicts else True
        return Verdict(ok=ok, reason="visto" if ok else "no se ve")


class FakeScreen:
    def rect(self):
        return 100, 200, 1000, 500

    def capture(self):
        return Image.new("RGB", (1000, 500), "white")


class FakeActuator:
    def __init__(self):
        self.actions = []

    def wait_ready(self):
        pass

    def click(self, x, y):
        self.actions.append(("click", x, y))

    def fill(self, x, y, text):
        self.actions.append(("fill", x, y, text))


def make_agent(brain, actuator=None, stop=None, **kwargs):
    actuator = actuator or FakeActuator()
    agent = Agent(brain, FakeScreen(), actuator, stop or threading.Event(), log=lambda _: None,
                  settle=0, **kwargs)
    return agent, actuator
