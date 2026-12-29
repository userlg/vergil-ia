"""Registro de depuración: una línea por suceso, con fecha, hora y estado.

    2026-12-29 09:43:13.120 | 20261229-094313 | PENDIENTE | paso 2 | fill «Teléfono»
"""
import os
import re
import threading
from datetime import datetime
from pathlib import Path

PENDING, OK, ERROR, WARN, STOPPED, INFO = "PENDIENTE", "ÉXITO", "ERROR", "AVISO", "PARADO", "INFO"


def redact(text: str) -> str:
    """Ningún registro guarda la clave de la API."""
    key = os.getenv("GEMINI_API_KEY")
    if key:
        text = text.replace(key, "***")
    return re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "***", text)


class RunLog:
    def __init__(self, run_id: str, *paths: Path):
        self.run_id, self.paths = run_id, paths
        self.lock = threading.Lock()  # también escribe el hilo de la parada de emergencia

    def write(self, state: str, stage: str, message: str) -> None:
        head = f"{datetime.now().isoformat(sep=' ', timespec='milliseconds')} | {self.run_id} | {state:<9} | {stage:<9} | "
        first, *rest = redact(str(message)).rstrip().split("\n") or [""]
        line = head + first + "".join(f"\n    {extra}" for extra in rest) + "\n"
        with self.lock:
            for path in self.paths:
                try:
                    with path.open("a", encoding="utf-8") as file:
                        file.write(line)
                except OSError:
                    pass  # el registro nunca debe tumbar una ejecución
