"""Arranque de Alfred para una cuenta local de Windows."""

import logging
import os
import sqlite3
from pathlib import Path

from dotenv import dotenv_values

from alfred.cli import Console
from alfred.llm import ModelError, OpenAIModel
from alfred.logging_config import configurar_logging
from alfred.memory import Memory
from alfred.prompts import STYLES


def main():
    folder = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "share") / "Alfred"
    try:
        configurar_logging(folder / "logs")
        config = dotenv_values(Path(__file__).resolve().parents[1] / ".env", interpolate=False)
        memory = Memory(folder / "alfred.sqlite3")
    except (OSError, sqlite3.Error, UnicodeError):
        print("No pude iniciar Alfred. Revisa el acceso a los datos locales y el formato de .env.")
        return 1

    def setting(name, default=""):
        return (os.getenv(name, config.get(name) or default) or "").strip()

    style = setting("ALFRED_ESTILO", "clasico")
    if style not in STYLES:
        print("ALFRED_ESTILO inválido. Usaré el estilo clásico.")
        style = "clasico"
    model = None
    try:
        try:
            model = OpenAIModel(setting("OPENAI_MODEL", "gpt-6-luna"), setting("OPENAI_API_KEY"))
        except ModelError as exc:
            print(f"Modo local. {exc}")
        logging.getLogger("alfred").info("Inicio de sesión")
        Console(memory, model, style).run()
    finally:
        memory.close()
        if model is not None:
            model.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
