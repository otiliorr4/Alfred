"""Configuración local. Las variables del proceso tienen prioridad sobre el archivo .env."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


@dataclass(frozen=True)
class Settings:
    model: str
    api_key: str = field(repr=False)
    style: str
    effort: str


def data_folder() -> Path:
    return Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "share") / "Alfred"


def load_settings(env_file: Path = ENV_FILE) -> Settings:
    config = dotenv_values(env_file, interpolate=False)

    def setting(name, default=""):
        return (os.getenv(name, config.get(name) or default) or "").strip()

    return Settings(
        model=setting("OPENAI_MODEL", "gpt-6-luna"),
        api_key=setting("OPENAI_API_KEY"),
        style=setting("ALFRED_ESTILO", "clasico").lower(),
        effort=setting("ALFRED_RAZONAMIENTO").lower(),
    )
