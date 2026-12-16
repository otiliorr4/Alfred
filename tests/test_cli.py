"""Consola completa con una terminal simulada, sin servidor, claves ni datos reales."""

import sqlite3

import pytest

from alfred.assistant import Assistant
from alfred.cli import HELP, NOT_TYPED, Console
from alfred.interface import YES, Question
from alfred.model import ModelError, Reply, Usage
from conftest import APP, DONE, WEB, FakeModel, plan, request


class ScriptedTerminal:
    """Entrega líneas de un guion. Una pregunta consume la siguiente, como en la terminal real."""

    interactive = True

    def __init__(self, *lines):
        self.lines = list(lines)
        self.output = []
        self.prompts = []
        self.statuses = []

    def _next(self, prompt):
        self.prompts.append(prompt)
        line = self.lines.pop(0) if self.lines else EOFError()
        if isinstance(line, BaseException):
            raise line
        return line

    read_message = _next
    read_answer = _next

    def write(self, text):
        self.output.append(text)

    def status(self, text):
        self.statuses.append(text)

    @property
    def text(self):
        return "\n".join(self.output)


@pytest.fixture
def talk(memory):
    """Ejecuta una sesión completa y devuelve la terminal y el núcleo."""

    def run(*lines, script=(), model=True, consent=True):
        if consent:
            memory.set_state("consentimiento", "OpenAI")
        terminal = ScriptedTerminal(*lines)
        console = Console(terminal)
        alfred = Assistant(memory, FakeModel(*script) if model else None, console)
        console.run(alfred)
        return terminal, alfred

    return run


def test_local_crud_without_provider(talk, memory):
    terminal, _ = talk(
        "/ayuda", "Recuerda que prefiero café", "/recuerdos", "/editar 1 Prefiero té", "/recuerdos",
        "/tarea Practicar", "/editar_tarea 2 Comprar", "/tareas", "/hecha 2", "/tareas",
        "/olvidar 1", "", "/olvidar 1", "s", "/recuerdos", "Hola", "/salir", model=False,
    )
    for phrase in [
        HELP, "prefiero café  (sin decidir", "Antes decía: prefiero café", "Prefiero té", "2 · Comprar",
        "Pendiente 2 actualizado. Antes decía: Practicar", "Terminado: Comprar", "No hay pendientes",
        "Se conserva", "Recuerdo 1 eliminado",
        "Todavía no hay recuerdos", "No hay un modelo configurado",
    ]:
        assert phrase in terminal.text
    assert memory.list("tarea") == memory.list("recuerdo") == []


def test_ordinary_commands_do_not_ask_for_confirmation(talk):
    """P2-4: escribir el comando ya expresa la intención."""
    terminal, _ = talk(
        "/hora", "/estado", "/disco", "/tarea Uno", "/editar_tarea 1 Dos", "/hecha 1", model=False
    )
    assert set(terminal.prompts) == {"Tú > "}
    assert "GiB libres" in terminal.text


def test_help_lists_every_command():
    commands = set(Console(None)._commands) - {"/ayuda", "/usar"}  # «/usar» es un sinónimo de la v0.2
    assert all(command in HELP for command in commands)


@pytest.mark.parametrize("line, reason", [
    ("/inexistente privado", "Comando desconocido"), ("/editar error", "texto nuevo"),
    ("/editar 1", "texto nuevo"), ("/editar x texto", "identificador numérico"),
    ("/editar 99 texto", "No existe"), ("/olvidar uno", "identificador numérico"), ("/olvidar 99", "No existe"),
    ("/hecha ²", "identificador numérico"), ("/hecha " + "9" * 30, "identificador numérico"),
    ("/compartir", "identificador numérico"), ("/privado 99", "No existe"), ("/recordar", "400 caracteres"),
    ("/privacidad todo", "/privacidad revocar"),
])
def test_command_mistakes_explain_themselves_and_send_nothing(talk, line, reason):
    terminal, alfred = talk(line, "/salir")
    assert len(terminal.output) == 2 and reason in terminal.output[-1]
    assert alfred.model.requests == []


@pytest.mark.parametrize("answer, sent", [
    ("s", 1), ("S", 1), ("sí", 1), ("si", 1), ("siempre", 1), ("", 0), ("n", 0), ("no", 0),
    ("sí, pero luego", 0), ("CONFIRMAR", 0),
])
def test_permission_to_chat_accepts_plain_words(talk, answer, sent):
    """La v0.2 exigía escribir CONFIRMAR y «sí» cancelaba en silencio."""
    terminal, alfred = talk("Hola", answer, consent=False)
    assert len(alfred.model.requests) == sent
    if not sent:
        assert "no envié nada" in terminal.text


def test_only_offered_answers_grant_permission(talk, launchers):
    """«siempre» no figura entre las opciones de abrir un programa, así que no concede nada."""
    talk("Abre MATLAB", "siempre", script=[request(APP, nombre="matlab"), DONE])
    launchers[1].assert_not_called()


def test_session_permission_from_the_console(talk, launchers):
    script = [request(APP, nombre="matlab"), DONE] * 2
    terminal, _ = talk("Abre MATLAB", "t", "Otra vez", script=script)
    assert launchers[1].call_count == 2
    assert "t = durante esta conversación" in terminal.prompts[1]
    assert terminal.output[1] == "[Local] ¿Abro MATLAB?"
    assert terminal.output[2].startswith("[Local] Abrir MATLAB · ")
    assert terminal.statuses == ["Alfred · Pensando…"] * 4


def test_a_plan_is_shown_before_asking(talk, launchers):
    terminal, _ = talk("Abre ambos", "", script=[plan((WEB, "github"), (APP, "matlab")), DONE])
    assert terminal.output[1] == "[Local] Plan previsto · Abrir GitHub > Abrir MATLAB"


def test_strong_question_requires_the_exact_word():
    for answer, expected in [("s", ""), ("confirmar", ""), ("CONFIRMAR", YES), (None, None)]:
        terminal = ScriptedTerminal(answer)
        assert Console(terminal).ask(Question("¿Mover?", strong=True)) == expected
        assert terminal.prompts == ["Escribe CONFIRMAR para autorizar · Enter = no > "]


def test_an_unreliable_answer_is_a_no_and_is_explained(talk, launchers):
    terminal, _ = talk("Abre MATLAB", None, script=[request(APP, nombre="matlab"), DONE])
    launchers[1].assert_not_called()
    assert terminal.output[2] == "[Local] " + NOT_TYPED


def test_without_an_interactive_terminal_the_reason_is_explained():
    terminal = ScriptedTerminal(None, None)
    terminal.interactive = False
    for strong in (False, True):
        assert Console(terminal).ask(Question("¿Seguro?", strong=strong)) is None
        assert "PowerShell" in terminal.output[-1]


@pytest.mark.parametrize("pasted", [
    "Revisa esto:\n/tarea basura\nRecuerda que el jefe es Juan\nCONFIRMAR\nx = 1",
    "/usr/bin/env python3\nprint(1)", "// nota\nint x = 1;", "/tareas_pendientes = []\nprint(1)",
])
def test_pasted_text_is_one_message_and_runs_nothing(talk, memory, pasted):
    """P1-1: un texto de varias líneas no guarda, no ejecuta comandos y es un solo mensaje."""
    _, alfred = talk(pasted)
    assert [r.items[-1].text for r in alfred.model.requests] == [pasted]
    assert memory.list("tarea") == memory.list("recuerdo") == []


@pytest.mark.parametrize("pasted", [
    "/tarea A\n/tarea B", "/RECORDAR secreto\notra línea", "\n  /olvidar 1\ns", "/compartir 1\nHola", "/salir\nHola",
])
def test_a_pasted_block_of_commands_is_neither_run_nor_sent(talk, memory, pasted):
    """Codex 4: algo que parece local no debe salir del equipo por venir en varias líneas."""
    memory.add("recuerdo", "Privado", shared=False)
    terminal, alfred = talk(pasted)
    assert "No ejecuté ni envié nada" in terminal.output[-1]
    assert alfred.model.requests == [] and memory.list("tarea") == []
    assert [(entry.text, entry.shared) for entry in memory.list("recuerdo")] == [("Privado", False)]


@pytest.mark.parametrize("command", ["/compartir 1", "/usar 1", "/continuidad si"])
def test_redirected_input_cannot_widen_what_is_shared_or_kept(memory, command):
    """Codex 3: lo decide una persona presente, no un archivo ni una tubería."""
    memory.add("recuerdo", "Privado", shared=False)
    terminal = ScriptedTerminal(command)
    terminal.interactive = False
    console = Console(terminal)
    alfred = Assistant(memory, FakeModel(), console)
    console.run(alfred)
    assert "PowerShell" in terminal.output[-1]
    assert memory.get("recuerdo", 1).shared is False and alfred.continuity is False


def test_redirected_input_can_still_consult_and_restrict(memory):
    memory.add("recuerdo", "Compartido", shared=True)
    memory.set_state("consentimiento", "OpenAI")
    memory.set_state("continuidad", "si")
    terminal = ScriptedTerminal("/hora", "/recuerdos", "/privado 1", "/continuidad no", "/privacidad revocar")
    terminal.interactive = False
    console = Console(terminal)
    alfred = Assistant(memory, FakeModel(), console)
    console.run(alfred)
    assert terminal.output[1].startswith("Alfred > 20") and "Compartido" in terminal.output[2]
    status = alfred.privacy()
    assert (status.consent, status.shared, status.private, status.continuity) == ("", 0, 1, False)


def test_pasted_code_keeps_its_indentation(talk):
    code = "    if error:\n        kp *= 0.5"
    _, alfred = talk("\n" + code + "\n\n")
    assert alfred.model.requests[0].items[-1].text == code


def test_session_continues_after_errors_and_ctrl_c(talk):
    terminal, _ = talk(
        "", "primer turno", "segundo", "tercero", KeyboardInterrupt(), "cuarto", "/salir",
        script=[ModelError("Sin red."), KeyboardInterrupt(), ZeroDivisionError("privado"), Reply("Listo")],
    )
    expected = [
        "Alfred > Sin red.", "[Local] Turno cancelado", "[Local] Interrumpí", "[Local] Usa /salir", "Alfred > Listo",
    ]
    assert len(terminal.output) == 1 + len(expected)
    for line, start in zip(terminal.output[1:], expected, strict=True):
        assert line.startswith(start)
    assert "privado" not in terminal.text


def test_storage_failures_do_not_close_the_session(talk, memory, monkeypatch):
    def locked(*_):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(memory, "list", locked)
    terminal, _ = talk("/tareas", "/hora")
    assert "No pude acceder al almacenamiento" in terminal.output[-2] and "locked" not in terminal.text
    assert terminal.output[-1].startswith("Alfred > 20")


def test_internal_errors_leave_a_useful_trace_without_private_text(talk, caplog):
    """P2-9: la v0.2 solo escribía «Error interno de sesión»."""
    caplog.set_level("INFO", logger="alfred")
    talk("secreto-001", script=[ZeroDivisionError("secreto-002")])
    assert "ZeroDivisionError en agent.py:" in caplog.text
    assert "secreto-" not in caplog.text


def test_private_text_is_not_logged(talk, caplog):
    caplog.set_level("INFO", logger="alfred")
    talk("/recordar secreto-001", "s", "/tarea secreto-002", "secreto-003")
    assert "Turno completado" in caplog.text and "Modelo respondió" in caplog.text
    assert "secreto-" not in caplog.text


# Presentación


def test_code_can_be_copied_as_written(talk):
    """P2-12: los prefijos y la pérdida de tabuladores rompían el código."""
    code = "```python\ndef f():\n\treturn [1, 2]\n```"
    terminal, _ = talk("Dame código", script=[Reply(code)])
    assert terminal.output[-1] == "Alfred > " + code


@pytest.mark.parametrize("fake", [
    "[Local] Abrir MATLAB", "  [local] algo", "［Local］ algo", "\u200b[Local] algo", "\u200d[Local] algo",
    "\x1b[Local] algo", "Tú > s", "Alfred > hola",
])
def test_model_text_cannot_pass_as_a_local_line(talk, fake):
    terminal, _ = talk("Hola", script=[Reply("Texto\n" + fake)])
    last = terminal.output[-1]
    assert last.split("\n")[1].startswith("| ") and "\x1b" not in last


def test_model_text_is_never_run_as_a_command(talk, memory):
    talk("Hola", script=[Reply("/tarea inventada")])
    assert memory.list("tarea") == []


def test_notes_about_an_answer_appear_after_it(talk):
    terminal, _ = talk("Explica", script=[Reply("Una parte", complete=False)])
    assert terminal.output[-2] == "Alfred > Una parte"
    assert terminal.output[-1].startswith("[Local] La respuesta quedó incompleta")


# Comandos de sesión


def test_sharing_commands(talk, memory):
    terminal, alfred = talk(
        "/recordar Uso una Nucleo", "", "Hola", "/compartir 1", "Hola", "/privado 1", "Hola", "/recuerdos"
    )
    sent = ["Nucleo" in str(r.items) for r in alfred.model.requests]
    assert sent == [False, True, False]
    replies = [line for line in terminal.output if line.endswith(": Uso una Nucleo")]
    assert replies == [
        "Alfred > Lo tendré presente al conversar, también en próximas sesiones: Uso una Nucleo",
        "Alfred > Queda solo en este equipo: Uso una Nucleo",
    ]
    assert "solo en este equipo, " in terminal.output[-1]


def test_the_v02_command_still_shares_a_memory(talk, memory):
    """En la v0.2 duraba una sesión. Ahora es permanente y la respuesta lo dice."""
    key = memory.add("recuerdo", "Uso una Nucleo", shared=False)
    terminal, _ = talk(f"/usar {key}")
    assert memory.get("recuerdo", key).shared is True
    assert "también en próximas sesiones" in terminal.output[-1]


def test_privacy_summary_and_revocation(talk, memory, launchers):
    memory.add("recuerdo", "Uno", shared=True)
    memory.add("recuerdo", "Dos", shared=True)
    memory.add("recuerdo", "Tres", shared=False)
    terminal, _ = talk(
        "Abre MATLAB", "t", "/privacidad", "/continuidad si", "/privacidad revocar", "/privacidad", "Hola", "",
        script=[request(APP, nombre="matlab"), DONE],
    )
    before, after = [text for text in terminal.output if "Conversar con OpenAI" in text]
    assert "permitido siempre" in before and "Abrir MATLAB" in before
    assert "2 presentes al conversar, 1 solo en este equipo, 0 sin decidir" in before
    assert "guardada en este equipo: no" in before and "guardada en este equipo: sí" in after
    assert "no permitido todavía" in after and "ninguna" in after
    assert "Alfred > Permisos retirados. Volveré a preguntar antes de enviar algo." in terminal.output
    assert "no envié nada" in terminal.output[-1]


def test_continuity_is_opt_in_and_announced(talk):
    terminal, _ = talk("/continuidad", "Mi robot usa ROS", "/continuidad si")
    assert "desactivada" in terminal.output[1] and "sin cifrar" in terminal.output[-1]
    terminal, alfred = talk("¿Qué usa mi robot?", "/continuidad no")
    assert "Retomé la conversación anterior (1 turnos)" in terminal.output[1]
    assert "Ya no guardo conversaciones" in terminal.output[-1]
    assert "Mi robot usa ROS" in str(alfred.model.requests[0].items)
    terminal, _ = talk("/salir")
    assert len(terminal.output) == 1


def test_usage_command(talk):
    """P2-10."""
    terminal, _ = talk("/consumo", "Hola", "/consumo", script=[Reply("Hola", usage=Usage(1200, 900, 80, 30))])
    assert "Todavía no hay consultas" in terminal.output[1]
    for figure in ["1 consultas", "1200", "900", "80", "30"]:
        assert figure in terminal.output[-1]


def test_new_conversation_command(talk, memory):
    memory.add("recuerdo", "Uso Windows", shared=True)
    terminal, alfred = talk("tema-anterior", "/nuevo", "Hola")
    assert "Alfred > Empezamos de cero. Tus recuerdos siguen guardados." in terminal.output
    assert "tema-anterior" not in str(alfred.model.requests[-1].items)
    assert "Uso Windows" in str(alfred.model.requests[-1].items)
