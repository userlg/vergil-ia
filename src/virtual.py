"""Manos simuladas: rellenan la app de demo por un canal interno, sin usar el ratón ni el teclado del equipo.

Las coordenadas son las que da la IA, así que un fallo de puntería se nota igual que en real.
"""
import json
import queue
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from src.agent import Aborted, Stopped

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 20.0


class LiveDemo:
    """Una sola ventana de demo para todo el lote. Hace de «actuator» del agente."""

    def __init__(self, stop: threading.Event, command=None):
        self.stop = stop
        self.title = f"Solicitudes de reforma (demo) {uuid.uuid4().hex[:6]}"
        command = command or [sys.executable, "-m", "src.demo_app", "--titulo", self.title, "--canal"]
        self.process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, encoding="utf-8")
        self.replies: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            self.replies.put(line)
        self.replies.put(None)

    def send(self, **order) -> dict:
        try:
            self.process.stdin.write(json.dumps(order, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
        except OSError as exc:
            raise Aborted("la ventana de la demo se cerró") from exc
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            if self.stop.is_set():
                raise Stopped
            try:
                line = self.replies.get(timeout=0.05)
            except queue.Empty:
                continue
            if line is None:
                raise Aborted("la ventana de la demo se cerró")
            return json.loads(line)
        raise Aborted("la demo no responde")

    def load(self, request_id: int, output: Path, surprise: bool):
        self.send(cmd="load", solicitud=request_id, salida=str(output), imprevisto=surprise)

    def wait_ready(self):
        pass  # no necesita el foco: no se envía nada al equipo

    def fill(self, x: int, y: int, text: str) -> dict:
        return self.send(cmd="fill", x=x, y=y, texto=text)

    def click(self, x: int, y: int) -> dict:
        return self.send(cmd="click", x=x, y=y)

    def release(self):
        """Fin del lote: la ventana se queda a la vista pero deja de estar por encima de todo."""
        if self.process.poll() is None:
            try:
                self.send(cmd="libre")
            except (Aborted, Stopped):
                pass

    def terminate(self):
        self.process.terminate()
