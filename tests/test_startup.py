"""Smoke test real del ejecutable en modo local con perfil temporal."""

import os
import subprocess
import sys
from pathlib import Path


def run_console(tmp_path, inputs):
    env = {
        **os.environ,
        "OPENAI_API_KEY": "",
        "LOCALAPPDATA": str(tmp_path),
        "PYTHONUTF8": "1",
    }
    script = Path(__file__).resolve().parents[1] / "src" / "main.py"
    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path, env=env, encoding="utf-8", input=inputs, capture_output=True,
        timeout=30, check=True,
    )
    return result.stdout


def test_restart_without_key(tmp_path):
    first = run_console(tmp_path, "/recordar prueba-privada\n/tarea probar-otra-vez\n/salir\n")
    assert "Modo local" in first
    second = run_console(tmp_path, "/recuerdos\n/tareas\n/salir\n")
    assert "prueba-privada" in second
    assert "probar-otra-vez" in second
    log = (tmp_path / "Alfred" / "logs" / "alfred.log").read_text(encoding="utf-8")
    assert "prueba-privada" not in log and "probar-otra-vez" not in log
    assert log.count("Inicio de sesión") == 2
