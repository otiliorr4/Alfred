"""Práctica 17. La conversación sigue sin repetir el nombre, dentro de una sesión acotada."""
from collections import Counter
from dataclasses import dataclass, replace
from threading import Event
from time import monotonic

from alfred.model import Message, Reply
from . import conversacion
from .conversacion import IDLE, PHRASE, SESSION, TAIL, Conversation, Exchange, SesionHablada, describe, tail, voiced
from .dialogo import MAX_CALL, _plain
from .escucha import check
from .lectura import apocopar, numero
from .llamada import Decision, classify
from .reconocer import NoTranscript
from .sesion import TextoInvalido

# Valores de prueba, juntos para poder ajustarlos.
FOLLOW = 6  # Segundos para empezar a hablar tras una respuesta. No limitan la duración de la frase.
FOLLOWUPS = 2  # Continuaciones por llamada. Después hay que volver a decir «Alfred» o pulsar F9.
FOLLOW_LISTEN = FOLLOW + PHRASE + 2  # Una frase que empieza al final dura como una pregunta.

# Frases completas, sin acentos ni puntuación. Otra forma va a la IA como cualquier pregunta.
FAREWELLS = {"eso es todo", "gracias eso es todo", "eso es todo gracias", "termina la conversacion",
             "terminar la conversacion"}
ENDS = ("despedida", "sin permiso")  # Terminan la sesión. Lo demás vuelve a esperar el nombre.
UNCLEAR_FOLLOW = "No entendí la continuación. Di «Alfred» para seguir."


class SesionContinua(SesionHablada):
    guidance = SesionHablada.guidance + (
        " La persona puede seguir hablando sin decir tu nombre. Si te falta un dato imprescindible "
        "para responder, pregunta solo por ese dato, en una frase breve. Escribe los modelos de "
        "componentes con su grafía exacta, como AS5600, y solo si la conoces con certeza. No inventes "
        "referencias ni escribas números de serie o códigos personales."
    )


class Simulado:
    """Proveedor de prueba, sin red. Sus respuestas no dependen de lo que se diga."""
    provider = "un proveedor simulado sin conexión"

    def __init__(self, delay=.8):
        self.delay, self.count, self.closed = delay, 0, Event()

    def complete(self, instructions, items, tools, timeout, allow_tools=True):
        self.closed.wait(self.delay)  # Una espera parecida a la de la red, interrumpible al cerrar.
        self.count += 1
        said = sum(isinstance(item, Message) and item.role == "user" for item in items)
        count = "un mensaje tuyo" if said == 1 else f"{apocopar(numero(said))} mensajes tuyos"
        return Reply(f"Respuesta simulada {numero(self.count)}. En esta sesión llevo {count}. "
                     "No consulté a OpenAI.")

    def close(self):
        self.closed.set()


@dataclass(frozen=True)
class Block:
    """Lo que siguió a una llamada. Sin textos."""
    via: str  # «Alfred» o «botón»
    follow: bool  # Si la sesión tenía el seguimiento activado.
    answers: int
    end: str  # Por qué terminó el bloque.


class Continua(Conversation):
    follow = False  # La ventana lo fija antes de cada sesión. Se consume al empezar.
    codes = True  # Deletrea los modelos de componentes en la copia hablada.

    def run(self, cancel, emit, ask_now):
        """Devuelve por qué terminó. Nunca se escucha mientras se calcula o habla."""
        follow, self.follow = self.follow, False
        check(cancel)
        if self.device is not None:
            emit("device", self.device())  # Solo se muestra en la ventana.
        end = monotonic() + SESSION
        self.idle = monotonic() + IDLE
        pending = None
        while True:
            left = int(min(end, self.idle) - monotonic())
            if left < 3:
                return "límite de la sesión" if end <= self.idle else "un minuto sin llamadas"
            if pending is None:
                ask_now.clear()
                first = self._listen("nombre", cancel, emit, seconds=left, source=self._until(ask_now))
                manual = ask_now.is_set()
                if not manual and not self._called(first, cancel, emit):
                    continue
            else:
                first, manual, pending = pending, False, None
            reason, pending = self._block(first, manual, follow, end, cancel, emit)
            if reason in ENDS:
                return reason

    def _block(self, first, manual, follow, end, cancel, emit):
        """Saludo, pregunta y hasta FOLLOWUPS continuaciones. Devuelve el motivo y una llamada pendiente."""
        turn, answers, follows, pending = self._turn(first, manual, cancel, emit), 0, 0, None
        while True:
            emit("exchange", turn)
            self.idle = monotonic() + IDLE  # Solo un intercambio cuenta como interacción.
            answers += turn.outcome == "respondida"
            why = self._closing(turn, follow, follows, end)
            if why is None:
                # play vuelve cuando la salida terminó y se cerró. Falta la cola en la habitación.
                cancel.wait(TAIL)
                check(cancel)
                heard = self._listen("seguimiento", cancel, emit, threshold=first.threshold,
                                     seconds=FOLLOW_LISTEN, phrase=PHRASE, start=FOLLOW, source=self.source)
                if heard.audio is None:
                    if heard.reason == "frase incompleta":
                        emit("advice", heard.advice)
                    why = "sin continuación"
                else:
                    follows += 1
                    turn, why, pending = self._follow(heard, cancel, emit)
                    if turn is not None:
                        continue
            emit("block", Block("botón" if manual else "Alfred", follow, answers, why))
            return why, pending

    def _closing(self, turn, follow, follows, end):
        """Por qué no se abre el seguimiento, o None."""
        if turn.outcome != "respondida":
            return turn.outcome
        if turn.screen:
            return "respuesta en pantalla"
        if not follow:
            return "sin seguimiento"
        if follows >= FOLLOWUPS:
            return "límite de continuaciones"
        if min(end, self.idle) - monotonic() < FOLLOW:
            return "límite de la sesión"
        return None

    def _follow(self, heard, cancel, emit):
        """Devuelve el intercambio, o por qué no lo hubo y una llamada pendiente."""
        times = {"begin": heard.activity.start, "pause": monotonic() - heard.last_active}
        try:
            text, times["small"] = self._transcribe(heard, cancel, emit)
        except (NoTranscript, TextoInvalido):
            check(cancel)
            emit("advice", UNCLEAR_FOLLOW)  # Pudo ser otra voz. No se pide que repita en voz alta.
            return None, "continuación dudosa", None
        call = classify(text)
        if call is Decision.CALL and heard.activity.duration <= MAX_CALL:
            return None, "nueva llamada", heard  # Un saludo nuevo, sin enviar el nombre.
        if call in (Decision.CALL, Decision.SIMILAR):
            reason = Decision.UNCLEAR.value if call is Decision.CALL else call.value
            self.rejected[reason] += 1
            emit("rejected", reason)
            return None, "nombre dudoso", None
        return replace(self._send(text, heard, False, cancel, emit, times), follow=True), None, None

    def _send(self, text, heard, manual, cancel, emit, times):
        if _plain(text) in FAREWELLS:
            emit("question_text", text)
            return Exchange("despedida", manual, **times)
        return super()._send(text, heard, manual, cancel, emit, times)


def summary(history, rejected, totals, simulated=False):
    """Categorías y tiempos. Nunca lo que se dijo."""
    exchanges = [item for item in history if isinstance(item, Exchange)]
    blocks = [item for item in history if isinstance(item, Block)]
    lines = ["Alfred · Práctica 17 · conversación continua" + (" · SIMULACIÓN sin OpenAI" if simulated else ""),
             f"Seguimiento de {FOLLOW} s y {FOLLOWUPS} continuaciones por llamada. Segundos desde la última voz. "
             "El permiso en pantalla no cuenta"]
    if line := voiced(exchanges):
        via = Counter("continuación" if t.follow else "botón" if t.manual else "Alfred"
                      for t in exchanges if t.outcome == "respondida")
        lines.append(line + " · tras «Alfred» {} · tras el botón {} · en continuación {}".format(
            via["Alfred"], via["botón"], via["continuación"]))
    for i, turn in enumerate(exchanges, 1):
        lines.append(describe(turn, i, "continuación" if turn.follow else "botón" if turn.manual else "Alfred"))
    for i, block in enumerate(blocks, 1):
        lines.append(f"Llamada {i} · {block.via} · seguimiento {'activado' if block.follow else 'desactivado'}"
                     f" · respuestas {block.answers} · {'termina' if block.end in ENDS else 'vuelve'} por "
                     f"{block.end}")
    return "\n".join(lines + tail(rejected, totals))


def load(cancel, *, simulated=False):
    """Prepara todo en local. No lee la clave ni contacta con el proveedor."""
    session = (lambda: SesionContinua(Simulado())) if simulated else SesionContinua
    return conversacion.load(cancel, kind=Continua, session=session)
