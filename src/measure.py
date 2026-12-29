"""Mide un motor sobre la app de prueba: puntería, verificación y tiempos. No usa ratón ni teclado.

La posición real de cada control se lee de la propia ventana, así que no hay valores escritos a mano.
"""
import json
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from src.demo_app import DemoApp
from src.demo_data import FIELDS, REQUESTS
from src.engines import create_brain
from src.runner import DEFAULT_GOAL, DONE_WHEN, ROOT

FIELD_HOLDS = "El campo con la etiqueta «{}» contiene exactamente «{}» y ningún aviso tapa el formulario."


def point_inside(x: int, y: int, box: tuple[float, float, float, float]) -> bool:
    """(x, y) y box=(izquierda, arriba, derecha, abajo) en 0-1000."""
    left, top, right, bottom = box
    return left < x < right and top < y < bottom


def summarize(results: dict) -> str:
    hits, checks = results["punteria"], results["verificacion"]
    seconds = results["segundos"]
    return (f"{results['motor']} ({results['modelo']}): puntería {sum(hits)}/{len(hits)}, "
            f"verificación {sum(checks)}/{len(checks)}, "
            f"{sum(seconds) / len(seconds) if seconds else 0:.1f} s por petición, {results['errores']} errores")


def measure(engine: str, repetitions: int = 3, log=print) -> Path:
    from src.windows import Window

    brain = create_brain(engine)
    brain.log = log
    title = f"medición {uuid.uuid4().hex[:6]}"
    app = DemoApp(1, ROOT / "runs" / "medicion.json", title)
    results = {"motor": engine, "modelo": brain.model, "punteria": [], "verificacion": [], "segundos": [], "errores": 0}

    def on_ui(function):
        done, box = threading.Event(), {}

        def run():
            box["value"] = function()
            done.set()

        app.after(0, run)
        done.wait(10)
        return box.get("value")

    def controls():
        """Caja real de cada control, en 0-1000 respecto a la ventana."""
        app.update_idletasks()
        left, top, width, height = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
        widgets = [app.entries[key] for key, _ in FIELDS] + [app.save_button]
        return [((w.winfo_rootx() - left) * 1000 / width, (w.winfo_rooty() - top) * 1000 / height,
                 (w.winfo_rootx() - left + w.winfo_width()) * 1000 / width,
                 (w.winfo_rooty() - top + w.winfo_height()) * 1000 / height) for w in widgets]

    def timed(function, *args):
        started = time.monotonic()
        try:
            return function(*args)
        except Exception as error:
            results["errores"] += 1
            log(f"  error: {type(error).__name__}: {str(error)[:150]}")
            return None
        finally:
            results["segundos"].append(round(time.monotonic() - started, 2))

    def fill_form():
        for key, _ in FIELDS:
            app.entries[key].delete(0, "end")
            app.entries[key].insert(0, REQUESTS[1]["esperado"][key])
        app.save()

    def work():
        try:
            window = Window(title)
            empty = window.capture()
            truth = on_ui(controls)
            labels = [label for _, label in FIELDS] + ["Guardar solicitud"]
            for round_number in range(1, repetitions + 1):
                plan = timed(brain.plan, DEFAULT_GOAL, empty, [], [], "")
                found = {step.label: step for step in plan.steps} if plan else {}
                hits = [label in found and point_inside(*found[label].center, box) for label, box in zip(labels, truth)]
                results["punteria"] += hits
                log(f"Ronda {round_number}: puntería {sum(hits)}/{len(hits)} ({results['segundos'][-1]} s)")
            on_ui(fill_form)
            time.sleep(0.5)
            filled = window.capture()
            expected = REQUESTS[1]["esperado"]
            cases = [
                (empty, FIELD_HOLDS.format("Nombre del cliente", expected["nombre"]), False),
                (empty, DONE_WHEN, False),
                (filled, DONE_WHEN, True),
                (filled, FIELD_HOLDS.format("Nombre del cliente", expected["nombre"]), True),
                (filled, FIELD_HOLDS.format("Mes de inicio", "junio"), False),
                (filled, FIELD_HOLDS.format("Superficie (m², solo número)", "99"), False),
            ]
            for image, condition, want in cases:
                verdict = timed(brain.verify, image, condition)
                ok = verdict is not None and verdict.ok == want
                results["verificacion"].append(ok)
                log(f"Verificación {'✔' if ok else '✘'} (debía ser {'sí' if want else 'no'}, "
                    f"{results['segundos'][-1]} s)")
        except Exception as error:
            results["errores"] += 1
            log(f"Medición interrumpida: {type(error).__name__}: {error}")
        finally:
            app.after(0, app.destroy)

    threading.Thread(target=work, daemon=True).start()
    app.mainloop()

    output = ROOT / "runs" / f"medicion-{engine}-{datetime.now():%Y%m%d-%H%M%S}.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    if results["punteria"] and results["verificacion"]:
        log(summarize(results))
    log(f"Detalle: {output}")
    return output
