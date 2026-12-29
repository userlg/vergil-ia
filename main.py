"""Vergil IA: panel de control, o ejecución desde la terminal con --cli."""
import argparse
import sys

from src.dpi import set_dpi_awareness
from src.engines import ENGINES


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # la consola de Windows no siempre admite ✔ o «ñ»
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Vergil IA")
    parser.add_argument("--cli", action="store_true", help="ejecutar sin panel")
    parser.add_argument("--real", action="store_true", help="mover ratón y teclado (sin esto es simulación)")
    parser.add_argument("--solicitud", type=int, choices=(1, 2), default=1)
    parser.add_argument("--imprevisto", action="store_true", help="provocar un aviso emergente")
    parser.add_argument("--motor", choices=ENGINES, default="gemini", help="IA que planifica y verifica")
    parser.add_argument("--medir", action="store_true", help="medir puntería, verificación y tiempos del motor")
    args = parser.parse_args()
    set_dpi_awareness()

    if args.medir:
        from src.measure import measure
        measure(args.motor)
        return 0

    if not args.cli:
        from src.panel import Panel
        Panel(args.motor).mainloop()
        return 0

    from src.runner import run_demo
    result, _ = run_demo(request_id=args.solicitud, real=args.real, surprise=args.imprevisto, engine=args.motor)
    return 0 if result.status in ("ok", "dry_run") else 1


if __name__ == "__main__":
    raise SystemExit(main())
