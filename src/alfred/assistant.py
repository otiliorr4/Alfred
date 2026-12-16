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

from alfred.agent import MAX_MESSAGE, AlfredAgent, Totals, Turn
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
    ):
        self.memory = memory
        self.model = model
        self._interface = interface
        self._now = now
        self._online = False
        self._turn = threading.Lock()
        self._authorizer = Authorizer(self._ask)
        self.agent = AlfredAgent(
            model,
            catalog(*tools, self._offer_tool()),
            self._authorizer.allows,
            self._notify,
            style,
            interface.guidance,
        )

    # Conversación

    def submit(self, text: str) -> str:
        """Atiende un mensaje y devuelve la respuesta. Los turnos se atienden de uno en uno."""
        with self._turn:
            self.agent.clear_cancel()
            return self._submit(text.strip("\r\n").rstrip())  # Conserva la sangría del código

    def cancel(self):
        """Interrumpe el turno en curso desde otro hilo. No revierte acciones ya iniciadas."""
        self.agent.cancel()

    def _submit(self, text):
        if not text:
            return ""
        if len(text) > MAX_MESSAGE:
            return f"Tu mensaje supera los {MAX_MESSAGE} caracteres. Divídelo en partes."
        if fact := _REMEMBER.fullmatch(text.strip()):
            try:
                return self.remember(fact[1])
            except ValueError as exc:
                return f"No lo guardé. {exc}"
        if self.model is None:
            return "No hay un modelo configurado. Revisa .env y reinicia Alfred."
        if not self._may_send():
            return "De acuerdo, no envié nada."
        self._settle_undecided()
        memories = [
            {"id": entry.id, "texto": entry.text, "fecha": entry.updated or "sin fecha"}
            for entry in self.memory.context(text)
        ]
        try:
            return self.agent.run(text, memories, moment(self._now()))
        finally:
            try:
                self._save_conversation()
            except sqlite3.Error as exc:
                # Perder la copia no justifica perder también la respuesta.
                logger.warning("No se guardó la conversación (%s)", type(exc).__name__)

    def new_conversation(self):
        """Olvida el historial y los permisos de acciones. Los recuerdos permanecen."""
        self.agent.reset()
        self._authorizer.reset()
        self.memory.set_state(_CONVERSATION, "")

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
        started = time.monotonic()
        try:
            answer = self._interface.ask(question)
        except Exception as exc:
            logger.warning("Pregunta sin respuesta (%s)", type(exc).__name__)
            return None
        waited = time.monotonic() - started
        self.agent.extend(waited)
        if waited > ANSWER_SECONDS:
            self._notify(Notice("aviso", "La pregunta caducó. La tomo como un no."))
            return None
        if answer is None or answer in {option.key for option in question.options}:
            return answer
        return ""

    # Consentimiento

    def _may_send(self) -> bool:
        provider = self.model.provider
        if self._online or self.memory.get_state(_CONSENT) == provider:
            return True
        answer = self._ask(Question(
            f"Para conversar enviaré a {provider} tus mensajes, el contexto reciente, los recuerdos "
            "que autorices, la fecha y hora, y las lecturas del equipo que hagan falta (CPU, RAM, "
            "batería y disco). Puede generar costes. No escribas contraseñas ni claves. ¿Lo permites?",
            (Option(YES, "hasta cerrar Alfred"), Option(ALWAYS, "sin volver a preguntar, hasta que lo revoques")),
        ))
        if answer == ALWAYS:
            self.memory.set_state(_CONSENT, provider)
        self._online = answer in (YES, ALWAYS)
        return self._online

    def revoke(self):
        """Retira el permiso para conversar y los de acciones. No borra datos."""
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
            for entry in pending:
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
        """El historial puede repetir un recuerdo retirado: se vacía para no volver a enviarlo."""
        if self.agent.turns or self.memory.get_state(_CONVERSATION):
            self.new_conversation()
            self._notify(Notice("aviso", "Empecé otra conversación para que ese dato no siga en ella."))

    def _offer_tool(self) -> Tool:
        """Alfred propone; la persona ve el texto exacto y decide. Nada se guarda sin su sí."""

        def question(texto, reemplaza):
            normalized = texto.casefold()
            known = self.memory.list("recuerdo")
            if any(entry.text.casefold() == normalized for entry in known):
                raise ValueError("Ese recuerdo ya está guardado.")
            if reemplaza is None:
                return (
                    f"¿Guardo este recuerdo para tenerlo presente al conversar con "
                    f"{self.model.provider}?\n«{texto}»"
                )
            old = next((e for e in known if e.id == reemplaza and e.shared), None)
            if old is None:
                raise ValueError("No hay un recuerdo autorizado con ese identificador.")
            return f"¿Actualizo este recuerdo?\nAntes: «{old.text}»\nAhora: «{texto}»"

        def run(texto, reemplaza):
            if reemplaza is None:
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
        self.memory.set_state(_CONTINUITY, "si" if enabled else "")
        if enabled:
            self._save_conversation()
        else:
            self.memory.set_state(_CONVERSATION, "")

    def _save_conversation(self):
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
