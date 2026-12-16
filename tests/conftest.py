"""Dobles compartidos. Ninguna prueba usa red, claves reales ni inicia programas."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from alfred.assistant import Assistant
from alfred.memory import Memory
from alfred.model import Call, Reply

HOUR = "obtener_fecha_hora"
PC = "obtener_estado_pc"
WEB = "abrir_pagina_web"
APP = "abrir_programa"
OFFER = "proponer_recuerdo"
MATLAB = r"C:\Program Files\MATLAB\R2026b\bin\matlab.exe"
DONE = Reply("Respuesta final")


def request(name, identifier="step1", raw=None, **args):
    """Respuesta del modelo que pide una herramienta."""
    return Reply(calls=(Call(name, json.dumps(args) if raw is None else raw, identifier),), state=[])


def plan(*pairs, identifier="step1"):
    steps = [{"accion": name, "nombre": target} for name, target in pairs]
    return request("ejecutar_plan", identifier, pasos=steps)


class FakeModel:
    """Proveedor guionizado. Guarda cada petición tal como la recibiría un adaptador."""

    provider = "OpenAI"

    def __init__(self, *script):
        self.script = list(script)
        self.requests = []

    def complete(self, instructions, items, tools, timeout, allow_tools=True):
        self.requests.append(SimpleNamespace(
            instructions=instructions, items=items, tools=tools, timeout=timeout,
            allow_tools=allow_tools,
        ))
        step = self.script.pop(0) if self.script else DONE
        if isinstance(step, BaseException):
            raise step
        return step() if callable(step) else step

    @property
    def context(self):
        """Mensajes de la última petición como pares (rol, texto)."""
        return [(i.role, i.text) for i in self.requests[-1].items if hasattr(i, "role")]

    @property
    def results(self):
        """Resultado de herramientas de la última petición."""
        return json.loads(self.requests[-1].items[-1].output)


class FakeInterface:
    """Interfaz sin terminal. Responde con un guion; agotado el guion, dice que no."""

    guidance = ""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.questions = []
        self.notices = []

    def notify(self, notice):
        self.notices.append(notice)

    def ask(self, question):
        self.questions.append(question)
        answer = self.answers.pop(0) if self.answers else ""
        if isinstance(answer, BaseException):
            raise answer
        return answer() if callable(answer) else answer

    def texts(self, kind):
        return [notice.text for notice in self.notices if notice.kind == kind]


@pytest.fixture
def memory(tmp_path):
    db = Memory(tmp_path / "data" / "alfred.sqlite3")
    yield db
    db.close()


@pytest.fixture
def build(memory):
    """Crea un Alfred que ya tiene permiso para conversar, salvo que se indique lo contrario."""

    def make(*script, answers=(), consent=True, model=True, **options):
        if consent:
            memory.set_state("consentimiento", "OpenAI")
        return Assistant(
            memory, FakeModel(*script) if model else None, FakeInterface(*answers), **options
        )

    return make


@pytest.fixture
def launchers(monkeypatch):
    """Sustituye el navegador y los procesos. Devuelve ambos dobles."""
    browser = Mock(return_value=True)
    start = Mock()
    start.return_value.wait.return_value = 0
    monkeypatch.setattr("alfred.tools.web_pages.webbrowser.open", browser)
    monkeypatch.setattr("alfred.tools.programs.subprocess.Popen", start)
    monkeypatch.setattr("alfred.tools.programs.glob.glob", lambda pattern: [MATLAB])
    return browser, start
