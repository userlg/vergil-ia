"""Controles propios del panel: opciones con icono, foco por teclado y transición suave."""
import ctypes
import sys

import customtkinter as ctk

STEPS, STEP_MS = 6, 18  # transición de unos 110 ms


def animations_enabled() -> bool:
    """Respeta «Mostrar animaciones en Windows»; si está apagado, los cambios son instantáneos."""
    if sys.platform != "win32":
        return True
    enabled = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)  # SPI_GETCLIENTAREAANIMATION
    return bool(enabled.value)


def mix(start: str, end: str, amount: float) -> str:
    a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (start, end))
    return "#" + "".join(f"{round(x + (y - x) * amount):02X}" for x, y in zip(a, b))


def interactive(button: ctk.CTkButton, rest, hover, focus_colour: str, animate: bool | None = None):
    """Al pasar el ratón el fondo cambia poco a poco; con Tab se ve el foco y Espacio o Intro pulsan.

    `rest` y `hover` son funciones: el color depende de si la opción está elegida.
    """
    animate = animations_enabled() if animate is None else animate
    button.configure(hover=False)
    canvas = button._canvas  # CTk no expone el widget que puede recibir el foco
    state = {"job": None, "amount": 0.0}
    button.focused, button.rest_border = False, None

    def paint(amount: float):
        state["amount"] = amount
        button.configure(fg_color=mix(rest(), hover(), amount))

    def go(target: float):
        if state["job"]:
            button.after_cancel(state["job"])
            state["job"] = None
        if button.cget("state") == "disabled":
            return
        if not animate:
            paint(target)
            return
        move = (target - state["amount"]) / STEPS

        def tick(left: int):
            paint(target if left == 1 else state["amount"] + move)
            state["job"] = button.after(STEP_MS, tick, left - 1) if left > 1 else None

        tick(STEPS)

    def focus_in(_):
        button.focused, button.rest_border = True, (button.cget("border_color"), button.cget("border_width"))
        button.configure(border_color=focus_colour, border_width=3)

    def focus_out(_):
        if button.focused:
            colour, width = button.rest_border
            button.configure(border_color=colour, border_width=width)
            button.focused = False

    def press(_):
        button.invoke()
        return "break"

    button.bind("<Enter>", lambda _: go(1.0), add="+")
    button.bind("<Leave>", lambda _: go(0.0), add="+")
    canvas.configure(takefocus=1, highlightthickness=0)
    canvas.bind("<FocusIn>", focus_in, add="+")
    canvas.bind("<FocusOut>", focus_out, add="+")
    for key in ("<Return>", "<space>"):
        canvas.bind(key, press, add="+")


class Choice(ctk.CTkFrame):
    """Una opción entre varias: botones separados, cada uno con su icono."""

    def __init__(self, parent, options, variable, palette: dict, icon, command=None):
        """options: (valor, icono, color) por botón. palette: bg, control, hover, text, focus, font, font_bold."""
        super().__init__(parent, fg_color="transparent")
        self.variable, self.command, self.palette = variable, command, palette
        self.buttons: dict[str, ctk.CTkButton] = {}
        self.colours: dict[str, tuple[str, str]] = {}
        for column, (value, name, (tint, accent)) in enumerate(options):
            self.grid_columnconfigure(column, weight=1, uniform="choice")
            button = ctk.CTkButton(self, text=value, image=icon(name, palette["text"], 16), height=38,
                                   corner_radius=10, text_color=palette["text"],
                                   text_color_disabled=palette["muted"], command=lambda v=value: self.choose(v))
            button.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 5,
                                                                 0 if column == len(options) - 1 else 5))
            self.buttons[value], self.colours[value] = button, (tint, accent)
            interactive(button, lambda v=value: self._rest(v),
                        lambda v=value: mix(self._rest(v), palette["hover"], 0.6), palette["focus"])
        variable.trace_add("write", lambda *_: self.refresh())
        self.refresh()

    def _rest(self, value: str) -> str:
        return self.colours[value][0] if self.variable.get() == value else self.palette["bg"]

    def refresh(self):
        for value, button in self.buttons.items():
            chosen = self.variable.get() == value
            # elegida: relleno, borde grueso y negrita (no depende solo del color)
            border = (self.colours[value][1] if chosen else self.palette["control"], 2 if chosen else 1)
            button.configure(fg_color=self._rest(value), font=self.palette["font_bold" if chosen else "font"])
            if getattr(button, "focused", False):
                button.rest_border = border  # el aro del foco se mantiene hasta salir del botón
            else:
                button.configure(border_color=border[0], border_width=border[1])

    def choose(self, value: str):
        self.variable.set(value)
        if self.command:
            self.command(value)

    def set_state(self, state: str):
        for button in self.buttons.values():
            button.configure(state=state)
        self.state_name = state

    def configure(self, require_redraw=False, **kwargs):
        if "state" in kwargs:
            self.set_state(kwargs.pop("state"))
        if kwargs:
            super().configure(require_redraw, **kwargs)

    def cget(self, attribute_name: str):
        if attribute_name == "state":
            return getattr(self, "state_name", "normal")
        return super().cget(attribute_name)
