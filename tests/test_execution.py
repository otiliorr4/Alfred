from unittest.mock import patch

from alfred.tools import register_default_tools
from alfred.tools.execution import ejecutar_herramienta


def test_error_al_abrir_programa():
    register_default_tools()

    with patch(
        "alfred.tools.programs.subprocess.Popen",
        side_effect=OSError("Fallo simulado")
    ):
        resultado = ejecutar_herramienta(
            "abrir_programa",
            '{"nombre": "bloc_de_notas"}'
        )

    assert resultado["ok"] is False
    assert resultado["codigo"] == "ERROR_SISTEMA"
    assert resultado["error"] == (
        "El sistema operativo no pudo completar la acción."
    )
def test_error_al_abrir_pagina_web():
    register_default_tools()

    with patch(
        "alfred.tools.web_pages.webbrowser.open",
        return_value=False
    ):
        resultado = ejecutar_herramienta(
            "abrir_pagina_web",
            '{"nombre": "youtube"}'
        )

    assert resultado["ok"] is False
    assert resultado["codigo"] == "OPERACION_FALLIDA"
    assert resultado["error"] == (
        "No se pudo completar la operación solicitada."
    )
def test_abrir_programa_exitosamente():
    register_default_tools()

    with patch(
        "alfred.tools.programs.subprocess.Popen"
    ) as iniciar_programa:

        resultado = ejecutar_herramienta(
            "abrir_programa",
            '{"nombre": "bloc_de_notas"}'
        )

    assert resultado["ok"] is True
    assert resultado["resultado"] == (
        "Se solicitó abrir: bloc_de_notas"
    )

    iniciar_programa.assert_called_once_with(
        ["notepad.exe"]
    )

def test_bloquea_herramienta_sin_confirmacion():
    register_default_tools()

    with patch.dict(
        "alfred.tools.permissions.CONFIRMACIONES",
        {"abrir_programa": True}
    ):
        with patch(
            "alfred.tools.execution.solicitar_confirmacion",
            return_value=False
        ) as confirmar:
            with patch(
                "alfred.tools.programs.subprocess.Popen"
            ) as iniciar_programa:

                resultado = ejecutar_herramienta(
                    "abrir_programa",
                    '{"nombre": "bloc_de_notas"}'
                )

    assert resultado["ok"] is False
    assert resultado["codigo"] == "CONFIRMACION_RECHAZADA"

    confirmar.assert_called_once()
    iniciar_programa.assert_not_called()

def test_ejecuta_herramienta_con_confirmacion():
    register_default_tools()

    with patch.dict(
        "alfred.tools.permissions.CONFIRMACIONES",
        {"abrir_programa": True}
    ):
        with patch(
            "alfred.tools.execution.solicitar_confirmacion",
            return_value=True
        ) as confirmar:
            with patch(
                "alfred.tools.programs.subprocess.Popen"
            ) as iniciar_programa:

                resultado = ejecutar_herramienta(
                    "abrir_programa",
                    '{"nombre": "bloc_de_notas"}'
                )

    assert resultado["ok"] is True
    assert resultado["resultado"] == "Se solicitó abrir: bloc_de_notas"

    confirmar.assert_called_once_with(
        "abrir_programa con parámetros: {'nombre': 'bloc_de_notas'}"
    )

    iniciar_programa.assert_called_once_with(["notepad.exe"])

def test_bloquea_herramienta_sin_politica():
    register_default_tools()

    with patch.dict(
        "alfred.tools.permissions.CONFIRMACIONES",
        {},
        clear=True
    ):
        with patch(
            "alfred.tools.programs.subprocess.Popen"
        ) as iniciar_programa:

            resultado = ejecutar_herramienta(
                "abrir_programa",
                '{"nombre": "bloc_de_notas"}'
            )

    assert resultado["ok"] is False
    assert resultado["codigo"] == "POLITICA_NO_DEFINIDA"

    iniciar_programa.assert_not_called()


def test_abrir_matlab_exitosamente():
    register_default_tools()

    with patch(
        "alfred.tools.programs.subprocess.Popen"
    ) as iniciar_programa:

        resultado = ejecutar_herramienta(
            "abrir_programa",
            '{"nombre": "matlab"}'
        )

    assert resultado["ok"] is True
    assert resultado["resultado"] == "Se solicitó abrir: matlab"

    iniciar_programa.assert_called_once_with(
        [r"C:\Program Files\MATLAB\R2026b\bin\matlab.exe"]
    )

