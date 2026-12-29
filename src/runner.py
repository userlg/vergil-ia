"""Une la app de prueba, el agente y la evidencia de cada ejecución."""
import atexit
import json
import subprocess
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from PIL import ImageDraw, ImageFont

from src import memory
from src.agent import Agent, Result
from src.demo_data import MAX_REQUESTS, check_record
from src.runlog import ERROR, INFO, OK, STOPPED, WARN, RunLog

ROOT = Path(__file__).resolve().parent.parent
_open_windows: list[subprocess.Popen] = []
DONE_WHEN = "Se ve en la ventana el mensaje de que la solicitud quedó guardada."
DEFAULT_GOAL = "Registra en el formulario la solicitud de reforma que ves a la izquierda y guárdala."


@atexit.register
def close_demo_windows() -> None:
    while _open_windows:
        _open_windows.pop().terminate()


def annotate(image, steps):
    """Copia de la captura con los objetivos marcados (para la simulación)."""
    image = image.copy()
    draw = ImageDraw.Draw(image)
    for step in steps:
        ymin, xmin, ymax, xmax = step["box_2d"]
        left, right = xmin * image.width / 1000, xmax * image.width / 1000
        top, bottom = ymin * image.height / 1000, ymax * image.height / 1000
        x, y = (left + right) / 2, (top + bottom) / 2
        draw.rectangle((left, top, right, bottom), outline="red", width=3)
        draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill="red")
        draw.ellipse((right - 13, y - 13, right + 13, y + 13), fill="red")  # número del paso
        draw.text((right, y), str(step["n"]), fill="white", anchor="mm", font=ImageFont.load_default(size=18))
    return image


def final_check(output: Path, request_id: int) -> list[str]:
    try:
        record = json.loads(output.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["no se guardó ningún registro"]
    return check_record(record, request_id)


def run_batch(count=5, goal=DEFAULT_GOAL, surprise=False, stop=None, log=print, progress=lambda n, total: None,
              engine="gemini") -> tuple[int, int]:
    """Simulación en vivo de `count` solicitudes seguidas. Devuelve (correctas, pedidas)."""
    from src.virtual import LiveDemo
    from src.windows import watch_emergency_stop

    stop = stop or threading.Event()
    count = max(1, min(MAX_REQUESTS, count))
    close_demo_windows()
    live = LiveDemo(stop)
    _open_windows.append(live)
    finished = threading.Event()
    watch_emergency_stop(stop, finished, log)  # uno solo: Esc vale también entre solicitudes
    correct = streak = 0
    try:
        for n in range(1, count + 1):
            if stop.is_set():
                break
            progress(n, count)
            log(f"Solicitud {n} de {count}")

            def quiet(text):
                if not text.startswith(("Resultado:", "Evidencia:", "Uso el procedimiento")):
                    log(text)

            result, _ = run_demo(request_id=n, goal=goal, surprise=surprise, stop=stop, log=quiet, engine=engine,
                                 live=live)
            if result.status == "ok":
                correct, streak = correct + 1, 0
                log(f"  ✔ Solicitud {n} guardada y correcta")
            elif result.status != "stopped":
                streak += 1
                log(f"✘ Solicitud {n}: {result.detail[:200]}")
                if streak == 3:
                    log("✘ Tres fallos seguidos: se detiene el lote (revisa la conexión o la cuota)")
                    break
    finally:
        finished.set()
        live.release()
    state = "stopped" if stop.is_set() else "ok" if correct == count else "failed"
    log(f"Resultado: {state}. {correct} de {count} solicitudes correctas")
    return correct, count


def run_demo(request_id=1, goal=DEFAULT_GOAL, real=False, surprise=False, stop=None, log=print,
             keep_window=False, engine="gemini", live=None) -> tuple[Result, Path]:
    """Por defecto es simulación: solo con real=True se mueve el ratón y se escribe.

    Con `live` (una LiveDemo) la simulación rellena la demo a la vista, sin tocar ratón ni teclado.
    """
    from src.engines import create_brain
    from src.windows import Actuator, Window, watch_emergency_stop

    stop = stop or threading.Event()
    run_dir = ROOT / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
    if live:
        run_dir = run_dir.with_name(f"{run_dir.name}-{request_id:03d}")
    run_dir.mkdir(parents=True, exist_ok=True)
    record = RunLog(run_dir.name, run_dir / "ejecucion.log", ROOT / "runs" / "vergil.log")
    record.write(INFO, "inicio", f"modo={'real' if real else 'simulacion'} motor={engine} "
                 f"solicitud={request_id} imprevisto={'si' if surprise else 'no'}")
    brain = None

    def warn(text):
        record.write(WARN, "aviso", text)
        log(text)
    output = run_dir / "solicitud.json"
    title = f"Solicitudes de reforma (demo) {uuid.uuid4().hex[:6]}"
    command = [sys.executable, "-m", "src.demo_app", "--solicitud", str(request_id),
               "--salida", str(output), "--titulo", title] + (["--imprevisto"] if surprise else [])
    if not live:
        close_demo_windows()  # la de la ejecución anterior
    app = None
    finished = threading.Event()
    captures = {}
    started = time.monotonic()

    def on_capture(name, image):
        captures[name] = image
        image.save(run_dir / f"{name}.png")

    try:
        brain = create_brain(engine)
        brain.stop, brain.log = stop, warn
        brain.detail = lambda text: record.write(WARN, "modelo", text)
        record.write(INFO, "inicio", f"modelo={brain.model} verificador={brain.verify_model}")
        if live:
            title, actuator = live.title, live
            window = Window(title)
            live.load(request_id, output, surprise)
        else:
            app = subprocess.Popen(command, cwd=ROOT)
            window = Window(title)
            watch_emergency_stop(stop, finished, warn)
            actuator = None
        if real:
            window.focus()
            actuator = Actuator(window, stop, log=warn, focus_wait=30)
        hint = memory.load()
        dry_run = not real and not live
        if hint:
            log("Uso el procedimiento aprendido en una ejecución anterior.")
            record.write(INFO, "inicio", "uso el procedimiento aprendido")
        agent = Agent(brain, window, actuator, stop, log=log, on_capture=on_capture, done_when=DONE_WHEN,
                      event=record.write)
        result = agent.run(goal, hint, dry_run=dry_run)

        check = None
        if result.status == "ok":
            check = final_check(output, request_id)
            if check:
                result.status, result.detail = "failed", "; ".join(check)
                log(f"Comprobación final SIN IA: falla. {result.detail}")
                record.write(ERROR, "registro", f"el registro guardado no es correcto: {result.detail}")
            else:
                if real:  # solo lo comprobado con capturas merece recordarse
                    memory.save(result.steps)
                log("Comprobación final SIN IA: el registro guardado es correcto ✔")
                record.write(OK, "registro", "el registro guardado es correcto (comprobado sin IA)")
        if result.status == "dry_run" and "inicio" in captures:
            annotate(captures["inicio"], result.steps).save(run_dir / "simulacion.png")
    except Exception as exc:
        result, check = Result(status="failed", detail=f"{type(exc).__name__}: {exc}"), None
        record.write(ERROR, "arranque", f"{result.detail}\n{traceback.format_exc()}")
        log(f"Resultado: failed. {result.detail}")
    finally:
        finished.set()
        if app is None:
            pass
        elif keep_window:
            _open_windows.append(app)
        else:
            app.terminate()

    evidence = {
        "objetivo": goal, "solicitud": request_id, "modo": "real" if real else "simulacion",
        "imprevisto": surprise, "motor": engine, "modelo": getattr(brain, "model", None), "modelo_verificacion": getattr(brain, "verify_model", None),
        "llamadas_api": getattr(brain, "calls", 0),
        "segundos": round(time.monotonic() - started, 1), "estado": result.status, "detalle": result.detail,
        "replanificaciones": result.replans, "comprobacion_final": check, "pasos": result.steps,
    }
    (run_dir / "evidencia.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    state = {"ok": OK, "dry_run": INFO, "stopped": STOPPED}.get(result.status, ERROR)
    record.write(state, "FIN", f"{result.status}: {result.detail} | {evidence['segundos']} s, "
                 f"{evidence['llamadas_api']} llamadas, {result.replans} replanificaciones")
    log(f"Evidencia: {run_dir}")
    return result, run_dir
