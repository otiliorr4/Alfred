"""El núcleo con otras interfaces y otros dispositivos, sin cambiar ni una línea suya.

Estas pruebas son el contrato para la etapa de voz y de componentes físicos. No hay audio ni
hardware: solo dobles con la misma forma que tendrían.
"""

import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from alfred.assistant import Assistant
from alfred.interface import YES
from alfred.model import Reply
from alfred.tools import PC_TOOLS, Param, Permission, Tool, ToolError
from conftest import DONE, HOUR, WEB, FakeInterface, FakeModel, plan, request

SRC = Path(__file__).resolve().parents[1] / "src"


def test_core_does_not_load_the_terminal_or_the_provider():
    code = (
        "import sys, alfred.assistant\n"
        "loaded = {'alfred.cli', 'alfred.terminal', 'alfred.llm', 'openai'}\n"
        "print(sorted(loaded & set(sys.modules)))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": str(SRC)},
        capture_output=True, text=True, timeout=30,
    )
    assert result.stdout.strip() == "[]", result.stderr


class Voice:
    """Forma mínima de una interfaz hablada. El oído y la voz se sustituyen por listas."""

    guidance = "Tus respuestas se escucharán en voz alta: frases breves, sin código ni símbolos."

    def __init__(self, *heard):
        self.heard = list(heard)
        self.spoken = []

    def notify(self, notice):
        if notice.kind in ("aviso", "respuesta"):
            self.spoken.append(notice.text)

    def ask(self, question):
        if question.strong:
            self.spoken.append("Eso debes confirmarlo en la pantalla.")
            return None
        self.spoken.append(question.text)
        return {"sí": YES, "no": ""}.get(self.heard.pop(0) if self.heard else None)


def servo(moved, permission=Permission.ALWAYS):
    """Actuador de ejemplo con un rango físico seguro."""

    def mover(angulo):
        if angulo == 13:
            raise ToolError("El servo no responde.")
        moved.append(angulo)
        return {"angulo": angulo}

    return Tool(
        "mover_servo", "Mueve el servo.", mover, permission,
        label=lambda angulo: f"Mover el servo a {angulo}°",
        evidence=lambda data: f"El controlador confirmó {data['angulo']}°.",
        params=(Param("angulo", int, "Grados", low=0, high=180),),
    )


def test_a_voice_interface_reuses_conversation_memory_and_permissions(memory, launchers):
    voice = Voice("sí", "sí", "sí", "no")
    alfred = Assistant(memory, FakeModel(
        Reply("Claro."), request(WEB, nombre="github"), Reply("Ya está."), request(WEB, nombre="google"), DONE,
    ), voice)
    assert "presente" in alfred.submit("Recuerda que prefiero respuestas breves")
    assert alfred.submit("¿Me escuchas?") == "Claro."
    assert "voz alta" in alfred.model.requests[0].instructions
    assert "respuestas breves" in alfred.model.requests[0].items[0].text
    assert alfred.submit("Abre GitHub") == "Ya está."
    alfred.submit("Abre Google")
    launchers[0].assert_called_once()


def test_voice_can_interrupt_a_slow_answer_and_continue(memory):
    memory.set_state("consentimiento", "OpenAI")
    thinking, release = threading.Event(), threading.Event()

    def slow():
        thinking.set()
        release.wait(10)
        return DONE

    alfred = Assistant(memory, FakeModel(slow, Reply("Te escucho.")), Voice())
    answers = []
    worker = threading.Thread(target=lambda: answers.append(alfred.submit("Cuéntame todo sobre los PID")))
    worker.start()
    assert thinking.wait(5)
    alfred.cancel()
    worker.join(2)
    assert not worker.is_alive() and answers == ["Turno cancelado."]
    assert alfred.submit("Mejor otra cosa") == "Te escucho."
    release.set()


def test_physical_actions_always_need_a_strong_confirmation(memory):
    memory.set_state("consentimiento", "OpenAI")
    moved = []
    script = [request("mover_servo", angulo=90), DONE]
    screen = FakeInterface("si", "")
    alfred = Assistant(memory, FakeModel(*script, *script), screen, tools=[*PC_TOOLS, servo(moved)])
    alfred.submit("Pon el servo a 90")
    alfred.submit("Otra vez")
    assert moved == [90]
    assert [q.strong for q in screen.questions] == [True, True]
    assert all(len(q.options) == 1 for q in screen.questions)
    assert "confirmó 90°" in screen.texts("accion")[0]

    by_voice = Assistant(memory, FakeModel(*script), Voice("sí"), tools=[servo(moved)])
    by_voice.submit("Pon el servo a 90")
    assert moved == [90]


@pytest.mark.parametrize("raw", [
    '{"angulo": 181}', '{"angulo": -1}', '{"angulo": 90.5}', '{"angulo": "90"}', '{"angulo": true}',
    '{"angulo": null}', '{"angulo": NaN}', '{"angulo": 1e400}', '{"angulo": ' + "9" * 5000 + "}",
    '{"angulo": 90, "angulo": 10}', '{"angulo": 90, "velocidad": 1}', "{}",
])
def test_out_of_range_values_never_reach_a_device_or_a_question(memory, raw):
    memory.set_state("consentimiento", "OpenAI")
    moved, screen = [], FakeInterface("si")
    alfred = Assistant(memory, FakeModel(request("mover_servo", raw=raw)), screen, tools=[servo(moved)])
    alfred.submit("Mueve el servo")
    assert moved == [] and screen.questions == []


def test_device_errors_are_explained_to_person_and_model(memory):
    memory.set_state("consentimiento", "OpenAI")
    screen = FakeInterface("si")
    alfred = Assistant(
        memory, FakeModel(request("mover_servo", angulo=13), DONE), screen, tools=[servo([])]
    )
    alfred.submit("Mueve el servo")
    assert "no responde" in screen.texts("accion")[0]
    assert "no responde" in alfred.model.results[0]["error"]


def test_tools_with_free_arguments_stay_out_of_plans(memory):
    memory.set_state("consentimiento", "OpenAI")
    moved, screen = [], FakeInterface("si", "si")
    alfred = Assistant(
        memory, FakeModel(plan((HOUR, None), ("mover_servo", None))), screen, tools=[*PC_TOOLS, servo(moved)]
    )
    alfred.submit("Hora y servo")
    assert moved == [] and screen.questions == []
    [plan_tool] = [t for t in alfred.model.requests[0].tools if t.name == "ejecutar_plan"]
    names = plan_tool.parameters["properties"]["pasos"]["items"]["properties"]["accion"]["enum"]
    assert "mover_servo" not in names and "proponer_recuerdo" not in names and WEB in names
