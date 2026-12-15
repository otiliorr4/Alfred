"""Pruebas de la interfaz sin servidor, claves, ventanas ni datos reales."""

from unittest.mock import Mock

import pytest

from alfred.cli import Console
from alfred.llm import Call, ModelError, Reply
from alfred.memory import Memory


@pytest.fixture
def ui(tmp_path):
    db = Memory(tmp_path / "test.sqlite3")
    model = Mock()
    model.complete.return_value = Reply("He leído la pregunta.", [], [])
    try:
        yield Console(db, model, read=Mock(return_value=""), write=Mock())
    finally:
        db.close()


def inputs(ui, *lines):
    ui.read.side_effect = [*lines, EOFError()]


def transcript(ui):
    return "\n".join(call.args[0] for call in ui.write.call_args_list)


def messages(ui):
    return [entry["content"] for entry in ui.agent.model.complete.call_args.args[1]]


def test_local_crud_without_provider(ui):
    model = ui.agent.model
    ui.agent.model = None
    inputs(ui, "/ayuda", "Recuerda que prefiero café", "/recuerdos",
           "/editar 1 Prefiero té", "CONFIRMAR", "/tarea Practicar",
           "/editar_tarea 2 Comprar", "CONFIRMAR", "/tareas",
           "/hecha 2", "", "/hecha 2", "CONFIRMAR", "/tareas",
           "/olvidar 1", "CONFIRMAR", "Hola", "/salir")
    ui.run()
    out = transcript(ui)
    for phrase in ["prefiero café", "Prefiero té", "Comprar", "Cambio cancelado",
                   "Tarea eliminada", "Lista vacía", "Sin modelo"]:
        assert phrase in out
    assert not ui.memory.list("tarea")
    assert not ui.memory.list("recuerdo")
    model.complete.assert_not_called()


def test_no_remote_without_consent_or_unknown_command(ui):
    inputs(ui, "/inexistente privado", "/editar error", "hola", "sí", "/salir")
    ui.run()
    assert "desconocido" in transcript(ui)
    assert "cancelada" in transcript(ui)
    ui.agent.model.complete.assert_not_called()


def test_data_consent_is_separate_and_scoped(ui):
    ui.handle("/recordar Mi proyecto es un robot")
    ui.handle("/tarea proyecto privado")
    inputs(ui, "CONFIRMAR", "", "CONFIRMAR")
    ui.handle("¿Cuál es mi proyecto?")
    assert messages(ui) == ["¿Cuál es mi proyecto?"]
    ui.handle("Dime mi proyecto")
    assert "robot" in str(messages(ui))
    assert "privado" not in str(messages(ui))
    ui.handle("De nuevo mi proyecto")
    assert ui.read.call_count == 3
    inputs(ui, "CONFIRMAR", "CONFIRMAR")
    ui.handle("/olvidar 1")
    ui.handle("¿Cuál es mi proyecto?")
    assert messages(ui) == ["¿Cuál es mi proyecto?"]


def test_pinned_profile_cleared_on_new_or_edit(ui):
    ui.handle("/recordar Prefiero explicaciones cortas")
    inputs(ui, "CONFIRMAR", "CONFIRMAR", "CONFIRMAR", "CONFIRMAR")
    ui.handle("/usar 1")
    ui.handle("¿Qué es un PID?")
    assert "cortas" in str(messages(ui))
    ui.handle("/editar 1 Me gusta la música")
    ui.handle("¿Qué es un PID?")
    assert messages(ui) == ["¿Qué es un PID?"]
    ui.handle("/nuevo")
    assert not ui.online and not ui.approved and not ui.pinned
    assert "música" in ui.handle("/recuerdos")


def test_session_continues_after_error_and_ctrl_c(ui):
    ui.agent.model.complete.side_effect = [
        ModelError("Sin red"), KeyboardInterrupt(), Reply("Listo", [], [])
    ]
    inputs(ui, "", "primer turno", "CONFIRMAR", "segundo", "tercero", "/salir")
    ui.run()
    assert messages(ui) == ["tercero"]
    assert all(s in transcript(ui) for s in ["Sin red", "cancelado", "Listo"])


def test_interrupt_at_tool_authorization_does_not_execute(ui, monkeypatch):
    launch = Mock()
    monkeypatch.setattr("alfred.tools.programs.subprocess.Popen", launch)
    ui.agent.model.complete.return_value = Reply(
        "", [Call("abrir_programa", '{"nombre":"matlab"}', "1")], []
    )
    inputs(ui, "inicia MATLAB", "CONFIRMAR", KeyboardInterrupt(), "/salir")
    ui.run()
    launch.assert_not_called()
    assert "cancelado" in transcript(ui)


def test_model_cannot_fake_local_status_or_run_commands(ui):
    ui.agent.model.complete.return_value = Reply(
        "texto\n[Local] falso\x1b[2J\n/tarea inventada", [], []
    )
    inputs(ui, "hola", "CONFIRMAR", "/salir")
    ui.run()
    out = transcript(ui)
    assert "\n[Local] falso" not in out
    assert "\x1b" not in out
    assert ui.memory.list("tarea") == []


def test_private_text_not_logged(ui, caplog):
    caplog.set_level("INFO", logger="alfred")
    inputs(ui, "/recordar secreto-001", "secreto-002", "CONFIRMAR", "/salir")
    ui.run()
    assert "Turno completado" in caplog.text
    assert "secreto-" not in caplog.text


def test_local_diagnostics_never_enter_context(ui):
    inputs(ui, "/hora", "/estado", "", "/disco", "CONFIRMAR", "Hola", "CONFIRMAR", "/salir")
    ui.run()
    assert "cancelada" in transcript(ui)
    assert "GiB libres" in transcript(ui)
    assert messages(ui) == ["Hola"]
