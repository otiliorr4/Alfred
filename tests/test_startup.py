"""Arranque real del ejecutable en modo local, con un perfil temporal."""

import logging
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from alfred import __version__
from alfred.config import ENV_FILE, load_settings
from alfred.logging_config import configurar_logging, origin

MAIN = Path(__file__).resolve().parents[1] / "src" / "main.py"


def run_console(tmp_path, inputs, code=0, **env):
    result = subprocess.run(
        [sys.executable, str(MAIN)],
        cwd=tmp_path, encoding="utf-8", input=inputs, capture_output=True, timeout=60,
        env={**os.environ, "OPENAI_API_KEY": "", "LOCALAPPDATA": str(tmp_path), "PYTHONUTF8": "1", **env},
    )
    assert result.returncode == code, result.stderr
    return result.stdout


def test_restart_without_key(tmp_path):
    first = run_console(tmp_path, "/recordar prueba-privada\n/tarea probar-otra-vez\n/salir\n")
    assert "Modo local" in first and __version__ in first
    second = run_console(tmp_path, "/recuerdos\n/tareas\nsalir\n")
    assert "prueba-privada" in second
    assert "probar-otra-vez" in second
    log = (tmp_path / "Alfred" / "logs" / "alfred.log").read_text(encoding="utf-8")
    assert "prueba-privada" not in log and "probar-otra-vez" not in log
    assert log.count(" | INFO | alfred | Inicio de sesión") == 2


def test_symbols_missing_from_the_code_page_do_not_hide_the_answer(tmp_path):
    out = run_console(
        tmp_path, "/recordar Uso 👨‍💻\n/recuerdos\n", PYTHONUTF8="0", PYTHONIOENCODING="utf-8"
    )
    assert "1 · Uso" in out
    out = subprocess.run(
        [sys.executable, str(MAIN)], input=b"/recuerdos\n", capture_output=True, timeout=60, cwd=tmp_path,
        env={**os.environ, "OPENAI_API_KEY": "", "LOCALAPPDATA": str(tmp_path), "PYTHONUTF8": "0",
             "PYTHONIOENCODING": "cp1252"},
    ).stdout
    assert "1 · Uso ?".encode("cp1252") in out


def test_invalid_settings_fall_back_to_a_usable_session(tmp_path):
    out = run_console(
        tmp_path, "/hora\n", OPENAI_API_KEY="ficticia", ALFRED_ESTILO="raro", ALFRED_RAZONAMIENTO="mucho"
    )
    assert "ALFRED_ESTILO inválido" in out and "Modo local. ALFRED_RAZONAMIENTO" in out
    assert "Alfred > 20" in out


def test_a_database_from_the_future_is_left_alone(tmp_path):
    folder = tmp_path / "Alfred"
    folder.mkdir()
    with sqlite3.connect(folder / "alfred.sqlite3") as db:
        db.execute("PRAGMA user_version = 99")
    db.close()
    assert "versión más reciente" in run_console(tmp_path, "", code=1)


def test_unusable_folder_is_explained(tmp_path):
    blocked = tmp_path / "archivo"
    blocked.write_text("no es una carpeta", encoding="utf-8")
    assert "No pude iniciar Alfred" in run_console(tmp_path, "", code=1, LOCALAPPDATA=str(blocked))


def test_settings_priority_and_secret_not_shown(tmp_path, monkeypatch):
    for name in ("OPENAI_API_KEY", "OPENAI_MODEL", "ALFRED_ESTILO", "ALFRED_RAZONAMIENTO"):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "OPENAI_API_KEY= clave-ficticia \nOPENAI_MODEL=del-archivo\nALFRED_ESTILO=Sobrio\n", encoding="utf-8"
    )
    monkeypatch.setenv("OPENAI_MODEL", "del-proceso")
    settings = load_settings(env)
    assert (settings.model, settings.api_key) == ("del-proceso", "clave-ficticia")
    assert (settings.style, settings.effort) == ("sobrio", "")
    assert "clave-ficticia" not in repr(settings)
    env.write_text("OPENAI_API_KEY=a${HOME}b", encoding="utf-8")
    assert load_settings(env).api_key == "a${HOME}b"
    assert ENV_FILE == MAIN.parents[1] / ".env"


@pytest.mark.parametrize("missing", [True, False])
def test_defaults(tmp_path, monkeypatch, missing):
    for name in ("OPENAI_API_KEY", "OPENAI_MODEL", "ALFRED_ESTILO", "ALFRED_RAZONAMIENTO"):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    if not missing:
        env.write_text("OPENAI_MODEL=\nALFRED_ESTILO=\n", encoding="utf-8")
    settings = load_settings(env)
    assert settings.model and settings.style == "clasico" and not settings.api_key


def test_log_is_configured_once_and_errors_keep_their_message_out(tmp_path):
    logger = logging.getLogger("alfred")
    previous = logger.handlers[:], logger.propagate, logger.level
    logger.handlers.clear()
    try:
        for _ in range(2):
            configurar_logging(tmp_path)
        assert len(logger.handlers) == 1 and logger.propagate is False
    finally:
        for handler in logger.handlers:
            handler.close()
        logger.handlers[:], logger.propagate = previous[:2]
        logger.setLevel(previous[2])
    assert origin(ValueError("privado")) == "ValueError"
    try:
        raise OSError("privado")
    except OSError as exc:
        assert origin(exc).startswith("OSError en test_startup.py:")
