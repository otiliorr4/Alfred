"""Práctica 16B. Conversación libre por voz con el núcleo de Alfred, en una sesión acotada."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from time import monotonic

from alfred.agent import CANCELLED
from alfred.assistant import memory_request
from alfred.tools import PC_TOOLS, Permission
from . import dialogo, silero
from .capture import CaptureCancelled, CaptureError, FPS
from .dialogo import GREETING, MAX_CALL, Intent, intent, render
from .ensayo import load_small
from .escucha import MUTE_START, check, input_name, listen
from .llamada import Decision, identify
from .reconocer import NoTranscript, recognize
from .respuesta import spoken
from .serena import motor, recortar, reproducir
from .sesion import Sesion, TextoInvalido, validated

SPEED = 1.10  # Ritmo de Serena en esta práctica. Las demás conservan 1.05.
SESSION, IDLE = 300, 60  # Segundos. Límite de la sesión y espera máxima de una llamada.
QUESTION, PHRASE = 15, 12  # Escucha de la pregunta y duración máxima de la frase.
TAIL = .25  # Evita captar la cola del saludo.
UNCLEAR = "No te entendí bien. Llámame y repítelo."
ON_SCREEN = "Te dejé la respuesta en la pantalla."
NO_MEMORY = "En esta práctica no guardo recuerdos."
UNREAD = "Serena no pudo terminar la lectura. La respuesta completa está en la pantalla."
# Silencio que se conserva alrededor de cada tramo, en segundos. Abrir la salida añade cerca de 0.14.
LEAD, SENTENCE, CLAUSE = .12, .2, .05


class SesionHablada(Sesion):
    """El mismo núcleo y su permiso para conversar, solo con consultas de lectura."""
    tools = tuple(tool for tool in PC_TOOLS if tool.permission is Permission.AUTOMATIC)
    offers = False
    guidance = (
        "Tus respuestas se leen en voz alta. Contesta con una a tres frases, cada una de menos de 20 "
        "palabras, y menos de 280 caracteres en total. Escribe en prosa, sin listas, negritas, código, "
        "enlaces ni símbolos. Escribe con palabras las unidades y los signos, y los números sin "
        "separador de miles. Si el tema da para más, di lo esencial y ofrece seguir. Los mensajes vienen de "
        "un dictado y pueden tener errores: si algo no cuadra, pregunta. Aquí solo puedes consultar la "
        "fecha y hora, el estado del equipo y el disco. No puedes abrir programas ni páginas, ni "
        "guardar recuerdos. El contexto se pierde al cerrar la ventana."
    )

    def __init__(self, model=None):
        super().__init__(model)
        self.waited = 0.  # Lo que la persona tardó en decidir no es latencia.

    def ask(self, question):
        started = monotonic()
        try:
            return super().ask(question)
        finally:
            self.waited += monotonic() - started

    def converse(self, text, cancel, emit):
        value = validated(text)
        return self._exclusive(lambda: self._chat(value, cancel), cancel, emit)

    @property
    def allowed(self):
        return bool(self.assistant.privacy().consent)

    @property
    def answered(self):
        turns = self.assistant.agent.turns
        return bool(turns and turns[-1].answer)


class Paced:
    """La misma voz con otro ritmo."""
    def __init__(self, voice, speed=SPEED):
        self.voice, self.speed, self.hz = voice, speed, voice.hz

    def render(self, phrase, rng, *, cancel):
        return self.voice.render(phrase, rng, cancel=cancel, speed=self.speed)


@dataclass(frozen=True)
class Exchange:
    """Categorías y tiempos. Nunca la pregunta ni la respuesta."""
    outcome: str
    manual: bool
    greeting: float | None = None  # Desde la última voz hasta el saludo.
    pause: float | None = None
    small: float | None = None
    model: float | None = None
    voice: float | None = None
    total: float | None = None  # Desde la última voz hasta la respuesta, sin contar el permiso.
    screen: str = ""  # Por qué la respuesta quedó solo en pantalla.
    joins: tuple = ()  # Un Join por cada cambio de tramo.
    follow: bool = False  # Práctica 17. Llegó como continuación, sin nombre ni botón.
    begin: float | None = None  # Práctica 17. Segundos hasta que empezó a hablar en el seguimiento.


@dataclass(frozen=True)
class Join:
    """Paso de un tramo al siguiente, en segundos."""
    silence: float  # Estimado, desde la última voz de uno hasta la primera del otro.
    ready: float  # Cuánto tardó en prepararse el siguiente.


@dataclass(frozen=True)
class Part:
    samples: object
    first: float  # Dónde empieza y dónde acaba la voz dentro del audio.
    last: float
    ready: float


def voiced(history):
    """Línea con las respuestas reproducidas por voz y los avisos de pantalla, o vacía."""
    answers = [turn for turn in history if turn.outcome == "respondida"]
    if not answers:
        return ""
    shown = Counter(turn.screen for turn in answers if turn.screen)
    line = f"Respuestas de la IA {len(answers)} · reproducidas por voz {len(answers) - shown.total()}"
    return line + f" · solo aviso de pantalla {shown.total()}" + (
        " (" + ", ".join(f"{k} {n}" for k, n in sorted(shown.items())) + ")" if shown else "")


def describe(turn, i, via):
    """Una línea de tiempos y categorías. Nunca contiene lo que se dijo."""
    line = f"{i} · {via} · {turn.outcome}"
    for name, value in (("empezó a hablar", turn.begin), ("saludo", turn.greeting), ("pausa", turn.pause),
                        ("Small", turn.small), ("IA", turn.model), ("Serena", turn.voice),
                        ("total", turn.total)):
        if value is not None:
            line += f" · {name} {value:.2f}"
    if turn.joins:
        line += " · silencio entre tramos " + " y ".join(f"{j.silence:.2f}" for j in turn.joins)
        line += " · preparación " + " y ".join(f"{j.ready:.2f}" for j in turn.joins)
    return line + (f" · en pantalla por {turn.screen}" if turn.screen else "")


def tail(rejected, totals):
    lines = []
    if rejected:
        lines.append("Sin saludo · " + " · ".join(f"{k} {n}" for k, n in sorted(rejected.items())))
    if totals.requests:
        lines.append(f"Consultas a la IA {totals.requests} · tokens de entrada {totals.input}"
                     f" · de salida {totals.output}")
    return lines


def summary(history, rejected, totals):
    lines = ["Alfred · Práctica 16B · Small + núcleo + Serena",
             "Segundos desde la última voz. El permiso en pantalla no cuenta"]
    if line := voiced(history):
        lines.append(line)
    for i, turn in enumerate(history, 1):
        lines.append(describe(turn, i, "botón" if turn.manual else "Alfred"))
    return "\n".join(lines + tail(rejected, totals))


class Conversation:
    def __init__(self, small, voice, greeting, session, *, speech=None, record=dialogo.take,
                 play=reproducir, source=listen, device=None):
        self.small, self.voice, self.greeting, self.session = small, voice, greeting, session
        self.speech, self.record, self.play = speech, record, play
        self.source, self.device = source, device
        self.rejected = Counter()

    codes = False  # La 17 deletrea las referencias técnicas en la copia hablada.

    def run(self, cancel, emit, ask_now):
        """Devuelve por qué terminó. Cada escucha se cierra antes de calcular, enviar o hablar."""
        check(cancel)
        if self.device is not None:
            emit("device", self.device())  # Solo se muestra en la ventana.
        end = monotonic() + SESSION
        idle = monotonic() + IDLE
        while True:
            left = int(min(end, idle) - monotonic())
            if left < 3:
                return "límite de la sesión" if end <= idle else "un minuto sin llamadas"
            ask_now.clear()
            first = self._listen("nombre", cancel, emit, seconds=left, source=self._until(ask_now))
            manual = ask_now.is_set()
            if not manual and not self._called(first, cancel, emit):
                continue
            turn = self._turn(first, manual, cancel, emit)
            emit("exchange", turn)
            if turn.outcome == "sin permiso":
                return turn.outcome  # No volver a preguntar en cada llamada.
            idle = monotonic() + IDLE

    def _listen(self, stage, cancel, emit, *, source, **options):
        """Invita a hablar cuando la entrada ya entrega audio, no al pedir que se abra."""
        def announced(cancel, consume, **limits):
            blocks, invited = 0, False

            def step(block, *rest):
                nonlocal blocks, invited
                blocks += 1
                if not invited and (blocks > MUTE_START or block.any()):
                    invited = True
                    emit("stage", stage)
                return consume(block, *rest)

            return source(cancel, step, **limits)

        heard = self.record(cancel, emit, speech=self.speech, source=announced, **options)
        check(cancel)
        return heard

    def _until(self, ask_now):
        """El botón termina la espera del nombre sin aceptar otra palabra en su lugar.

        Antes deja medir el fondo. Si lo midiera la pregunta, una voz inmediata subiría el umbral.
        """
        def source(cancel, consume, **options):
            blocks = 0

            def step(*block):
                nonlocal blocks
                blocks += 1
                return consume(*block) or (ask_now.is_set() and blocks >= MUTE_START + FPS)

            return self.source(cancel, step, **options)
        return source

    def _called(self, heard, cancel, emit):
        """Solo «Alfred» aislado. La tolerancia de la 16A a «Alfredo» no se aplica aquí."""
        reason = heard.reason
        if heard.audio is not None:
            call = identify(self.small, heard.audio, cancel)
            check(cancel)
            if call is Decision.CALL and heard.activity.duration <= MAX_CALL:
                return True
            reason = (Decision.UNCLEAR if call is Decision.CALL else call).value
        if reason != "sin actividad":
            self.rejected[reason] += 1
            emit("rejected", reason)
        return False

    def _prepare(self, part, final, cancel):
        """Sintetiza un tramo y ajusta su silencio exterior. El último conserva su final."""
        started = monotonic()
        try:
            samples = self._synth(part, cancel) if isinstance(part, str) else part
        except (InterruptedError, CaptureCancelled):
            raise CaptureCancelled from None
        except Exception:
            raise CaptureError(UNREAD) from None
        after = None if final else SENTENCE if part[-1] in ".!?" else CLAUSE
        samples, first, last = recortar(samples, self.voice.hz, LEAD, after)
        return Part(samples, first, last, monotonic() - started)

    def _synth(self, part, cancel):
        return render(self.voice, part, cancel)

    def _speak(self, parts, cancel, emit):
        """Lee en orden. Mientras suena un tramo prepara solo el siguiente.

        Devuelve cuándo empezó la primera voz y los cambios de tramo.
        """
        begun, ended, joins = None, 0., []
        with ThreadPoolExecutor(max_workers=1) as pool:
            part = self._prepare(parts[0], len(parts) == 1, cancel)
            for i in range(1, len(parts) + 1):
                pending, started = None, []

                def ready():
                    nonlocal pending
                    started.append(monotonic())
                    if cancel.is_set():
                        return
                    if i < len(parts):
                        pending = pool.submit(self._prepare, parts[i], i + 1 == len(parts), cancel)
                    emit("stage", "hablando")

                self.play(part.samples, self.voice.hz, cancel, ready)
                check(cancel)
                if len(started) != 1:
                    raise CaptureError("La salida no confirmó el inicio. Revisa las bocinas.")
                voiced = started[0] + part.first
                if begun is None:
                    begun = voiced
                else:
                    joins.append(Join(voiced - ended, part.ready))
                ended = started[0] + part.last
                if pending is not None:
                    part = pending.result()
                    check(cancel)
        return begun, tuple(joins)

    def _turn(self, first, manual, cancel, emit):
        spoke, _ = self._speak([self.greeting], cancel, emit)
        greeting = None if manual or first.audio is None else spoke - first.last_active
        cancel.wait(TAIL)
        check(cancel)
        heard = self._listen("pregunta", cancel, emit, threshold=first.threshold, seconds=QUESTION,
                             phrase=PHRASE, source=self.source)
        if heard.audio is None:
            emit("advice", heard.advice)
            return Exchange(heard.reason, manual, greeting)
        times = {"greeting": greeting, "pause": monotonic() - heard.last_active}
        try:
            text, times["small"] = self._transcribe(heard, cancel, emit)
        except (NoTranscript, TextoInvalido):
            check(cancel)
            self._speak([UNCLEAR], cancel, emit)
            return Exchange("pregunta dudosa", manual, **times)
        return self._send(text, heard, manual, cancel, emit, times)

    def _transcribe(self, heard, cancel, emit):
        """Devuelve el texto validado y lo que tardó Small."""
        closed = monotonic()
        emit("stage", "transcribiendo")
        text = validated(recognize(self.small, heard.audio, cancel, require_all=True, limit=PHRASE,
                                   max_new_tokens=128).text)
        return text, monotonic() - closed

    def _send(self, text, heard, manual, cancel, emit, times):
        """Respuestas locales, o el núcleo con su permiso. Lee la respuesta o avisa de la pantalla."""
        written = monotonic()
        emit("question_text", text)
        if intent(text) is Intent.STOP:
            return Exchange("cancelación verbal", manual, **times)

        waited = 0.
        if memory_request(text):
            answer, outcome = NO_MEMORY, "recuerdo no guardado"
        else:
            emit("stage", "pensando")
            before = self.session.waited
            answer = self.session.converse(text, cancel, emit)
            check(cancel)
            waited = self.session.waited - before
            times["model"] = monotonic() - written - waited
            if answer == CANCELLED:
                raise CaptureCancelled
            outcome = ("sin permiso" if not self.session.allowed else
                       "respondida" if self.session.answered else "sin respuesta de la IA")
        thought = monotonic()
        emit("answer", answer)
        parts, screen = spoken(answer, codes=self.codes)
        spoke, joins = self._speak(parts or [ON_SCREEN], cancel, emit)
        return Exchange(outcome, manual, **times, voice=spoke - thought,
                        total=spoke - heard.last_active - waited, screen=screen, joins=joins)


def load(cancel, *, kind=Conversation, session=SesionHablada):
    """Prepara todo en local. No lee la clave ni contacta con el proveedor."""
    check(cancel)
    small = load_small()
    check(cancel)
    speech = silero.load()
    voice = Paced(motor())
    greeting = render(voice, GREETING, cancel)
    import alfred.llm  # noqa: F401  Su importación tarda y contaría en la primera respuesta.
    check(cancel)
    return kind(small, voice, greeting, session(), speech=speech, device=input_name)
