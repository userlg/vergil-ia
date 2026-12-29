"""Memoria de procedimiento: guarda el orden de los controles de una ejecución correcta, sin datos."""
import json
from datetime import datetime
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "memory" / "procedure.json"


def load(path: Path = DEFAULT_PATH) -> list[str]:
    try:
        return list(json.loads(Path(path).read_text(encoding="utf-8"))["orden"])
    except (OSError, ValueError, KeyError, TypeError):
        return []


def save(steps: list[dict], path: Path = DEFAULT_PATH) -> None:
    good = [s for s in steps if s.get("verdict") == "correcto"]
    # Solo los campos y el último botón (guardar): cerrar un aviso puntual no es parte del procedimiento.
    last_click = [s["label"] for s in good if s.get("action") == "click"][-1:]
    order = list(dict.fromkeys([s["label"] for s in good if s.get("action") == "fill"] + last_click))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"aprendido": datetime.now().isoformat(timespec="seconds"), "orden": order}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
