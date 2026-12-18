"""Entrada de la ventana de voz de Alfred y preparación de modelos locales."""
import argparse
import logging

from alfred.config import data_folder
from alfred.logging_config import configurar_logging, origin
from alfred.voice.modelo import default_model, prepare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    opciones = parser.add_mutually_exclusive_group()
    opciones.add_argument("--descargar", action="store_true",
                          help="Descarga Whisper y Serena desde Hugging Face (Small por defecto).")
    opciones.add_argument("--verificar", action="store_true", help="Comprueba los modelos sin red.")
    parser.add_argument("--modelo", choices=("small", "base"),
                        help="Dictado local. Small con glosario o Base sin pistas.")
    args = parser.parse_args()
    if args.descargar or args.verificar:
        try:
            return 0 if prepare(args.descargar, args.modelo or "small") else 1
        except (OSError, ValueError) as exc:
            print(f"No se pudieron preparar los modelos ({type(exc).__name__}). Consulta docs/VOZ.md.")
            return 1

    try:
        configurar_logging(data_folder() / "logs" / "voz")
    except OSError:
        print("No se pudo abrir el registro local de voz.")
    try:
        from alfred.voice.ventana import iniciar
        iniciar(args.modelo or default_model())
    except Exception as exc:
        logging.getLogger("alfred.voice").error("Inicio: %s", origin(exc))
        print("No pude iniciar la voz. Revisa Tcl/Tk y requirements-voice.txt.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
