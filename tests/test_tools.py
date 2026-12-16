from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from alfred.model import Call
from alfred.planning import decompose
from alfred.tools import PC_TOOLS, Action, Param, Permission, Tool, catalog, execute

TOOLS = catalog(*PC_TOOLS)


def consult(name):
    return execute(Action.parse(TOOLS[name], "{}"), lambda action: True)


def test_el_catalogo_describe_cada_herramienta():
    for name, tool in TOOLS.items():
        spec = tool.spec()
        assert spec.name == name and spec.parameters["additionalProperties"] is False
        effect = name.startswith("abrir_")
        assert tool.permission is (Permission.SESSION if effect else Permission.AUTOMATIC)
    assert "MATLAB" in TOOLS["abrir_programa"].description
    assert "matlab" in TOOLS["abrir_programa"].spec().parameters["properties"]["nombre"]["enum"]


def test_no_hay_dos_herramientas_con_el_mismo_nombre():
    with pytest.raises(ValueError):
        catalog(*PC_TOOLS, PC_TOOLS[0])


def test_cada_destino_tiene_nombre_legible():
    for tool in TOOLS.values():
        for param in tool.params:
            for choice in param.choices:
                action = Action.parse(tool, f'{{"nombre":"{choice}"}}')
                assert action.label().startswith("Abrir ") and "_" not in action.label()
                assert tool.question(nombre=choice).startswith("¿Abro ")


def test_obtener_espacio_disco_sin_rutas():
    disco = SimpleNamespace(total=7 * 1024**3, free=1024**3)
    with patch("alfred.tools.system_info.disk_usage", return_value=disco):
        resultado = consult("obtener_espacio_disco")
    assert resultado.data["resultado"] == {"total_gib": 7, "libre_gib": 1}
    assert resultado.text == "1.0 GiB libres de 7.0 GiB"


@pytest.mark.parametrize("nivel, texto", [(None, "batería sin lectura"), (81, "batería 81 %")])
def test_obtener_estado(nivel, texto):
    with patch("alfred.tools.system_info.psutil") as pc:
        pc.cpu_percent.return_value = 12
        pc.virtual_memory.return_value = SimpleNamespace(
            total=8 * 1024**3, available=2 * 1024**3, percent=75
        )
        pc.sensors_battery.return_value = nivel and SimpleNamespace(percent=nivel)
        resultado = consult("obtener_estado_pc")
    assert resultado.data["resultado"]["ram_disponible_gib"] == 2
    assert resultado.text == f"CPU 12 %, RAM 75 % (2.0 GiB libres), {texto}"


def test_fecha_local():
    resultado = consult("obtener_fecha_hora")
    datetime.fromisoformat(resultado.data["resultado"]["fecha_hora_local"])


# Planes y comparación de acciones


def ejemplo(*params, permission=Permission.SESSION):
    return Tool("ejemplo", "", lambda **_: {}, permission, lambda **_: "", lambda _: "", params=params)


def test_un_nombre_libre_no_entra_en_un_plan():
    """Un paso solo puede llevar destinos enumerados, aunque el parámetro se llame igual."""
    tools = catalog(*PC_TOOLS, ejemplo(Param("nombre")))
    steps = '{"pasos":[{"accion":"obtener_fecha_hora","nombre":null},{"accion":"ejemplo","nombre":"libre"}]}'
    with pytest.raises(ValueError, match="plan"):
        decompose(Call("ejecutar_plan", steps, "1"), tools)


def test_una_propuesta_no_entra_en_un_plan():
    """Una propuesta es opcional y un «no» detendría los pasos que la persona sí pidió."""
    tools = catalog(*PC_TOOLS, ejemplo(permission=Permission.OFFER))
    steps = '{"pasos":[{"accion":"obtener_fecha_hora","nombre":null},{"accion":"ejemplo","nombre":null}]}'
    with pytest.raises(ValueError, match="plan"):
        decompose(Call("ejecutar_plan", steps, "1"), tools)


def test_el_orden_de_los_argumentos_no_cambia_la_accion():
    tool = ejemplo(Param("a", int), Param("b"))
    first, second = (Action.parse(tool, raw) for raw in ('{"a":1,"b":"x"}', '{ "b" : " x", "a": 1 }'))
    assert first == second and first.key == second.key


# Validación de argumentos


@pytest.mark.parametrize(("name", "raw"), [
    ("abrir_programa", '{"nombre":"powershell"}'),
    ("abrir_programa", '{"nombre":"matlab","nombre":"bloc_de_notas"}'),
    ("abrir_programa", '{"nombre":"matlab","extra":true}'),
    ("abrir_programa", '{"nombre":12}'),
    ("abrir_programa", '{"nombre":["matlab"]}'),
    ("abrir_programa", "{}"),
    ("abrir_pagina_web", '{"nombre":"https://github.com"}'),
    ("obtener_fecha_hora", '{"nombre":"matlab"}'),
    ("obtener_estado_pc", "[]"),
    ("obtener_estado_pc", "{"),
    ("obtener_estado_pc", "[" * 4000),
    ("obtener_estado_pc", '{"a":' * 1000),
    ("obtener_estado_pc", " " * 5000 + "{}"),
    ("obtener_estado_pc", None),
    ("desconocida", "{}"),
    ([], "{}"),
])
def test_argumentos_rechazados(name, raw):
    with pytest.raises(ValueError) as error:
        decompose(Call(name, raw, "1"), TOOLS)
    assert "powershell" not in str(error.value) and "github.com" not in str(error.value)


@pytest.mark.parametrize("param, value, expected", [
    (Param("x", int, low=0, high=180), 180, 180),
    (Param("x", int, low=0, high=180), 0, 0),
    (Param("x", float, low=0, high=1), 1, 1.0),
    (Param("x", bool), False, False),
    (Param("x", optional=True), None, None),
    (Param("x", choices=("a", "b"), optional=True), None, None),
    (Param("x", limit=5), "  hola ", "hola"),
])
def test_valores_aceptados(param, value, expected):
    result = param.parse(value)
    assert result == expected and type(result) is type(expected)


@pytest.mark.parametrize("param, value", [
    (Param("x", int, low=0, high=180), 181), (Param("x", int), True), (Param("x", int), 1.0),
    (Param("x", float), "1"), (Param("x", float), float("nan")), (Param("x", float), float("inf")),
    (Param("x", float), 10**400), (Param("x", float, high=1), 1.01), (Param("x", bool), 1),
    (Param("x"), None), (Param("x", limit=3), "hola"), (Param("x"), "a\nb"), (Param("x", choices=("a",)), "A"),
])
def test_valores_rechazados(param, value):
    with pytest.raises(ValueError):
        param.parse(value)
