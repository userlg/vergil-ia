"""Aplicación de escritorio de prueba: solicitud a la izquierda, formulario a la derecha."""
import argparse
import json
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path

from src.demo_data import FIELDS, REQUESTS
from src.dpi import set_dpi_awareness

POPUP_FIELD = "tipo"
TYPE_DELAY_MS = 25  # ritmo de escritura visible en la simulación
FONT = ("Segoe UI", 12)


class DemoApp(tk.Tk):
    def __init__(self, request_id: int, output: Path, title: str, surprise: bool = False):
        super().__init__()
        self.output = Path(output)
        self.surprise_pending = surprise
        self.popup = None
        self.title(title)
        self.geometry("+20+40")
        self.resizable(False, False)
        self.configure(bg="white")

        left = tk.Frame(self, bg="#FFF8E1", padx=20, pady=20)
        left.grid(row=0, column=0, sticky="nsew")
        tk.Label(left, text="Solicitud recibida (ficticia)", font=("Segoe UI", 14, "bold"),
                 bg="#FFF8E1").pack(anchor="w", pady=(0, 12))
        self.text = tk.Label(left, text=REQUESTS[request_id]["texto"], font=FONT, justify="left",
                             bg="#FFF8E1", width=42, anchor="nw")
        self.text.pack(anchor="w")

        self.form = tk.Frame(self, bg="white", padx=40, pady=24)
        self.form.grid(row=0, column=1, sticky="nsew")
        tk.Label(self.form, text="Registro de solicitudes de reforma", font=("Segoe UI", 14, "bold"),
                 bg="white").pack(anchor="w", pady=(0, 8))

        self.entries: dict[str, tk.Entry] = {}
        for key, label in FIELDS:
            tk.Label(self.form, text=label, font=FONT, bg="white").pack(anchor="w")
            entry = tk.Entry(self.form, font=FONT, width=38, relief="solid", bd=1,
                             highlightthickness=2, highlightbackground="white", highlightcolor="#1E6FD9")
            entry.pack(anchor="w", ipady=4, pady=(0, 6))
            entry.bind("<Control-a>", self._select_all)
            self.entries[key] = entry
        self.entries[POPUP_FIELD].bind("<FocusIn>", self._maybe_surprise)

        self.save_button = tk.Button(self.form, text="Guardar solicitud", font=("Segoe UI", 12, "bold"),
                                     bg="#1E6FD9", fg="white", padx=18, pady=6, command=self.save)
        self.save_button.pack(anchor="w", pady=(8, 4))
        self.status = tk.Label(self.form, text="", font=("Segoe UI", 12, "bold"), fg="#1B7F3B", bg="white")
        self.status.pack(anchor="w")

    # --- canal de órdenes: lo usa la simulación en vivo ---

    def listen(self, commands=None, replies=None):
        """Una orden JSON por línea en la entrada; una respuesta JSON por línea en la salida."""
        commands, replies = commands or sys.stdin, replies or sys.stdout
        inbox: queue.Queue = queue.Queue()

        def read():
            for line in commands:
                inbox.put(line)
            inbox.put(None)  # el programa que manda se cerró

        def reply(data: dict):
            replies.write(json.dumps(data, ensure_ascii=False) + "\n")
            replies.flush()

        def poll():
            try:
                line = inbox.get_nowait()
            except queue.Empty:
                self.after(20, poll)
                return
            if line is None:
                self.destroy()
                return
            try:
                self.run_command(json.loads(line), lambda data: (reply(data), self.after(20, poll)))
            except Exception as exc:  # una orden mala no debe dejar mudo al que la mandó
                reply({"ok": False, "control": "", "motivo": f"{type(exc).__name__}: {exc}"})
                self.after(20, poll)

        threading.Thread(target=read, daemon=True).start()
        self.after(20, poll)

    def run_command(self, order: dict, done):
        kind = order["cmd"]
        if kind == "load":
            self.load(int(order["solicitud"]), Path(order["salida"]), bool(order.get("imprevisto")))
            done({"ok": True})
        elif kind == "click":
            done(self.press(order["x"], order["y"]))
        elif kind == "fill":
            self.type_at(order["x"], order["y"], str(order["texto"]), done)
        elif kind == "libre":
            self.attributes("-topmost", False)
            done({"ok": True})
        else:
            done({"ok": False, "control": "", "motivo": f"orden desconocida: {kind}"})

    def load(self, request_id: int, output: Path, surprise: bool):
        """Formulario en blanco con otra solicitud, en la misma ventana."""
        self.close_popup()
        self.output, self.surprise_pending = output, surprise
        self.text.configure(text=REQUESTS[request_id]["texto"])
        for entry in self.entries.values():
            entry.delete(0, "end")
        self.status.configure(text="")
        self.attributes("-topmost", True)  # que se vea mientras se rellena
        self.update()

    def widget_at(self, x: int, y: int):
        """El control visible en ese punto de la pantalla, por geometría: vale aunque otra ventana lo tape."""
        found, parent = None, self.popup or self
        while parent is not None:
            child = next((c for c in reversed(parent.winfo_children()) if c.winfo_ismapped()
                          and c.winfo_rootx() <= x < c.winfo_rootx() + c.winfo_width()
                          and c.winfo_rooty() <= y < c.winfo_rooty() + c.winfo_height()), None)
            found, parent = child or found, child
        return found

    def _control_name(self, widget) -> str:
        labels = dict(FIELDS)
        for key, entry in self.entries.items():
            if widget is entry:
                return labels[key]
        return widget.cget("text") if isinstance(widget, tk.Button) else ""

    def press(self, x: int, y: int) -> dict:
        widget = self.widget_at(x, y)
        if not isinstance(widget, tk.Button):
            return {"ok": False, "control": "", "motivo": "en ese punto no hay ningún botón"}
        name, colour = widget.cget("text"), widget.cget("bg")
        widget.configure(bg="#F59E0B")
        self.update()
        self.after(150)
        widget.configure(bg=colour)
        widget.invoke()
        return {"ok": True, "control": name, "motivo": f"pulsado «{name}»"}

    def type_at(self, x: int, y: int, text: str, done):
        """Escribe letra a letra en la casilla de ese punto, resaltándola."""
        widget = self.widget_at(x, y)
        if not isinstance(widget, tk.Entry):
            reason = "un aviso tapa el formulario" if self.popup else "en ese punto no hay ninguna casilla"
            done({"ok": False, "control": "", "motivo": reason})
            return
        name = self._control_name(widget)
        if widget is self.entries[POPUP_FIELD] and self.surprise_pending:
            self.surprise_pending = False
            self.show_popup()
            done({"ok": False, "control": name, "motivo": "apareció un aviso que tapa el formulario"})
            return
        widget.configure(bg="#FFF3CD", highlightbackground="#F59E0B")
        widget.delete(0, "end")

        def step(rest: str):
            if rest:
                widget.insert("end", rest[0])
                self.after(TYPE_DELAY_MS, step, rest[1:])
                return
            widget.configure(bg="white", highlightbackground="white")
            ok = widget.get() == text
            done({"ok": ok, "control": name, "motivo": f"«{name}» contiene «{widget.get()}»"})

        step(text)

    @staticmethod
    def _select_all(event):
        event.widget.select_range(0, "end")
        event.widget.icursor("end")
        return "break"

    def _maybe_surprise(self, _event=None):
        if self.surprise_pending:
            self.surprise_pending = False
            self.after(50, self.show_popup)

    def show_popup(self):
        # Marco dentro de la misma ventana: así aparece en la captura y no cambia el foco de ventana.
        self.popup = tk.Frame(self.form, bg="#FFD54F", padx=20, pady=20, relief="solid", bd=2)
        self.popup.place(relx=0, rely=0, relwidth=1, relheight=1)
        tk.Label(self.popup, text="Aviso\n\nHay una actualización pendiente.\nCierre este aviso para continuar.",
                 font=("Segoe UI", 13), bg="#FFD54F").pack(pady=(80, 24))
        tk.Button(self.popup, text="Cerrar aviso", font=("Segoe UI", 12, "bold"), padx=18, pady=6,
                  command=self.close_popup).pack()

    def close_popup(self):
        if self.popup:
            self.popup.destroy()
            self.popup = None

    def save(self):
        record = {key: entry.get().strip() for key, entry in self.entries.items()}
        self.output.parent.mkdir(parents=True, exist_ok=True)
        self.output.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        self.status.configure(text="Solicitud guardada ✔")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--solicitud", type=int, choices=sorted(REQUESTS), default=1)
    parser.add_argument("--salida", type=Path, default=Path("runs/solicitud.json"))
    parser.add_argument("--titulo", default="Solicitudes de reforma (demo)")
    parser.add_argument("--imprevisto", action="store_true")
    parser.add_argument("--canal", action="store_true", help="obedecer órdenes por la entrada estándar")
    args = parser.parse_args()
    set_dpi_awareness()
    app = DemoApp(args.solicitud, args.salida, args.titulo, args.imprevisto)
    if args.canal:
        for stream in (sys.stdin, sys.stdout):
            stream.reconfigure(encoding="utf-8")
        app.listen()
    app.mainloop()


if __name__ == "__main__":
    main()
