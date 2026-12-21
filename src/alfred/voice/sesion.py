"""La entrada de voz se convierte en un borrador. Solo la ventana despacha turnos."""
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Lock
from time import monotonic

from alfred.agent import CANCELLED
from alfred.assistant import Assistant, ANSWER_SECONDS, memory_request
from alfred.interface import YES, Question
from alfred.memory import Memory
from alfred.model import ModelError
from alfred.prompts import STYLES
from alfred.text import single_line
from alfred.tools import PC_TOOLS
from alfred.voice.atajos import match


class TextoInvalido(ValueError):
    pass


def local_label(value):
    if memory_request(value):
        return "Recordar en sesión"
    shortcut = match(value)
    return shortcut.label if shortcut else ""


def validated(text):
    try:
        value = single_line(text, 500)
    except ValueError:
        raise TextoInvalido("Revisa el borrador. Usa una frase de hasta 500 caracteres en una línea.") from None
    if value.startswith("/"):
        raise TextoInvalido("Los comandos con barra solo están disponibles en la consola.")
    return value


@dataclass
class Ticket:
    question: Question
    _answer: Queue = field(default_factory=Queue)
    expired: Event = field(default_factory=Event)

    def answer(self, allowed: bool):
        # Una sola opción positiva. Nunca se conceden permisos permanentes.
        self._answer.put(allowed is True)

    def wait(self, stop):
        end = monotonic() + ANSWER_SECONDS
        while not stop.is_set() and monotonic() < end:
            try:
                yes = self._answer.get(timeout=0.05)
            except Empty:
                continue
            if stop.is_set() or monotonic() >= end:
                self.expired.set()
                return None
            return YES if yes else ""
        self.expired.set()
        return None


class LazyModel:
    """La configuración se lee al pulsar Enviar. El núcleo pide permiso antes de consultar."""
    provider = "OpenAI"

    def __init__(self):
        self.client = None
        self.closed = Event()

    def prepare(self, agent):
        if self.client is None:
            from alfred.config import load_settings
            from alfred.llm import OpenAIModel
            settings = load_settings()
            agent.set_style(settings.style if settings.style in STYLES else "clasico")
            client = OpenAIModel(settings.model, settings.api_key, settings.effort)
            if self.closed.is_set():
                client.close()
                raise ModelError("Sesión cerrada.")
            self.client = client

    def complete(self, *args, **kwargs):
        if self.closed.is_set() or self.client is None:
            raise ModelError("Sesión cerrada.")
        return self.client.complete(*args, **kwargs)

    def close(self):
        self.closed.set()
        if self.client is not None:
            self.client.close()


class Sesion:
    tools, offers = PC_TOOLS, True
    guidance = (
        "Responde de forma breve y clara en español, para una ventana de texto plano. "
        "Las entradas pueden incluir errores de dictado. Pregunta ante un destino ambiguo. "
        "Esta ventana solo conserva el contexto y los recuerdos hasta cerrar la ventana. "
        "No ofrezcas comandos de terminal ni afirmes que algo persistirá después de cerrar."
    )

    def __init__(self, model=None):
        self._lock = Lock()
        self._closed = False
        self._stop = None
        self._emit = None
        self._model = model if model is not None else LazyModel()
        self._memory = Memory(Path(":memory:"))
        self.assistant = Assistant(self._memory, self._model, self, tools=self.tools, offers=self.offers)

    def ask(self, question):
        if self._stop.is_set():
            return None
        # En la ventana todas las acciones delicadas se deniegan por defecto.
        if question.strong or not any(option.key == YES for option in question.options):
            return ""
        ticket = Ticket(question)
        self._emit("question", ticket)
        return ticket.wait(self._stop)

    def notify(self, notice):
        if not self._stop.is_set():
            self._emit("notice", notice)

    def dispatch(self, text, channel, cancel, emit):
        value = validated(text)
        if channel not in ("local", "chat") or (channel == "local") != bool(local_label(value)):
            raise TextoInvalido("Revisa la frase y el destino antes de continuar.")

        def operation():
            if channel == "chat":
                return self._chat(value, cancel)
            if memory_request(value):
                return self.assistant.submit(value, stop=cancel)
            return match(value).run(self.assistant, self.ask, cancel)

        return self._exclusive(operation, cancel, emit)

    def _chat(self, value, cancel):
        if isinstance(self._model, LazyModel):
            self._model.prepare(self.assistant.agent)
            if cancel.is_set():
                return CANCELLED
        return self.assistant.submit(value, stop=cancel)

    def _exclusive(self, operation, cancel, emit):
        if not self._lock.acquire(blocking=False):
            raise TextoInvalido("Ya hay una solicitud en curso.")
        try:
            self._stop, self._emit = cancel, emit
            if self._closed or cancel.is_set():
                return CANCELLED
            return operation()
        finally:
            self._stop = self._emit = None
            self._lock.release()

    def cancel(self):
        stop = self._stop
        if stop is not None:
            stop.set()
        self.assistant.cancel()

    def close(self):
        self._closed = True
        self.cancel()
        with self._lock:
            self._memory.close()
            self._model.close()
