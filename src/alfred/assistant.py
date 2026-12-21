"""Núcleo de Alfred. Cualquier interfaz le entrega texto y responde a sus preguntas.

Aquí viven el consentimiento, la memoria, los permisos y la continuidad. No hay terminal,
micrófono ni ventana: solo el puerto `Interface`. Véase ARCHITECTURE.md para conectar otra.
"""

import json
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import datetime

from alfred.agent import CANCELLED, MAX_MESSAGE, AlfredAgent, Totals, Turn
from alfred.interface import ALWAYS, YES, Interface, Notice, Option, Question
from alfred.memory import Entry, Memory
from alfred.model import Model
from alfred.prompts import moment
from alfred.tools import (
    PC_TOOLS, Action, Authorizer, Param, Permission, Tool, catalog, execute,
)

logger = logging.getLogger(__name__)
ANSWER_SECONDS = 300  # Un «sí» más tardío ya no corresponde a la pregunta
UNDECIDED_BATCH = 8

# Orden directa y sin pregunta: se guarda aquí mismo, sin enviarla al modelo.
_REMEMBER = re.compile(r"recuerda que\s+([^?¿\n]+)", re.IGNORECASE)

_CONSENT = "consentimiento"
_CONTINUITY = "continuidad"
_CONVERSATION = "conversacion"


def memory_request(text: str) -> str | None:
    """Extrae una orden directa de recuerdo sin confundirla con una pregunta."""
    match = _REMEMBER.fullmatch(text.strip())
    return match[1] if match else None


@dataclass(frozen=True)
class Privacy:
    """Qué puede salir del equipo y qué se conserva, para mostrarlo en cualquier interfaz."""

    provider: str
    consent: str  # "", "sesion" o "siempre"
    shared: int
    private: int
    undecided: int
    continuity: bool
    granted: tuple[str, ...]


class Assistant:
    def __init__(
        self,
        memory: Memory,
        model: Model | None,
        interface: Interface,
        style: str = "clasico",
        tools: Iterable[Tool] = PC_TOOLS,
        now: Callable[[], datetime] = datetime.now,
        offers: bool = True,  # Permite que el modelo proponga recuerdos
    ):
        self.memory = memory
        self.model = model
        self._interface = interface
        self._now = now
        self._online = False
        self._turn = threading.Lock()
        self._decisions = threading.RLock()  # Permiso para conversar y conversación guardada
        self._signal = object()  # cancel() la sustituye; véase _watch
        self._cancelled = None  # Señal del turno en curso
        self._authorizer = Authorizer(self._ask)
        self.agent = AlfredAgent(
            model,
            catalog(*tools, *((self._offer_tool(),) if offers else ())),
            self._authorizer.allows,
            self._notify,
            style,
            interface.guidance,
        )

    # Conversación

    def submit(self, text: str, *, stop: threading.Event | None = None) -> str:
        """Atiende un mensaje y devuelve la respuesta. Los turnos se atienden de uno en uno."""
        invalidated = self._watch()

        def cancelled():
            # La interfaz pudo cancelar incluso antes de entrar a submit.
            return invalidated() or (stop is not None and stop.is_set())

        with self._turn:
            self._cancelled = cancelled
            try:
                return self._submit(text.strip("\r\n").rstrip(), cancelled)  # Conserva la sangría
            finally:
                self._cancelled = None

    def cancel(self):
        """Invalida, desde cualquier hilo, el turno en curso y los que esperan.

        Una respuesta que llegue después a una pregunta abierta no concede ni guarda nada. No
        revierte acciones ya iniciadas ni afecta a lo que se envíe más tarde.
        """
        self._signal = object()

    def _watch(self) -> Callable[[], bool]:
        """Señal propia de quien la pide. Una vez cancelada, ningún turno posterior la reactiva."""
        signal = self._signal
        return lambda: self._signal is not signal

    def _submit(self, text, cancelled):
        if cancelled():
            return CANCELLED
        if not text:
            return ""
        if len(text) > MAX_MESSAGE:
            return f"Tu mensaje supera los {MAX_MESSAGE} caracteres. Divídelo en partes."
        if fact := memory_request(text):
            try:
                return self.remember(fact)
            except ValueError as exc:
                return f"No lo guardé. {exc}"
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) > 1 and all(map(_REMEMBER.fullmatch, lines)):
            # Cada una se habría quedado en el equipo: juntas tampoco deben salir de él.
            return "Son varios recuerdos en un mensaje. No guardé ni envié nada: dímelos de uno en uno."
        if self.model is None:
            return "No hay un modelo configurado. Revisa .env y reinicia Alfred."
        if not self._may_send(cancelled):
            return CANCELLED if cancelled() else "De acuerdo, no envié nada."
        self._settle_undecided()
        memories = [
            {"id": entry.id, "texto": entry.text, "fecha": entry.updated or "sin fecha"}
            for entry in self.memory.context(text)
        ]
        try:
            return self.agent.run(text, memories, moment(self._now()), cancelled)
        finally:
            try:
                self._save_conversation()
            except sqlite3.Error as exc:
                # Perder la copia no justifica perder también la respuesta.
                logger.warning("No se guardó la conversación (%s)", type(exc).__name__)

    def new_conversation(self):
        """Olvida el historial y los permisos de acciones. Los recuerdos permanecen.

        Cancela el turno en curso: pertenece a la conversación que se abandona.
        """
        self.cancel()
        with self._decisions:
            self.agent.reset()
            self.memory.set_state(_CONVERSATION, "")
        self._authorizer.reset()

    def read(self, name: str) -> str:
        """Consulta local. Su resultado no pasa por el modelo ni entra en la conversación."""
        tool = self.agent.tools.get(name)
        if tool is None or tool.permission is not Permission.AUTOMATIC:
            raise ValueError("Esa consulta no está disponible.")
        return execute(Action.parse(tool, "{}"), lambda action: True).text

    @property
    def totals(self) -> Totals:
        return self.agent.totals

    # Preguntas y avisos

    def _notify(self, notice: Notice):
        try:
            self._interface.notify(notice)
        except Exception as exc:
            # Un aviso perdido no debe interrumpir un turno con acciones a medias.
            logger.warning("Aviso no entregado (%s)", type(exc).__name__)

    def _ask(self, question: Question) -> str | None:
        """Clave elegida, "" si la persona dijo que no o None si no hubo respuesta válida."""
        cancelled = self._cancelled or self._watch()
        if cancelled():
            return None
        started = time.monotonic()
        try:
            answer = self._interface.ask(question)
        except Exception as exc:
            logger.warning("Pregunta sin respuesta (%s)", type(exc).__name__)
            return None
        waited = time.monotonic() - started
        self.agent.extend(waited)
        if cancelled():
            return None  # La persona interrumpió: lo que conteste después ya no decide nada.
        if waited > ANSWER_SECONDS:
            self._notify(Notice("aviso", "La pregunta caducó. La tomo como un no."))
            return None
        if answer is None or answer in {option.key for option in question.options}:
            return answer
        return ""

    # Consentimiento

    def _may_send(self, cancelled) -> bool:
        provider = self.model.provider
        if self._online or self.memory.get_state(_CONSENT) == provider:
            return True
        answer = self._ask(Question(
            f"Para conversar enviaré a {provider} tus mensajes, el contexto reciente, los recuerdos "
            "que autorices, la fecha y hora, y las lecturas del equipo que hagan falta (CPU, RAM, "
            "batería y disco). Puede generar costes. No escribas contraseñas ni claves. ¿Lo permites?",
            (Option(YES, "hasta cerrar Alfred"), Option(ALWAYS, "sin volver a preguntar, hasta que lo revoques")),
        ))
        with self._decisions:
            if answer not in (YES, ALWAYS) or cancelled():
                return False
            if answer == ALWAYS:
                self.memory.set_state(_CONSENT, provider)
            self._online = True
            return True

    def revoke(self):
        """Retira el permiso para conversar y los de acciones. No borra datos.

        Cancela el turno en curso, que de otro modo seguiría enviando.
        """
        self.cancel()
        with self._decisions:
            self._online = False
            self.memory.set_state(_CONSENT, "")
        self._authorizer.reset()

    def privacy(self) -> Privacy:
        provider = self.model.provider if self.model else ""
        always = bool(provider) and self.memory.get_state(_CONSENT) == provider
        decisions = [entry.shared for entry in self.memory.list("recuerdo")]
        return Privacy(
            provider, "siempre" if always else "sesion" if self._online else "",
            decisions.count(True), decisions.count(False), decisions.count(None),
            self.continuity, tuple(self._authorizer.granted),
        )

    # Memoria

    def remember(self, text: str) -> str:
        """Guarda un recuerdo dictado por la persona y pregunta una sola vez si puede usarse."""
        key = self.memory.add("recuerdo", text)
        if self.model is None:
            return f"Guardado en este equipo (recuerdo {key})."
        answer = self._ask(Question(
            f"¿Lo tengo presente al conversar? Se enviaría a {self.model.provider} con tus mensajes.",
            refusal="no, déjalo solo en este equipo",
        ))
        if answer is not None:
            self.memory.share(key, answer == YES)
        if answer == YES:
            return f"Guardado (recuerdo {key}). Lo tendré presente."
        return f"Guardado solo en este equipo (recuerdo {key})."

    def _settle_undecided(self):
        """Recuerdos de la v0.2 o creados sin conexión: se pregunta una vez y se respeta."""
        pending = self.memory.undecided(UNDECIDED_BATCH)
        if not pending:
            return
        listing = "\n".join(f"{entry.id} · {entry.text}" for entry in pending)
        answer = self._ask(Question(
            f"¿Tengo presentes estos recuerdos al conversar? Se enviarían a {self.model.provider}.\n"
            + listing,
            refusal="no, déjalos solo en este equipo",
        ))
        if answer is not None:
            # Solo los que siguen igual: mientras se preguntaba pudo cambiarse o borrarse alguno.
            for entry in self.memory.undecided(UNDECIDED_BATCH):
                if entry in pending:
                    self.memory.share(entry.id, answer == YES)

    def share(self, key: int, shared: bool) -> Entry:
        """Cambia si un recuerdo acompaña a la conversación."""
        before = self.memory.get("recuerdo", key)
        self.memory.share(key, shared)
        if before.shared and not shared:
            self._drop_conversation()
        return before

    def forget(self, key: int):
        before = self.memory.get("recuerdo", key)
        self.memory.delete("recuerdo", key)
        if before.shared:
            self._drop_conversation()

    def edit(self, kind: str, key: int, text: str) -> Entry:
        before = self.memory.get(kind, key)
        self.memory.edit(kind, key, text)
        return before

    def _drop_conversation(self):
        """El historial y el turno en curso pueden repetir un recuerdo retirado: se descartan."""
        if self._turn.locked() or self.agent.turns or self.memory.get_state(_CONVERSATION):
            self.new_conversation()
            self._notify(Notice("aviso", "Empecé otra conversación para que ese dato no siga en ella."))

    def _offer_tool(self) -> Tool:
        """Alfred propone; la persona ve el texto exacto y decide. Nada se guarda sin su sí."""

        def same(texto, shared):
            return next((
                entry for entry in self.memory.list("recuerdo")
                if entry.text.casefold() == texto.casefold() and bool(entry.shared) is shared
            ), None)

        def question(texto, reemplaza):
            # Un ValueError llega al modelo: solo puede hablar de recuerdos que ya ve.
            if same(texto, shared=True):
                raise ValueError("Ese recuerdo ya está guardado.")
            if reemplaza is None:
                if private := same(texto, shared=False):
                    # Se le dice a la persona. Si contesta que no, el modelo no nota la diferencia.
                    return (
                        f"Ya lo tienes guardado solo en este equipo (recuerdo {private.id}). ¿Lo tengo "
                        f"presente al conversar con {self.model.provider}?\n«{private.text}»"
                    )
                return (
                    f"¿Guardo este recuerdo para tenerlo presente al conversar con "
                    f"{self.model.provider}?\n«{texto}»"
                )
            old = next((e for e in self.memory.list("recuerdo") if e.id == reemplaza and e.shared), None)
            if old is None:
                raise ValueError("No hay un recuerdo autorizado con ese identificador.")
            return f"¿Actualizo este recuerdo?\nAntes: «{old.text}»\nAhora: «{texto}»"

        def run(texto, reemplaza):
            if reemplaza is None:
                if private := same(texto, shared=False):
                    self.memory.share(private.id, True)
                    return {"estado": "guardado", "id": private.id}
                return {"estado": "guardado", "id": self.memory.add("recuerdo", texto, shared=True)}
            self.memory.edit("recuerdo", reemplaza, texto)
            return {"estado": "actualizado", "id": reemplaza}

        return Tool(
            "proponer_recuerdo",
            "Propone guardar un dato estable o una preferencia duradera del usuario. La aplicación le "
            "muestra el texto y él decide. Como máximo una vez por turno: une datos relacionados.",
            run,
            Permission.OFFER,
            label=lambda texto, reemplaza: "Guardar un recuerdo",
            evidence=lambda data: f"Recuerdo {data['id']} {data['estado']}.",
            params=(
                Param("texto", description="Frase breve en primera persona del usuario, de una sola "
                      "línea y hasta 400 caracteres. Por ejemplo: Prefiero explicaciones cortas."),
                Param("reemplaza", int, "id del recuerdo autorizado que queda obsoleto, o null.",
                      optional=True),
            ),
            question=question,
        )

    # Continuidad entre sesiones

    @property
    def continuity(self) -> bool:
        return bool(self.memory.get_state(_CONTINUITY))

    def set_continuity(self, enabled: bool):
        """Guarda o deja de guardar en este equipo la conversación en curso."""
        with self._decisions:
            self.memory.set_state(_CONTINUITY, "si" if enabled else "")
            if enabled:
                self._save_conversation()
            else:
                self.memory.set_state(_CONVERSATION, "")

    def _save_conversation(self):
        with self._decisions:  # Para no reescribir lo que otro hilo acaba de borrar
            if self.continuity and self.agent.turns:
                self.memory.set_state(_CONVERSATION, json.dumps(
                    {"fecha": self._now().isoformat(timespec="minutes"),
                     "turnos": [asdict(turn) for turn in self.agent.turns]},
                    ensure_ascii=False,
                ))

    def resume(self) -> int:
        """Recupera la última conversación si la continuidad está activa. Devuelve sus turnos."""
        saved = self.memory.get_state(_CONVERSATION) if self.continuity else ""
        if not saved:
            return 0
        try:
            data = json.loads(saved)
            turns = [Turn(*map(str, (t["message"], t["answer"], t["record"]))) for t in data["turnos"]]
            when = moment(datetime.fromisoformat(data["fecha"]))
        except (ValueError, TypeError, KeyError):
            logger.warning("Conversación guardada ilegible. Se descarta")
            self.memory.set_state(_CONVERSATION, "")
            return 0
        if turns:
            last = turns[-1]
            closing = f"{last.record} Aquí se cerró la sesión anterior. {when}".strip()
            turns[-1] = Turn(last.message, last.answer, closing)
        self.agent.reset(turns)
        return len(turns)
