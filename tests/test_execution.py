from pathlib import PureWindowsPath
from subprocess import TimeoutExpired
from unittest.mock import Mock, patch

import pytest

from alfred.tools import ejecutar_herramienta
from alfred.tools.permissions import autorizado


@pytest.mark.parametrize("nombre", ["matlab", "bloc_de_notas"])
def test_programa_autorizado_solo_reporta_evidencia(nombre, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "privado")
    confirmar = Mock(return_value=True)
    with patch("alfred.tools.programs.subprocess.Popen") as iniciar:
        iniciar.return_value.wait.side_effect = TimeoutExpired("app", 0.25)
        respuesta = ejecutar_herramienta(
            "abrir_programa", '{"nombre":"' + nombre + '"}', confirmar
        )
    confirmar.assert_called_once()
    assert nombre in confirmar.call_args.args[0]
    iniciar.assert_called_once()
    assert "OPENAI_API_KEY" not in iniciar.call_args.kwargs["env"]
    [ruta] = iniciar.call_args.args[0]
    assert PureWindowsPath(ruta).is_absolute()
    if nombre == "matlab":
        assert ruta == r"C:\Program Files\MATLAB\R2026b\bin\matlab.exe"
    else:
        assert ruta.endswith(r"\System32\notepad.exe")
    assert respuesta["ok"] is True
    assert respuesta["resultado"]["estado"] == "solicitud_enviada"
    assert "sin verificar" in respuesta["resultado"]["verificacion"]


def test_programa_con_error_inmediato():
    with patch("alfred.tools.programs.subprocess.Popen") as iniciar:
        iniciar.return_value.wait.return_value = 1
        respuesta = ejecutar_herramienta(
            "abrir_programa", '{"nombre":"matlab"}', lambda _: True
        )
    assert respuesta["codigo"] == "OPERACION_FALLIDA"


def test_error_de_sistema_sin_detalles_privados(caplog):
    with patch("alfred.tools.programs.subprocess.Popen", side_effect=OSError("privado")):
        respuesta = ejecutar_herramienta(
            "abrir_programa", '{"nombre":"matlab"}', lambda _: True
        )
    assert respuesta["ok"] is False
    assert respuesta["codigo"] == "ERROR_SISTEMA"
    assert "privado" not in str(respuesta) + caplog.text


@pytest.mark.parametrize("aceptada", [True, False])
def test_pagina_autorizada(aceptada):
    with patch("alfred.tools.web_pages.webbrowser.open", return_value=aceptada) as abrir:
        respuesta = ejecutar_herramienta(
            "abrir_pagina_web", '{"nombre":"youtube"}', lambda _: True
        )
    abrir.assert_called_once_with("https://www.youtube.com")
    assert respuesta["ok"] is aceptada
    if aceptada:
        assert "sin verificar" in respuesta["resultado"]["verificacion"]
    else:
        assert respuesta["codigo"] == "OPERACION_FALLIDA"


@pytest.mark.parametrize("confirmar", [None, lambda _: False, lambda _: "sí", Mock(side_effect=EOFError)])
def test_sin_consentimiento_explicito_no_se_ejecuta(confirmar):
    with patch("alfred.tools.programs.subprocess.Popen") as iniciar:
        respuesta = ejecutar_herramienta("abrir_programa", '{"nombre":"matlab"}', confirmar)
    iniciar.assert_not_called()
    assert respuesta["ok"] is False
    assert respuesta["codigo"] == "CONFIRMACION_RECHAZADA"


def test_sin_politica_se_bloquea():
    confirmar = Mock(return_value=True)
    assert not autorizado(None, "acción", confirmar)
    confirmar.assert_not_called()
