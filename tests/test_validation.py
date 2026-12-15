from unittest.mock import Mock

import pytest

from alfred.tools import ejecutar_herramienta
from alfred.tools.validation import validar_argumentos


@pytest.mark.parametrize(("accion", "opcion"), [
    ("abrir_programa", "matlab"), ("abrir_pagina_web", "youtube"),
])
def test_opcion_valida(accion, opcion):
    assert validar_argumentos(accion, '{"nombre":"' + opcion + '"}') == {"nombre": opcion}


@pytest.mark.parametrize(("accion", "args"), [
    ("abrir_programa", '{"nombre":"powershell"}'),
    ("abrir_programa", '{"nombre":"matlab","nombre":"bloc_de_notas"}'),
    ("abrir_programa", '{"nombre":"matlab","extra":true}'),
    ("abrir_programa", '{"nombre":12}'),
    ("abrir_programa", '{}'),
    ("abrir_pagina_web", '{"nombre":"https://github.com"}'),
    ("obtener_fecha_hora", '{"nombre":"matlab"}'),
    ("obtener_estado_pc", '[]'),
    ("obtener_estado_pc", '{'),
    ("obtener_estado_pc", '[' * 2000),
    ("obtener_estado_pc", None),
    ("desconocida", '{}'),
])
def test_rechazo_antes_de_pedir_permiso(accion, args):
    confirmar = Mock(return_value=True)
    with pytest.raises(ValueError):
        validar_argumentos(accion, args)
    resultado = ejecutar_herramienta(accion, args, confirmar)
    confirmar.assert_not_called()
    assert resultado["codigo"] == "VALIDACION_FALLIDA"


def test_nombre_externo_no_aparece_en_registros(caplog):
    ejecutar_herramienta("privado\nentrada inventada", "{}")
    assert "privado" not in caplog.text
