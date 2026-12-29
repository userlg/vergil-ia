"""Panel de control de Vergil."""
import re
import threading
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from src.brain import GeminiBrain
from src.runlog import ERROR, OK, RunLog, redact
from src.demo_data import MAX_REQUESTS
from src.runner import DEFAULT_GOAL, ROOT, run_batch, run_demo
from src.ui import Choice, interactive

ICON = Path(__file__).resolve().parent.parent / "assets" / "vergil.ico"
ICONS = ICON.parent / "icons"
BG, CARD, BORDER = "#0E1117", "#171C26", "#273041"
TEXT, MUTED = "#E6EAF2", "#B4BED1"
# fondos con texto blanco a 4,5:1 o más; CONTROL (borde de lo que se pulsa) a 3:1 o más
BLUE, BLUE_DARK = "#1F6FE0", "#1A5FC4"
GREEN, GREEN_DARK = "#1F7F50", "#196A42"
RED, RED_DARK = "#C9463D", "#A93A32"
AMBER, CONTROL = "#D99A2B", "#6B768F"
FONT, FONT_BOLD = ("Segoe UI", 13), ("Segoe UI", 14, "bold")
MODE_HINTS = ("Rellena la demo sin usar tu ratón ni tu teclado", "Moverá tu ratón y tu teclado")
# (relleno suave de la opción elegida, borde)
SOFT_BLUE, SOFT_GREEN, SOFT_RED = ("#1B3A66", "#5A9BF6"), ("#17432F", "#48C78E"), ("#4A2228", "#FF7B72")
PALETTE = dict(bg=BG, control=CONTROL, hover="#2A3346", text=TEXT, muted=MUTED, focus="#F2C04C", font=FONT,
               font_bold=("Segoe UI", 13, "bold"))
COUNTS = ["5", "10", "20", "30", "50", "100"]
TONES = {"ok": "#5FD39A", "bad": "#FF7B72", "warn": "#F2C04C", "plain": TEXT}
STATES = {  # icono (Heroicons), texto, color
    "listo": ("clock", "Preparado", TEXT), "activo": ("arrow-path", "Ejecutando", "#6CB0FF"),
    "ok": ("check-circle", "Completado", TONES["ok"]),
    "simulado": ("check-circle", "Simulado, nada ejecutado", TONES["ok"]),
    "error": ("x-circle", "Error", TONES["bad"]), "parado": ("stop-circle", "Detenido", TONES["warn"]),
    "probando": ("arrow-path", "Probando conexión…", "#6CB0FF"),
    "conectado": ("check-circle", "Gemini responde", TONES["ok"]),
    "sin_conexion": ("x-circle", "Sin conexión con Gemini", TONES["bad"])}
MODES = ("Simulación", "Real")
ENGINES = {"gemini": "Gemini (nube)", "ollama": "Ollama (local)"}


def line_color(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("✔") or stripped.endswith("✔") or "Resultado: ok" in text:
        return "ok"
    if stripped.startswith(("✘", "🛑", "Error")) or "Resultado: failed" in text:
        return "bad"
    if stripped.startswith(("Replanificando", "Objetivo: ✘")):
        return "warn"
    return "plain"


def icon(name: str, color: str = "#FFFFFF", size: int = 18) -> ctk.CTkImage:
    """Heroicon de assets/icons teñido del color pedido."""
    alpha = Image.open(ICONS / f"{name}.png").convert("RGBA").getchannel("A")
    tinted = Image.new("RGBA", alpha.size, color)
    tinted.putalpha(alpha)
    return ctk.CTkImage(tinted, size=(size, size))


def display_line(text: str) -> str:
    """Lo que se ve en el panel: sin coordenadas, rutas largas ni nombres internos (el registro los conserva)."""
    text = re.sub(r"Reintento de la API en (\d+) s \(.*\)", r"Gemini no responde; reintento en \1 s", text)
    text = re.sub(r" -> \(\d+, \d+\)( \[simulado, no ejecutado\])?", "", text)
    text = re.sub(r"^(Paso \d+): fill ", r"\1 · Escribir ", text)
    text = re.sub(r"^(Paso \d+): click ", r"\1 · Pulsar ", text)
    text = re.sub(r"^Evidencia: .*[\\/](runs[\\/][^\\/]+)$", r"Evidencia: \1", text)
    if text.startswith("Resultado: dry_run"):
        return "Simulación terminada: no se ha ejecutado nada"
    for internal, shown in (("Resultado: ok. ", "Completado: "), ("Resultado: failed. ", "Error: "),
                            ("Resultado: stopped. ", "Detenido: ")):
        text = text.replace(internal, shown)
    return text


def test_gemini() -> tuple[bool, str]:
    """(responde, explicación). Queda anotado en runs/vergil.log."""
    try:
        brain = GeminiBrain()
        brain.check_connection()
        ok, message = True, f"✔ Gemini conectado ({brain.verify_model})"
    except Exception as exc:
        ok, message = False, redact(f"Error: sin conexión con Gemini. {type(exc).__name__}: {str(exc)[:200]}")
    log_file = ROOT / "runs" / "vergil.log"
    log_file.parent.mkdir(exist_ok=True)
    RunLog("panel", log_file).write(OK if ok else ERROR, "conexion", message)
    return ok, message


def final_state(text: str) -> str | None:
    """Estado que marca una línea del registro; None si la ejecución sigue."""
    for prefix, state in (("Resultado: ok", "ok"), ("Resultado: dry_run", "simulado"),
                          ("Resultado: failed", "error"), ("Resultado: stopped", "parado"), ("Error:", "error")):
        if text.startswith(prefix):
            return state
    return None


class Panel(ctk.CTk):
    def __init__(self, engine="gemini"):
        super().__init__(fg_color=BG)
        ctk.set_appearance_mode("Dark")
        self.title("Vergil IA")
        self.geometry(f"440x840+{max(0, self.winfo_screenwidth() - 470)}+40")
        self.minsize(420, 720)
        if ICON.exists():
            self.iconbitmap(ICON)
        self.stop_event = threading.Event()
        self.dry_run = ctk.BooleanVar(value=True)
        self.mode = ctk.StringVar(value=MODES[0])
        self.surprise = ctk.BooleanVar(value=False)
        self.request = ctk.StringVar(value="Solicitud 1")
        self.engine = ctk.StringVar(value=ENGINES[engine])
        self.gemini_down, self.busy = False, False
        self.count = ctk.StringVar(value=COUNTS[0])
        self._build()
        self._refresh_mode()

    def _card(self, title: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(self, fg_color=CARD, border_color=BORDER, border_width=1, corner_radius=12)
        card.pack(fill="x", padx=16, pady=(0, 10))
        ctk.CTkLabel(card, text=title, text_color=MUTED, font=("Segoe UI", 12, "bold")).pack(
            anchor="w", padx=14, pady=(8, 2))
        return card

    def _build(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(14, 10))
        if ICON.exists():
            logo = ctk.CTkImage(Image.open(ICON), size=(40, 40))
            ctk.CTkLabel(header, image=logo, text="").pack(side="left", padx=(0, 10))
        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.pack(side="left")
        ctk.CTkLabel(titles, text="Vergil IA", text_color=TEXT, font=("Segoe UI", 20, "bold"), height=24).pack(anchor="w")
        ctk.CTkLabel(titles, text="Planifica, actúa y verifica", text_color=MUTED, font=("Segoe UI", 12),
                     height=16).pack(anchor="w")
        self.blockable = []  # se desactiva mientras corre o si Gemini no responde
        goal = self._card("OBJETIVO")
        self.goal = ctk.CTkTextbox(goal, height=56, wrap="word", fg_color=BG, text_color=TEXT, font=FONT,
                                   border_width=1, border_color=CONTROL)
        self.goal.insert("1.0", DEFAULT_GOAL)
        self.goal.pack(fill="x", padx=12, pady=(0, 12))

        options = self._card("CONFIGURACIÓN")
        # en simulación se elige cuántas; en real, cuál de las dos
        self.task_row = ctk.CTkFrame(options, fg_color="transparent")
        self.task_row.pack(fill="x", padx=14, pady=(2, 14))
        self.count_row = ctk.CTkFrame(self.task_row, fg_color="transparent")
        ctk.CTkLabel(self.count_row, text="Solicitudes a simular (1 a 100)", text_color=TEXT, font=FONT).pack(side="left")
        self.count_box = ctk.CTkComboBox(self.count_row, values=COUNTS, variable=self.count, width=96, height=34,
                                         font=FONT, fg_color=BG, border_color=CONTROL, button_color=CONTROL,
                                         corner_radius=10, justify="center")
        self.count_box.pack(side="right")
        self.request_choice = Choice(self.task_row, [("Solicitud 1", "document-text", SOFT_BLUE),
                                                     ("Solicitud 2", "document-text", SOFT_BLUE)],
                                     self.request, PALETTE, icon)

        engine_head = ctk.CTkFrame(options, fg_color="transparent")
        engine_head.pack(fill="x", padx=14, pady=(0, 6))
        ctk.CTkLabel(engine_head, text="Modelo de IA", text_color=MUTED, font=FONT).pack(side="left")
        self.test_button = ctk.CTkButton(engine_head, text="Probar conexión", image=icon("signal", size=14), width=132,
                                         height=28, corner_radius=8, font=("Segoe UI", 12), fg_color=CARD,
                                         border_width=1, border_color=CONTROL, text_color=TEXT,
                                         command=self.check_gemini)
        self.test_button.pack(side="right")
        interactive(self.test_button, lambda: CARD, lambda: PALETTE["hover"], PALETTE["focus"])
        self.engine_button = Choice(options, [(ENGINES["gemini"], "cloud", SOFT_BLUE),
                                              (ENGINES["ollama"], "computer-desktop", SOFT_BLUE)],
                                    self.engine, PALETTE, icon, command=lambda _: self._choose_engine())
        self.engine_button.pack(fill="x", padx=14, pady=(0, 14))
        surprise = ctk.CTkSwitch(options, text="Imprevisto: aviso que tapa el formulario", variable=self.surprise,
                                 progress_color=AMBER, font=FONT, text_color=TEXT)
        surprise.pack(anchor="w", padx=14, pady=(0, 14))

        # el modo va pegado al botón que lo ejecuta
        mode = Choice(self, [(MODES[0], "eye", SOFT_GREEN), (MODES[1], "cursor-arrow-rays", SOFT_RED)], self.mode,
                      PALETTE, icon, command=self._choose_mode)
        mode.pack(fill="x", padx=16, pady=(4, 0))
        self.mode_button = mode
        self.mode_hint = ctk.CTkLabel(self, font=("Segoe UI", 12), height=18)
        self.mode_hint.pack(anchor="w", padx=18, pady=(4, 10))
        self.blockable += [self.goal, self.count_box, self.request_choice, mode, surprise]

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(fill="x", padx=16, pady=(0, 12))
        buttons.grid_columnconfigure(0, weight=3)
        buttons.grid_columnconfigure(1, weight=2)
        self.start_button = ctk.CTkButton(buttons, height=44, corner_radius=12, font=FONT_BOLD, command=self.start)
        self.start_button.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        interactive(self.start_button, self._start_colour,
                    lambda: BLUE_DARK if self.dry_run.get() else RED_DARK, PALETTE["focus"])
        self.stop_button = ctk.CTkButton(buttons, text="Detener (Esc)", height=44, corner_radius=12, font=FONT_BOLD,
                                         text_color_disabled=MUTED, command=lambda: self.stop_event.set())
        self.stop_button.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        interactive(self.stop_button, lambda: SOFT_RED[0] if self.busy else BG, lambda: RED_DARK, PALETTE["focus"])
        self._style_stop(False)

        self.status = ctk.CTkLabel(self, compound="left", font=("Segoe UI", 14, "bold"))
        self.status.pack(anchor="w", padx=18)
        self._set_state("listo")
        self.log_box = ctk.CTkTextbox(self, font=("Consolas", 12), wrap="word", fg_color=CARD, text_color=TEXT,
                                      border_color=BORDER, border_width=1, corner_radius=12)
        self.log_box.pack(fill="both", expand=True, padx=16, pady=(4, 16))
        for tag, color in TONES.items():
            self.log_box.tag_config(tag, foreground=color)
        self.log_box.insert("end", "Aquí verás cada paso y su verificación.\n", "plain")
        self.log_box.configure(state="disabled")

    def _style_stop(self, running: bool):
        """Siempre a la vista; solo llama la atención cuando hay algo que detener."""
        self.stop_button.configure(state="normal" if running else "disabled",
                                   fg_color=SOFT_RED[0] if running else BG, border_width=1,
                                   border_color=SOFT_RED[1] if running else CONTROL,
                                   image=icon("stop", "#FFFFFF" if running else MUTED))

    def _choose_engine(self):
        self._apply_availability()
        if not self.busy:
            down = self.gemini_down and self.engine.get() == ENGINES["gemini"]
            self._set_state("sin_conexion" if down else "listo")

    def _choose_mode(self, value: str):
        self.dry_run.set(value == MODES[0])
        self._refresh_mode()

    def _start_colour(self) -> str:
        if self.start_button.cget("state") == "disabled":
            return BORDER  # que se vea apagado
        return BLUE if self.dry_run.get() else RED

    def _refresh_mode(self):
        """El selector, su explicación, la fila de solicitudes y el botón dicen lo mismo."""
        dry = self.dry_run.get()
        self.mode.set(MODES[0] if dry else MODES[1])
        shown, hidden = (self.count_row, self.request_choice) if dry else (self.request_choice, self.count_row)
        hidden.pack_forget()
        shown.pack(fill="x")
        self.mode_hint.configure(text=MODE_HINTS[not dry], text_color=MUTED if dry else TONES["bad"])
        self.start_button.configure(text="Simular" if dry else "Ejecutar en real",
                                    image=icon("play" if dry else "cursor-arrow-rays"),
                                    fg_color=self._start_colour())

    def log(self, text: str):
        def append():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", f"{display_line(text)}\n", line_color(text))
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
            state = final_state(text)
            if state:
                self._set_state(state)
        self.after(0, append)

    def _set_state(self, state: str):
        name, text, color = STATES[state]
        self.status.configure(text=f"  {text}", text_color=color, image=icon(name, color, 20))

    def _set_running(self, running: bool):
        self.busy = running
        self._style_stop(running)
        self._apply_availability()

    def _apply_availability(self):
        """Mientras corre no se cambia nada. Sin Gemini quedan el selector de motor y el botón de probar."""
        gemini = self.engine.get() == ENGINES["gemini"]
        off = self.busy or (self.gemini_down and gemini)
        self.start_button.configure(state="disabled" if off else "normal")
        self.engine_button.configure(state="disabled" if self.busy else "normal")
        self.test_button.configure(state="disabled" if self.busy or not gemini else "normal")
        for widget in self.blockable:
            widget.configure(state="disabled" if off else "normal")
        self._refresh_mode()

    def check_gemini(self):
        self.busy = True
        self._apply_availability()
        self._set_state("probando")
        self.log("Probando conexión con Gemini…")

        def done(ok, message):
            self.busy, self.gemini_down = False, not ok
            self._apply_availability()
            self.log(message)
            if not ok:
                self.log("Funciones desactivadas. Revisa la red o la clave y vuelve a probar.")
            # después de log(), que también cambia el estado
            self.after(0, lambda: self._set_state("conectado" if ok else "sin_conexion"))

        def work():
            ok, message = test_gemini()
            self.after(0, lambda: done(ok, message))

        threading.Thread(target=work, daemon=True).start()

    def _count(self) -> int | None:
        value = self.count.get().strip()
        if value.isdigit() and 1 <= int(value) <= MAX_REQUESTS:
            return int(value)
        self.mode_hint.configure(text=f"Escribe un número de 1 a {MAX_REQUESTS} en «Solicitudes a simular»",
                                 text_color=TONES["bad"])
        self.count_box.focus_set()
        return None

    def _progress(self, n: int, total: int):
        self.after(0, lambda: self.status.configure(text=f"  Solicitud {n} de {total}"))

    def start(self):
        real = not self.dry_run.get()
        count = None if real else self._count()
        if not real and count is None:
            return
        self.stop_event = threading.Event()
        options = dict(goal=self.goal.get("1.0", "end").strip() or DEFAULT_GOAL, surprise=self.surprise.get(),
                       stop=self.stop_event, log=self.log,
                       engine=next(key for key, name in ENGINES.items() if name == self.engine.get()))
        self._set_running(True)
        self._set_state("activo")
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

        def work():
            try:
                if real:
                    run_demo(request_id=int(self.request.get().split()[-1]), real=True, keep_window=True, **options)
                else:
                    run_batch(count, progress=self._progress, **options)
            except Exception as exc:
                self.log(f"Error: {exc}")
            finally:
                self.after(0, lambda: self._set_running(False))

        threading.Thread(target=work, daemon=True).start()
