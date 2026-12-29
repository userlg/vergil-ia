"""Motor local con Ollama: mismas instrucciones y contratos que Gemini, sin clave ni cuota."""
import base64
import io
import json
import os
import threading
import urllib.request

from src.agent import Stopped
from src.brain import ATTEMPTS, GeminiBrain

DEFAULT_OLLAMA_MODEL = "qwen3-vl:4b"
URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_TIMEOUT_SECONDS = 180  # la primera petición carga el modelo en la GPU


def post(body: dict) -> dict:
    request = urllib.request.Request(URL, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=OLLAMA_TIMEOUT_SECONDS) as response:
        return json.load(response)


class OllamaBrain(GeminiBrain):
    """Hereda plan() y verify(); solo cambia cómo se envía cada petición."""

    def __init__(self, model: str | None = None, send=post):
        self.model = self.verify_model = model or os.getenv("VERGIL_OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL
        self.send = send
        self.calls = 0
        self.log = lambda text: None
        self.stop = threading.Event()

    def _ask(self, prompt, image, schema, model=None):
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        body = {
            "model": self.model, "stream": False, "think": False, "format": schema.model_json_schema(),
            "options": {"temperature": 0, "num_ctx": 4096},
            "messages": [{"role": "user", "content": prompt,
                          "images": [base64.b64encode(buffer.getvalue()).decode("ascii")]}],
        }
        for attempt in range(1, ATTEMPTS + 1):
            if self.stop.is_set():
                raise Stopped
            self.calls += 1
            try:
                return schema.model_validate_json(self.send(body)["message"]["content"])
            except OSError as error:
                self.detail(f"{self.model}: {type(error).__name__}: {error}")
                raise RuntimeError(f"Ollama no responde en {URL} (¿está abierto y el modelo descargado?): {error}")
            except ValueError as error:  # respuesta que no cumple el esquema
                self.detail(f"intento {attempt} de {ATTEMPTS} con {self.model}: {str(error)[:300]}")
                if attempt == ATTEMPTS:
                    raise
                self.log(f"Reintento del modelo local ({type(error).__name__})")
