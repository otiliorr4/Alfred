from pathlib import PureWindowsPath
from subprocess import TimeoutExpired
from unittest.mock import Mock

import pytest

from alfred.interface import ALWAYS, SESSION, YES
from alfred.tools import PC_TOOLS, Action, Authorizer, Permission, Tool, catalog, execute
from alfred.tools.programs import abrir_programa
from alfred.tools.web_pages import abrir_pagina_web
from conftest import MATLAB

TOOLS = catalog(*PC_TOOLS)


def run(name, nombre, answer=YES):
    ask = Mock(return_value=answer)
    action = Action.parse(TOOLS[name], f'{{"nombre":"{nombre}"}}')
    return execute(action, Authorizer(ask).allows), ask


def sample(permission, result=None, evidence=lambda data: "hecho"):
    work = Mock(return_value=result or {})
    return Tool("ejemplo", "", work, permission, lambda: "Ejemplo", evidence), work


@pytest.mark.parametrize("nombre", ["matlab", "bloc_de_notas"])
def test_programa_autorizado_solo_reporta_evidencia(nombre, monkeypatch, launchers):
    monkeypatch.setenv("OPENAI_API_KEY", "privado")
    _, iniciar = launchers
    iniciar.return_value.wait.side_effect = TimeoutExpired("app", 0.25)
    resultado, preguntar = run("abrir_programa", nombre)
    preguntar.assert_called_once()
    iniciar.assert_called_once()
    assert "OPENAI_API_KEY" not in iniciar.call_args.kwargs["env"]
    assert iniciar.return_value.wait.call_args.kwargs["timeout"] == 0.25
    [ruta] = iniciar.call_args.args[0]
    assert PureWindowsPath(ruta).is_absolute()
    assert ruta == MATLAB if nombre == "matlab" else ruta.endswith(r"\System32\notepad.exe")
    assert resultado.ok and "sin verificar" in resultado.text
    assert resultado.data["resultado"]["estado"] == "solicitud_enviada"


def test_matlab_usa_la_version_instalada_mas_reciente(monkeypatch, launchers):
    """P3: actualizar MATLAB no debe exigir cambiar el código."""
    rutas = [MATLAB.replace("R2026b", version) for version in ("R2026b", "R2027a", "R2025a")]
    buscar = Mock(return_value=rutas)
    monkeypatch.setattr("alfred.tools.programs.glob.glob", buscar)
    run("abrir_programa", "matlab")
    assert "R2027a" in launchers[1].call_args.args[0][0]
    assert buscar.call_args.args[0].endswith(r"\MATLAB\R20[0-9][0-9][ab]\bin\matlab.exe")


def test_matlab_ausente_se_explica_sin_iniciar_nada(monkeypatch, launchers):
    monkeypatch.setattr("alfred.tools.programs.glob.glob", lambda patron: [])
    resultado, _ = run("abrir_programa", "matlab")
    assert not resultado.ok and "No encontré MATLAB" in resultado.text
    launchers[1].assert_not_called()


def test_programa_con_error_inmediato(launchers):
    launchers[1].return_value.wait.return_value = 1
    resultado, _ = run("abrir_programa", "matlab")
    assert resultado.data["codigo"] == "OPERACION_FALLIDA"


@pytest.mark.parametrize("error, codigo", [
    (OSError("privado"), "ERROR_SISTEMA"), (ValueError("privado"), "SOLICITUD_INVALIDA"),
    (RuntimeError("privado"), "ERROR_INTERNO"),
])
def test_errores_sin_detalles_privados(caplog, launchers, error, codigo):
    launchers[1].side_effect = error
    resultado, _ = run("abrir_programa", "matlab")
    assert resultado.data["codigo"] == codigo and not resultado.ok
    assert "privado" not in str(resultado) + caplog.text
    assert type(error).__name__ in caplog.text


@pytest.mark.parametrize("aceptada", [True, False])
def test_pagina_autorizada(aceptada, launchers):
    launchers[0].return_value = aceptada
    resultado, _ = run("abrir_pagina_web", "youtube")
    launchers[0].assert_called_once_with("https://www.youtube.com")
    assert resultado.ok is aceptada
    assert ("sin verificar" if aceptada else "rechazó") in resultado.text


@pytest.mark.parametrize("abrir", [abrir_programa, abrir_pagina_web])
def test_las_funciones_tampoco_aceptan_destinos_libres(abrir, launchers):
    """Segunda barrera, por si otro código las llamara sin pasar por el catálogo."""
    with pytest.raises(ValueError):
        abrir("powershell")
    launchers[0].assert_not_called()
    launchers[1].assert_not_called()


@pytest.mark.parametrize("respuesta", ["", None, "sí", True, ALWAYS, "CONFIRMAR"])
def test_sin_consentimiento_explicito_no_se_ejecuta(respuesta, launchers):
    resultado, _ = run("abrir_programa", "matlab", respuesta)
    launchers[1].assert_not_called()
    assert resultado.denied and resultado.data["codigo"] == "NO_AUTORIZADA"


@pytest.mark.parametrize("permission, answer, runs, asked", [
    (Permission.AUTOMATIC, "", True, 0),
    (Permission.OFFER, YES, True, 1), (Permission.OFFER, SESSION, False, 1),
    (Permission.SESSION, YES, True, 1), (Permission.SESSION, SESSION, True, 1),
    (Permission.ALWAYS, YES, True, 1), (Permission.ALWAYS, SESSION, False, 1),
    (None, YES, False, 0), ("automática", YES, False, 0),
])
def test_politica_de_permisos(permission, answer, runs, asked):
    """Una política desconocida se bloquea sin preguntar."""
    tool, work = sample(permission)
    ask = Mock(return_value=answer)
    execute(Action.parse(tool, "{}"), Authorizer(ask).allows)
    assert work.called is runs and ask.call_count == asked
    if asked:
        assert ask.call_args.args[0].strong is (permission is Permission.ALWAYS)


def test_un_fallo_al_describir_no_oculta_que_la_accion_ocurrio():
    tool, work = sample(Permission.AUTOMATIC, evidence=lambda data: data["inexistente"])
    resultado = execute(Action.parse(tool, "{}"), lambda action: True)
    work.assert_called_once()
    assert resultado.ok and "Realizada" in resultado.text
