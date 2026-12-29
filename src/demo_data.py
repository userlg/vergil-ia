"""Datos ficticios de la demo y comprobación del resultado sin IA.

Los valores esperados solo los usa la comprobación final: nunca se envían al modelo.
"""
import re
import unicodedata

FIELDS = [
    ("nombre", "Nombre del cliente"),
    ("telefono", "Teléfono"),
    ("direccion", "Dirección de la obra"),
    ("tipo", "Tipo de reforma"),
    ("superficie", "Superficie (m², solo número)"),
    ("presupuesto", "Presupuesto máximo (€, solo número)"),
    ("inicio", "Mes de inicio"),
]

REQUESTS = {
    1: {
        "texto": (
            "Hola, soy Marta Ejemplo.\n\n"
            "Quiero reformar el baño de mi piso, en la\n"
            "Calle de Prueba 12, Villa Ficticia.\n"
            "Son unos 6 m² y mi presupuesto máximo es de\n"
            "4500 euros. Me gustaría empezar en marzo.\n\n"
            "Mi teléfono es el 600 000 000.\n\nGracias."
        ),
        "esperado": {
            "nombre": "Marta Ejemplo", "telefono": "600000000",
            "direccion": "Calle de Prueba 12", "tipo": "baño",
            "superficie": "6", "presupuesto": "4500", "inicio": "marzo",
        },
    },
    2: {
        "texto": (
            "Buenos días:\n\n"
            "Les escribe Pablo Muestra (teléfono 611 111 111).\n"
            "Necesito renovar la cocina de la casa de\n"
            "Avenida Inventada 7, Villa Ficticia.\n"
            "Mide 11 m². Podría gastar como mucho 9800 euros\n"
            "y querría comenzar en mayo.\n\nUn saludo."
        ),
        "esperado": {
            "nombre": "Pablo Muestra", "telefono": "611111111",
            "direccion": "Avenida Inventada 7", "tipo": "cocina",
            "superficie": "11", "presupuesto": "9800", "inicio": "mayo",
        },
    },
}

MAX_REQUESTS = 100
_NAMES = ("Lucía", "Andrés", "Noelia", "Héctor", "Irene", "Samuel", "Nuria", "Óscar", "Paula", "Rubén")
_SURNAMES = ("Modelo", "Plantilla", "Borrador", "Ensayo", "Simulado", "Inventado", "Figurado", "Ficticio",
             "Supuesto", "Imaginario")
_STREETS = ("Calle del Ejemplo", "Avenida de Muestra", "Plaza Supuesta", "Paseo del Ensayo", "Calle Imaginaria")
_WORKS = (("baño", "el baño"), ("cocina", "la cocina"), ("salón", "el salón"), ("terraza", "la terraza"))
_MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "septiembre", "octubre", "noviembre")


def _generated(n: int) -> dict:
    """Solicitud ficticia número n. Sin azar: la misma n da siempre los mismos datos."""
    name = f"{_NAMES[n % len(_NAMES)]} {_SURNAMES[(n // len(_NAMES) + n) % len(_SURNAMES)]}"
    phone = f"6{n % 10}{n % 10} {n:03d} {(n * 7) % 1000:03d}"
    street = f"{_STREETS[n % len(_STREETS)]} {n}"
    work, with_article = _WORKS[n % len(_WORKS)]
    area, budget = 4 + n % 17, 3000 + (n % 23) * 500
    month = _MONTHS[n % len(_MONTHS)]
    return {
        "texto": (f"Hola, soy {name}.\n\nQuiero reformar {with_article} de mi casa, en la\n"
                  f"{street}, Villa Ficticia.\nSon unos {area} m² y mi presupuesto máximo es de\n"
                  f"{budget} euros. Me gustaría empezar en {month}.\n\nMi teléfono es el {phone}.\n\nGracias."),
        "esperado": {"nombre": name, "telefono": phone.replace(" ", ""), "direccion": street, "tipo": work,
                     "superficie": str(area), "presupuesto": str(budget), "inicio": month},
    }


REQUESTS.update({n: _generated(n) for n in range(3, MAX_REQUESTS + 1)})

_NUMERIC = {"telefono", "superficie", "presupuesto"}


def _normalize(field: str, value: str) -> str:
    value = unicodedata.normalize("NFC", str(value)).casefold()
    if field in _NUMERIC:
        return re.sub(r"\D", "", value)
    return " ".join(re.sub(r"[^\w\s]", " ", value).split())


def check_record(record: dict, request_id: int) -> list[str]:
    """Devuelve la lista de diferencias; vacía si el registro es correcto."""
    errors = []
    for field, expected in REQUESTS[request_id]["esperado"].items():
        got = _normalize(field, record.get(field, ""))
        want = _normalize(field, expected)
        ok = got == want if field in _NUMERIC else f" {want} " in f" {got} "
        if not ok:
            errors.append(f"{field}: esperado «{expected}», guardado «{record.get(field, '')}»")
    return errors
