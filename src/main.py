"""Arranque de Alfred en una consola de Windows."""

import logging
import sqlite3
import sys

from alfred import __version__
from alfred.assistant import Assistant
from alfred.cli import Console
from alfred.config import data_folder, load_settings
from alfred.logging_config import configurar_logging
from alfred.memory import Memory, StoreTooNew
from alfred.model import ModelError
from alfred.prompts import STYLES
from alfred.terminal import Terminal


def open_model(settings):
    """Conecta el proveedor. Sin clave, Alfred funciona solo con sus comandos locales."""
    if not settings.api_key:
        raise ModelError("Configura OPENAI_API_KEY en .env para conversar.")
    from alfred.llm import OpenAIModel  # El SDK solo se carga si hace falta.

    return OpenAIModel(settings.model, settings.api_key, settings.effort)


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # Un símbolo no representable no oculta la respuesta.
    folder = data_folder()
    try:
        configurar_logging(folder / "logs")
        settings = load_settings()
        memory = Memory(folder / "alfred.sqlite3")
    except StoreTooNew:
        print("Tus datos pertenecen a una versión más reciente de Alfred. Actualízalo para abrirlos.")
        return 1
    except (OSError, sqlite3.Error, UnicodeError):
        print("No pude iniciar Alfred. Revisa el acceso a los datos locales y el formato de .env.")
        return 1

    style = settings.style
    if style not in STYLES:
        print("ALFRED_ESTILO inválido. Usaré el estilo clásico.")
        style = "clasico"
    model = None
    try:
        try:
            model = open_model(settings)
        except ModelError as exc:
            print(f"Modo local. {exc}")
        logging.getLogger("alfred").info("Inicio de sesión (versión %s)", __version__)
        console = Console(Terminal())
        console.run(Assistant(memory, model, console, style))
    except KeyboardInterrupt:
        pass  # Segundo Ctrl+C seguido: se cierra sin mostrar un error.
    finally:
        memory.close()
        if model is not None:
            model.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
