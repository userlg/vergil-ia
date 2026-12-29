"""La app de prueba, manejada desde dentro (sin ratón ni teclado del sistema)."""
import json
import tkinter as tk

import pytest

from src.demo_app import DemoApp


@pytest.fixture
def app(tmp_path):
    try:
        window = DemoApp(1, tmp_path / "solicitud.json", "prueba", surprise=True)
    except tk.TclError:
        pytest.skip("sin entorno gráfico")
    window.withdraw()
    yield window
    window.destroy()


def test_save_writes_the_form(app):
    app.entries["nombre"].insert(0, "Marta Ejemplo")
    app.save_button.invoke()
    saved = json.loads(app.output.read_text(encoding="utf-8"))
    assert saved["nombre"] == "Marta Ejemplo" and saved["tipo"] == ""
    assert "guardada" in app.status.cget("text")


def test_ctrl_a_selects_the_whole_field(app):
    entry = app.entries["direccion"]
    entry.insert(0, "texto viejo")
    DemoApp._select_all(type("E", (), {"widget": entry})())
    assert entry.selection_get() == "texto viejo"


def test_surprise_appears_once_and_can_be_closed(app):
    app.show_popup()
    assert app.popup is not None
    app.close_popup()
    assert app.popup is None
    app.surprise_pending = False
    app._maybe_surprise()
    assert app.popup is None
