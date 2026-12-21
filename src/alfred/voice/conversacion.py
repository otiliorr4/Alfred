"""Práctica 16B. Conversación libre por voz con el núcleo de Alfred, en una sesión acotada."""
from collections import Counter
from dataclasses import dataclass
from time import monotonic

from alfred.agent import CANCELLED
from alfred.assistant import memory_request
from alfred.tools import PC_TOOLS, Permission
from . import dialogo, silero
from .capture import CaptureCancelled, CaptureError
from .dialogo import GREETING, MAX_CALL, Intent, intent, render
from .ensayo import load_small
from .escucha import MUTE_START, check, input_name, listen
from .lectura import chat, fragmentos
from .llamada import Decision, identify
from .reconocer import NoTranscript, recognize
from .serena import motor, reproducir
from .sesion import Sesion, TextoInvalido, validated

SESSION, IDLE = 300, 60  # Segundos. Límite de la sesión y espera máxima de una llamada.
QUESTION, PHRASE = 15, 12  # Escucha de la pregunta y duración máxima de la frase.
TAIL = .25  # Evita captar la cola del saludo.
UNCLEAR = "No te entendí bien. Llámame y repítelo."
ON_SCREEN = "Te dejé la respuesta en la pantalla."
NO_MEMORY = "En esta práctica no guardo recuerdos."
_TYPOGRAPHY = str.maketrans({"“": "«", "”": "»", "—": ",", "–": "-", "…": "."})


class SesionHablada(Sesion):
    """El mismo núcleo y su permiso para conversar, solo con consultas de lectura."""
    tools = tuple(tool for tool in PC_TOOLS if tool.permission is Permission.AUTOMATIC)
    offers = False
    guidance = (
        "Tus respuestas se leen en voz alta. Contesta con una a tres frases cortas y menos de 280 "
        "caracteres en total, en prosa, sin listas, código, enlaces ni símbolos. Escribe las unidades "
        "con palabras. Si el tema da para más, di lo esencial y ofrece seguir. Los mensajes vienen de "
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
    on_screen: bool = False


def speakable(text):
    """Tramos que Serena puede leer completos, o ninguno si la respuesta es para la pantalla."""
    return fragmentos(chat(text.translate(_TYPOGRAPHY)))


def summary(history, rejected, totals):
    lines = ["Alfred · Práctica 16B · Small + núcleo + Serena",
             "Segundos desde la última voz. El permiso en pantalla no cuenta"]
    for i, turn in enumerate(history, 1):
        line = f"{i} · {'botón' if turn.manual else 'Alfred'} · {turn.outcome}"
        for name, value in (("saludo", turn.greeting), ("pausa", turn.pause), ("Small", turn.small),
                            ("IA", turn.model), ("Serena", turn.voice), ("total", turn.total)):
            if value is not None:
                line += f" · {name} {value:.2f}"
        lines.append(line + (" · en pantalla" if turn.on_screen else ""))
    if rejected:
        lines.append("Sin saludo · " + " · ".join(f"{k} {n}" for k, n in sorted(rejected.items())))
    if totals.requests:
        lines.append(f"Consultas a la IA {totals.requests} · tokens de entrada {totals.input}"
                     f" · de salida {totals.output}")
    return "\n".join(lines)


class Conversation:
    def __init__(self, small, voice, greeting, session, *, speech=None, record=dialogo.take,
                 play=reproducir, source=listen, device=None):
        self.small, self.voice, self.greeting, self.session = small, voice, greeting, session
        self.speech, self.record, self.play = speech, record, play
        self.source, self.device = source, device
        self.rejected = Counter()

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
            emit("stage", "nombre")
            first = self._listen(cancel, emit, seconds=left, source=self._until(ask_now))
            manual = ask_now.is_set()
            if not manual and not self._called(first, cancel, emit):
                continue
            turn = self._turn(first, manual, cancel, emit)
            emit("exchange", turn)
            if turn.outcome == "sin permiso":
                return turn.outcome  # No volver a preguntar en cada llamada.
            idle = monotonic() + IDLE

    def _listen(self, cancel, emit, **options):
        heard = self.record(cancel, emit, speech=self.speech, **options)
        check(cancel)
        return heard

    def _until(self, ask_now):
        """El botón termina la espera del nombre sin aceptar otra palabra en su lugar."""
        def source(cancel, consume, **options):
            blocks = 0

            def step(*block):
                nonlocal blocks
                blocks += 1
                return consume(*block) or (ask_now.is_set() and blocks > MUTE_START)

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

    def _speak(self, parts, cancel, emit):
        """Reproduce en orden y devuelve cuándo empezó la primera salida."""
        started = []

        def ready():
            started.append(monotonic())
            if not cancel.is_set():
                emit("stage", "hablando")

        for count, part in enumerate(parts, 1):
            try:
                samples = render(self.voice, part, cancel) if isinstance(part, str) else part
            except InterruptedError:
                raise CaptureCancelled from None
            self.play(samples, self.voice.hz, cancel, ready)
            check(cancel)
            if len(started) != count:
                raise CaptureError("La salida no confirmó el inicio. Revisa las bocinas.")
        return started[0]

    def _turn(self, first, manual, cancel, emit):
        spoke = self._speak([self.greeting], cancel, emit)
        greeting = None if manual or first.audio is None else spoke - first.last_active
        cancel.wait(TAIL)
        check(cancel)
        emit("stage", "pregunta")
        heard = self._listen(cancel, emit, threshold=first.threshold, seconds=QUESTION, phrase=PHRASE,
                             source=self.source)
        if heard.audio is None:
            emit("advice", heard.advice)
            return Exchange(heard.reason, manual, greeting)
        closed = monotonic()
        times = {"greeting": greeting, "pause": closed - heard.last_active}
        emit("stage", "transcribiendo")
        try:
            text = validated(recognize(self.small, heard.audio, cancel, require_all=True, limit=PHRASE,
                                       max_new_tokens=128).text)
        except (NoTranscript, TextoInvalido):
            check(cancel)
            self._speak([UNCLEAR], cancel, emit)
            return Exchange("pregunta dudosa", manual, **times)
        written = monotonic()
        times["small"] = written - closed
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
        parts = speakable(answer)
        spoke = self._speak(parts or [ON_SCREEN], cancel, emit)
        return Exchange(outcome, manual, **times, voice=spoke - thought,
                        total=spoke - heard.last_active - waited, on_screen=not parts)


def load(cancel):
    """Prepara todo en local. No lee la clave ni contacta con el proveedor."""
    check(cancel)
    small = load_small()
    check(cancel)
    speech = silero.load()
    voice = motor()
    greeting = render(voice, GREETING, cancel)
    import alfred.llm  # noqa: F401  Su importación tarda y contaría en la primera respuesta.
    check(cancel)
    return Conversation(small, voice, greeting, SesionHablada(), speech=speech, device=input_name)
