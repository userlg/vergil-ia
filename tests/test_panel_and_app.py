"""Panel y app de prueba, con la interfaz real pero sin ejecutar nada en el equipo."""
import json
import sys
import time

import pytest

from src import panel as panel_module


@pytest.fixture(scope="module")
def panel():
    window = panel_module.Panel()
    window.withdraw()
    yield window
    window.destroy()


def pump(window, until, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not until() and time.monotonic() < deadline:
        window.update()
        time.sleep(0.01)
    assert until()


def test_mode_switch_changes_badge_and_button(panel):
    assert panel.start_button.cget("text") == "Simular"
    panel.dry_run.set(False)
    panel._refresh_mode()
    assert panel.start_button.cget("text") == "Ejecutar en real" and panel.mode.get() == "Real"
    panel.dry_run.set(True)
    panel._refresh_mode()


@pytest.mark.parametrize("line, colour", [("  ✔ bien", "ok"), ("✘ mal", "bad"), ("Replanificando: x", "warn"),
                                          ("Paso 1", "plain")])
def test_log_lines_are_coloured(line, colour):
    assert panel_module.line_color(line) == colour


@pytest.fixture
def same_thread(panel, monkeypatch):
    """El trabajo del panel corre en este hilo: Tk no admite llamadas desde otro sin mainloop."""
    class Now:
        def __init__(self, target, daemon=None):
            self.start = target

    monkeypatch.setattr(panel_module.threading, "Thread", Now)
    monkeypatch.setattr(panel, "after", lambda ms, function: function())


def test_simulate_runs_a_batch_with_the_chosen_options_and_shows_the_result(panel, same_thread, monkeypatch):
    seen = {}

    def fake_batch(count, progress, **options):
        seen.update(options, count=count, stop_button=panel.stop_button.cget("state"), locked={
            w.cget("state") for w in [panel.start_button, panel.engine_button, panel.test_button, *panel.blockable]})
        progress(2, count)
        seen["status"] = panel.status.cget("text")
        options["log"]("Resultado: ok. 10 de 10 solicitudes correctas")

    monkeypatch.setattr(panel_module, "run_batch", fake_batch)
    panel.count.set("10")
    panel.surprise.set(True)
    panel.start()
    assert "Completado" in panel.status.cget("text") and "10 de 10" in panel.log_box.get("1.0", "end")
    assert seen["locked"] == {"disabled"} and seen["stop_button"] == "normal" and "2 de 10" in seen["status"]
    assert {w.cget("state") for w in [panel.start_button, panel.engine_button, *panel.blockable]} == {"normal"}
    assert (seen["count"], seen["surprise"], seen["engine"]) == (10, True, "gemini")


@pytest.mark.parametrize("value", ["", "0", "101", "diez", "-3"])
def test_an_invalid_quantity_is_explained_and_nothing_runs(panel, monkeypatch, value):
    monkeypatch.setattr(panel_module, "run_batch", lambda *a, **k: pytest.fail("no debía arrancar"))
    panel._choose_mode("Simulación")
    panel.count.set(value)
    panel.start()
    assert "de 1 a 100" in panel.mode_hint.cget("text") and not panel.busy
    panel.count.set("5")


def test_real_mode_runs_one_request(panel, same_thread, monkeypatch):
    seen = {}
    monkeypatch.setattr(panel_module, "run_demo", lambda **options: seen.update(options))
    panel._choose_mode("Real")
    panel.request.set("Solicitud 2")
    panel.start()
    assert (seen["request_id"], seen["real"]) == (2, True) and panel.request_choice.winfo_manager() == "pack"
    panel._choose_mode("Simulación")


def test_keyboard_and_pointer_work_on_the_options(panel):
    button = panel.engine_button.buttons[panel_module.ENGINES["ollama"]]
    panel.deiconify()
    panel.update()
    button._canvas.focus_force()
    panel.update()
    assert button.cget("border_width") == 3  # el foco del teclado se ve
    button._canvas.event_generate("<space>")
    assert panel.engine.get() == panel_module.ENGINES["ollama"]
    panel.stop_button._canvas.focus_force()
    panel.update()
    panel.withdraw()
    assert button.cget("border_width") == 2
    panel.engine_button.choose(panel_module.ENGINES["gemini"])


def test_a_crash_is_shown_as_error_and_stop_button_sets_the_event(panel, same_thread, monkeypatch):
    def crash(*args, **options):
        raise RuntimeError("sin clave")

    monkeypatch.setattr(panel_module, "run_batch", crash)
    panel.start()
    assert "Error" in panel.status.cget("text")
    panel.stop_button.configure(state="normal")
    panel.stop_button.invoke()
    assert panel.stop_event.is_set()


def test_demo_app_popup_appears_once_and_saves(tmp_path):
    from src.demo_app import DemoApp

    app = DemoApp(1, tmp_path / "r.json", "prueba", surprise=True)
    app.withdraw()
    app._maybe_surprise()
    pump(app, lambda: app.popup is not None)
    app.close_popup()
    app._maybe_surprise()
    assert app.popup is None
    entry = app.entries["nombre"]
    entry.insert(0, "Ana")
    assert app._select_all(type("E", (), {"widget": entry})()) == "break"
    app.save()
    assert json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["nombre"] == "Ana"
    app.destroy()


def test_demo_app_reads_its_arguments(tmp_path, monkeypatch):
    from src import demo_app

    seen = []

    class App:
        def __init__(self, *args):
            seen.extend(args)

        def mainloop(self):
            seen.append("abierta")

    monkeypatch.setattr(demo_app, "DemoApp", App)
    monkeypatch.setattr(demo_app, "set_dpi_awareness", lambda: None)
    monkeypatch.setattr(sys, "argv", ["demo_app", "--solicitud", "2", "--titulo", "t", "--imprevisto"])
    demo_app.main()
    assert seen[0] == 2 and seen[2:] == ["t", True, "abierta"]


def test_dpi_awareness_falls_back_on_older_windows(monkeypatch):
    from src import dpi

    calls = []

    class Old:
        class shcore:
            @staticmethod
            def SetProcessDpiAwareness(level):
                raise OSError("no disponible")

        class user32:
            @staticmethod
            def SetProcessDPIAware():
                calls.append("antigua")

    monkeypatch.setattr(dpi.ctypes, "windll", Old, raising=False)
    monkeypatch.setattr(dpi.sys, "platform", "win32")
    dpi.set_dpi_awareness()
    monkeypatch.setattr(dpi.sys, "platform", "linux")
    dpi.set_dpi_awareness()
    assert calls == ["antigua"]


def test_choosing_the_mode_is_the_only_switch_needed(panel):
    panel._choose_mode("Real")
    assert panel.dry_run.get() is False and panel.start_button.cget("text") == "Ejecutar en real"
    panel._choose_mode("Simulación")
    assert panel.dry_run.get() is True and panel.start_button.cget("text") == "Simular"


@pytest.mark.parametrize("raw, shown", [
    ("Reintento de la API en 2 s (InternalServerError en gemini-3.5-flash-lite)",
     "Gemini no responde; reintento en 2 s"),
    ("Paso 4: fill «Tipo» = «baño» -> (665, 389) [simulado, no ejecutado]", "Paso 4 · Escribir «Tipo» = «baño»"),
    ("Paso 8: click «Guardar» -> (10, 20)", "Paso 8 · Pulsar «Guardar»"),
    ("Evidencia: D:\\x\\runs\\20261229-100426", "Evidencia: runs\\20261229-100426"),
    ("Resultado: dry_run. simulación: nada", "Simulación terminada: no se ha ejecutado nada"),
    ("Resultado: failed. sin foco", "Error: sin foco"),
])
def test_the_panel_shows_clean_lines(raw, shown):
    assert panel_module.display_line(raw) == shown


def test_the_live_demo_is_filled_by_coordinates_and_saved(tmp_path, monkeypatch):
    from src import demo_app
    from src.demo_data import FIELDS, REQUESTS, check_record

    monkeypatch.setattr(demo_app, "TYPE_DELAY_MS", 0)
    app = demo_app.DemoApp(1, tmp_path / "a.json", "prueba")
    app.update()
    answers = []

    def order(**data):
        app.run_command(data, answers.append)
        pump(app, lambda: len(answers) > 0)
        return answers.pop()

    def centre(widget):
        return dict(x=widget.winfo_rootx() + widget.winfo_width() // 2,
                    y=widget.winfo_rooty() + widget.winfo_height() // 2)

    order(cmd="load", solicitud=37, salida=str(tmp_path / "r.json"), imprevisto=True)
    app.update()
    reply = order(cmd="fill", texto="x", **centre(app.entries["tipo"]))
    assert not reply["ok"] and app.popup  # el imprevisto tapa el formulario
    app.update()
    assert order(cmd="click", **centre(app.popup.winfo_children()[1]))["control"] == "Cerrar aviso"
    app.update()
    for key, label in FIELDS:
        reply = order(cmd="fill", texto=REQUESTS[37]["esperado"][key], **centre(app.entries[key]))
        assert reply["ok"] and reply["control"] == label
    assert not order(cmd="click", **centre(app.text))["ok"]
    assert not order(cmd="fill", x=-5000, y=-5000, texto="x")["ok"]
    assert order(cmd="click", **centre(app.save_button))["ok"]
    assert check_record(json.loads((tmp_path / "r.json").read_text(encoding="utf-8")), 37) == []
    assert order(cmd="libre")["ok"] and not order(cmd="bailar")["ok"]
    app.destroy()


def test_the_channel_answers_one_line_per_order(tmp_path):
    import io

    from src.demo_app import DemoApp

    app = DemoApp(1, tmp_path / "r.json", "prueba")
    replies = io.StringIO()
    closed = []
    app.destroy = lambda: closed.append(True)
    app.listen(io.StringIO('{"cmd": "libre"}\nesto no es json\n'), replies)
    pump(app, lambda: bool(closed))
    first, second = [json.loads(line) for line in replies.getvalue().splitlines()]
    assert first["ok"] and not second["ok"] and "JSONDecodeError" in second["motivo"]
    del app.destroy
    app.destroy()


def test_every_generated_request_is_consistent():
    from src.demo_data import FIELDS, REQUESTS, check_record

    assert sorted(REQUESTS) == list(range(1, 101))
    for n, request in REQUESTS.items():
        assert check_record(request["esperado"], n) == []
        text = "".join(c for c in request["texto"] if c.isalnum()).casefold()
        for key, _ in FIELDS:
            assert "".join(c for c in request["esperado"][key] if c.isalnum()).casefold() in text, (n, key)
    assert len({r["esperado"]["telefono"] for r in REQUESTS.values()}) == 100


def test_the_hover_animation_goes_through_intermediate_colours_and_back(panel):
    import customtkinter as ctk

    from src.ui import STEPS, interactive

    panel.deiconify()  # los eventos del ratón necesitan la ventana mapeada
    button = ctk.CTkButton(panel)
    button.place(x=0, y=0)  # pack no le deja sitio en pantallas pequeñas (CI)
    panel.update()
    interactive(button, lambda: "#000000", lambda: "#646464", "#FFFFFF", animate=True)
    seen, configure = [], button.configure

    def spy(**kwargs):
        seen.append(kwargs.get("fg_color"))
        configure(**kwargs)

    button.configure = spy
    for event, last in (("<Enter>", "#646464"), ("<Leave>", "#000000")):
        seen.clear()
        button._canvas.event_generate(event)
        pump(panel, lambda: len(seen) >= STEPS)
        assert seen[-1] == last and len(set(seen)) == STEPS
    button.destroy()
    panel.withdraw()
