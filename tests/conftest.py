"""Ajustes para las pruebas con ventanas.

Son invisibles (VERGIL_SHOW_WINDOWS=1 para verlas). Y se reintenta crearlas: al abrir muchos intérpretes Tk en un
mismo proceso, Tcl falla a veces al leer sus propios archivos aunque existan.
"""
import os
import time
import tkinter as tk

import pytest

from src.brain import GeminiBrain

_init = tk.Tk.__init__


def _create(self, *args, **kwargs):
    for attempt in range(3):
        try:
            _init(self, *args, **kwargs)
            break
        except tk.TclError:
            if attempt == 2:
                raise
            time.sleep(0.2)
    if not os.getenv("VERGIL_SHOW_WINDOWS"):
        self.attributes("-alpha", 0.0)


tk.Tk.__init__ = _create


@pytest.fixture(autouse=True)
def forget_model_failures():
    GeminiBrain._failed.clear()
