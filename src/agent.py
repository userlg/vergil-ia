"""Bucle planificar -> actuar -> verificar -> replanificar.

No depende de Windows ni de Gemini: recibe `brain`, `screen` y `actuator`, y en las pruebas son falsos.
"""
import threading
import time
import traceback
from dataclasses import dataclass, field

from src.models import Step, to_pixels
from src.runlog import ERROR, INFO, OK, PENDING, STOPPED, WARN


class Stopped(Exception):
    """Parada de emergencia."""


class Aborted(Exception):
    """No es seguro seguir (por ejemplo, la ventana perdió el foco)."""


@dataclass
class Result:
    status: str  # ok | dry_run | failed | stopped
    detail: str = ""
    steps: list[dict] = field(default_factory=list)
    replans: int = 0


class Agent:
    def __init__(self, brain, screen, actuator, stop: threading.Event, log=print,
                 max_replans: int = 3, max_steps: int = 25, settle: float = 0.4, on_capture=None,
                 done_when: str = "", event=lambda state, stage, message: None):
        self.brain, self.screen, self.actuator = brain, screen, actuator
        self.stop, self.log = stop, log
        self.max_replans, self.max_steps, self.settle = max_replans, max_steps, settle
        self.event = event
        self.stage, self.queue = "arranque", []
        self.done_when = done_when  # condición visible que demuestra que el objetivo está cumplido
        self.on_capture = on_capture or (lambda name, image: None)

    def run(self, goal: str, hint: list[str] | None = None, dry_run: bool = False) -> Result:
        result = Result(status="failed")
        try:
            self._run(goal, hint or [], dry_run, result)
        except Stopped:
            result.status, result.detail = "stopped", "parada de emergencia"
            self.event(STOPPED, self.stage, result.detail)
        except Aborted as exc:
            result.status, result.detail = "failed", str(exc)
            self.event(ERROR, self.stage, result.detail)
        except Exception as exc:  # fallo de red, cuota o respuesta no válida del modelo
            result.status, result.detail = "failed", f"{type(exc).__name__}: {exc}"
            self.event(ERROR, self.stage, f"{result.detail}\n{traceback.format_exc()}")
        if result.status != "dry_run":
            for step in self.queue:
                self.event(PENDING, "sin hacer", f"{step.action} «{step.label}»: no se llegó a ejecutar")
        self.log(f"Resultado: {result.status}. {result.detail}".strip())
        return result

    def _check_stop(self):
        if self.stop.is_set():
            raise Stopped

    def _capture(self, name: str):
        self._check_stop()
        image = self.screen.capture()
        self.on_capture(name, image)
        return image

    def _plan(self, goal, image, done, hint, failure) -> list[Step]:
        self.stage = "plan"
        self.log("Planificando…" if not failure else f"Replanificando: {failure}")
        self.event(PENDING, "plan", "pidiendo el plan al modelo" if not failure else f"replanificando: {failure}")
        started = time.monotonic()
        plan = self.brain.plan(goal, image, done, hint, failure)
        self._check_stop()
        if not plan.steps:
            raise Aborted("el modelo devolvió un plan vacío")
        self.event(OK, "plan", f"{len(plan.steps)} pasos en {time.monotonic() - started:.1f} s: "
                   + ", ".join(f"{s.action} «{s.label}»" for s in plan.steps))
        return list(plan.steps)

    def _run(self, goal, hint, dry_run, result):
        done: list[str] = []
        queue = self.queue = self._plan(goal, self._capture("inicio"), done, hint, "")
        number = 0
        continuations = 0
        while True:
            while queue:
                self._check_stop()
                number += 1
                if number > self.max_steps:
                    raise Aborted("demasiados pasos")
                step = queue.pop(0)
                text, ok, reason = self._do(step, number, dry_run, result)
                if ok is None:  # simulación
                    continue
                if ok:
                    done.append(text)
                    continue
                queue = self.queue = self._replan(goal, done, hint, f"{text}: {reason}", result)

            if dry_run:
                result.status, result.detail = "dry_run", "simulación: nada ejecutado ni verificado"
                return
            if not self.done_when:
                break
            self.stage = "objetivo"
            self.event(PENDING, "objetivo", "comprobando que el objetivo se ve cumplido")
            verdict = self.brain.verify(self._capture("final"), self.done_when)
            self._check_stop()
            self.event(OK if verdict.ok else ERROR, "objetivo", verdict.reason)
            self.log(f"Objetivo: {'✔' if verdict.ok else '✘'} {verdict.reason}")
            if verdict.ok:
                break
            # El plan se quedó corto (p. ej. solo cerraba un aviso): continuar no es un paso fallido.
            continuations += 1
            if continuations > self.max_replans:
                raise Aborted(f"el objetivo no se cumple: {verdict.reason}")
            queue = self.queue = self._plan(goal, self._capture(f"continuacion_{continuations}"), done, hint,
                               f"El objetivo aún no se cumple: {verdict.reason}")

        result.status, result.detail = "ok", "todos los pasos verificados"

    def _replan(self, goal, done, hint, failure, result) -> list[Step]:
        if result.replans >= self.max_replans:
            raise Aborted(f"sigue fallando tras {self.max_replans} replanificaciones. {failure}")
        result.replans += 1
        self.event(WARN, "replan", f"intento {result.replans} de {self.max_replans}")
        return self._plan(goal, self._capture(f"replan_{result.replans}"), done, hint, failure)

    def _do(self, step: Step, number: int, dry_run: bool, result: Result):
        """Ejecuta y verifica un paso. Devuelve (texto, ok, motivo); ok es None en simulación."""
        started = time.monotonic()
        record = {"n": number, "action": step.action, "label": step.label, "value": step.value,
                  "box_2d": step.box_2d}
        if step.action == "click":
            record["expect"] = step.expect
        result.steps.append(record)
        text = f"Paso {number}: {step.action} «{step.label}»" + (f" = «{step.value}»" if step.value else "")

        self.stage = f"paso {number}"
        self.event(PENDING, self.stage, text.split(": ", 1)[1])
        if not dry_run:
            self.actuator.wait_ready()  # puede esperar: las coordenadas se calculan después
        try:
            x, y = to_pixels(*step.center, self.screen.rect())
        except ValueError as exc:
            ok, reason = False, str(exc)
        else:
            if dry_run:
                record.update(verdict="no verificado", reason="simulación: no ejecutado")
                self.event(INFO, self.stage, f"simulado en ({x}, {y}), no ejecutado")
                self.log(f"{text} -> ({x}, {y}) [simulado, no ejecutado]")
                return text, None, ""
            self.log(text)
            self._check_stop()
            if step.action == "fill":
                reply = self.actuator.fill(x, y, step.value)
            else:
                reply = self.actuator.click(x, y)
            if self.stop.wait(self.settle):
                raise Stopped
            if reply is None:  # ratón y teclado reales: solo una captura dice si ha ido bien
                verdict = self.brain.verify(self._capture(f"paso_{number:02d}"), expectation(step))
                ok, reason = verdict.ok, verdict.reason
            else:  # simulación en vivo: la demo dice qué control tocó, sin gastar peticiones
                hit = reply["control"].casefold() == step.label.casefold()
                ok = bool(reply["ok"]) and hit
                reason = reply["motivo"] if hit or not reply["control"] else (
                    f"se tocó «{reply['control']}» en lugar de «{step.label}»")
            self._check_stop()

        record.update(verdict="correcto" if ok else "fallo", reason=reason,
                      seconds=round(time.monotonic() - started, 2))
        self.log(f"  {'✔' if ok else '✘'} {reason}")
        self.event(OK if ok else ERROR, self.stage, f"{reason} ({record['seconds']} s)")
        return text, ok, reason


def expectation(step: Step) -> str:
    """Condición que se comprueba por captura. En 'fill' la fija el código, no el modelo."""
    if step.action == "fill":
        return (f"El campo con la etiqueta «{step.label}» contiene exactamente «{step.value}» "
                "y ningún aviso tapa el formulario.")
    return step.expect or f"Se ve el efecto de haber pulsado «{step.label}»."
