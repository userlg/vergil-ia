"""Contratos tipados entre el modelo y el agente."""
from typing import Literal

from pydantic import BaseModel, Field


class Action(BaseModel):
    action: Literal["fill", "click"] = Field(description="fill: clic en un campo y escribir; click: pulsar un botón")
    label: str = Field(description="Etiqueta visible del control")
    value: str = Field(default="", description="Texto a escribir si action es fill")
    expect: str = Field(default="", description="Qué debe verse después del paso")


class Actions(BaseModel):
    steps: list[Action]


class Box(BaseModel):
    label: str
    box_2d: list[int] = Field(min_length=4, max_length=4,
                              description="Caja del control [ymin, xmin, ymax, xmax], normalizada 0-1000")


class Boxes(BaseModel):
    boxes: list[Box]


class Step(Action):
    box_2d: list[int] = Field(min_length=4, max_length=4)

    @property
    def center(self) -> tuple[int, int]:
        """(x, y) en 0-1000. Se pide una caja porque Gemini la sitúa con mucha más precisión que un punto."""
        ymin, xmin, ymax, xmax = self.box_2d
        return (xmin + xmax) // 2, (ymin + ymax) // 2


class Plan(BaseModel):
    steps: list[Step]


class Verdict(BaseModel):
    ok: bool
    reason: str


def to_pixels(x: int, y: int, rect: tuple[int, int, int, int]) -> tuple[int, int]:
    """Convierte coordenadas 0-1000 a píxeles de pantalla dentro de rect=(left, top, width, height)."""
    if not (0 <= x <= 1000 and 0 <= y <= 1000):
        raise ValueError(f"coordenadas fuera de la ventana: ({x}, {y})")
    left, top, width, height = rect
    return left + min(width - 1, x * width // 1000), top + min(height - 1, y * height // 1000)
