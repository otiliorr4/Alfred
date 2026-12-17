"""Entrada de la ventana de voz de Alfred y preparación de modelos locales."""
import argparse

from alfred.voice.modelo import prepare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    opciones = parser.add_mutually_exclusive_group()
    opciones.add_argument("--descargar", action="store_true",
                          help="Descarga desde Hugging Face los dos modelos de voz (unos 550 MB).")
    opciones.add_argument("--verificar", action="store_true", help="Comprueba los modelos sin red.")
    args = parser.parse_args()
    if args.descargar or args.verificar:
        try:
            return 0 if prepare(args.descargar) else 1
        except (OSError, ValueError) as exc:
            print(f"No se pudieron preparar los modelos ({type(exc).__name__}). Consulta docs/VOZ.md.")
            return 1

    try:
        from alfred.voice.ventana import iniciar
    except ModuleNotFoundError as exc:
        print(f"Falta {exc.name}. Revisa Tcl/Tk e instala requirements-voice.txt.")
        return 1
    iniciar()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
