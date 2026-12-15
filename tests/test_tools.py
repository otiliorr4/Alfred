from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from alfred.tools import TOOL_DEFINITIONS, ejecutar_herramienta
from alfred.tools.registry import TOOLS


def test_los_esquemas_corresponden_al_catalogo():
    assert {item["name"] for item in TOOL_DEFINITIONS} == set(TOOLS)
    for item in TOOL_DEFINITIONS:
        assert item["strict"]
        assert item["parameters"]["additionalProperties"] is False
        if item["name"] == "abrir_programa":
            assert "MATLAB" in item["description"]
            assert "matlab" in item["parameters"]["properties"]["nombre"]["enum"]


@pytest.mark.parametrize(("accion", "args", "destino"), [
    ("abrir_pagina_web", '{"nombre":"github"}', "web_pages.webbrowser.open"),
    ("obtener_estado_pc", "{}", "system_info.psutil.cpu_percent"),
    ("obtener_espacio_disco", "{}", "system_info.disk_usage"),
])
def test_denegado_por_defecto(accion, args, destino):
    with patch("alfred.tools." + destino) as funcion:
        respuesta = ejecutar_herramienta(accion, args)
    assert respuesta["codigo"] == "CONFIRMACION_RECHAZADA"
    funcion.assert_not_called()


def test_obtener_espacio_disco_sin_rutas():
    disco = SimpleNamespace(total=7 * 1024**3, free=1024**3)
    with patch("alfred.tools.system_info.disk_usage", return_value=disco):
        respuesta = ejecutar_herramienta("obtener_espacio_disco", "{}", lambda _: True)
    assert respuesta["resultado"] == {"total_gib": 7, "libre_gib": 1}


def test_obtener_estado_sin_bateria():
    with patch("alfred.tools.system_info.psutil") as pc:
        pc.cpu_percent.return_value = 12
        pc.virtual_memory.return_value = SimpleNamespace(
            total=8 * 1024**3, available=2 * 1024**3, percent=75
        )
        pc.sensors_battery.return_value = None
        respuesta = ejecutar_herramienta("obtener_estado_pc", "{}", lambda _: True)
    assert respuesta["resultado"]["bateria_porcentaje"] is None
    assert respuesta["resultado"]["ram_disponible_gib"] == 2


def test_fecha_local_sin_permiso():
    respuesta = ejecutar_herramienta("obtener_fecha_hora", "{}")
    datetime.fromisoformat(respuesta["resultado"]["fecha_hora_local"])
