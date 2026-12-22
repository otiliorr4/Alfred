"""Práctica 16A. Dos escuchas breves separadas por la voz de Serena."""
from dataclasses import dataclass
from enum import Enum
import re
from time import monotonic
import unicodedata

import numpy as np

from alfred.tools import Action, Permission, PC_TOOLS, catalog, execute
from . import silero
from .capture import CaptureError, FPS, OPEN, SECONDS, _resample
from .ensayo import load_small
from .escucha import CloseError, MUTE_START, SOFT_OPEN, VOICED_PRE, Segmenter, check, input_name, listen
from .lectura import hora
from .llamada import Decision, classify, identify
from .reconocer import NoTranscript, recognize
from .serena import motor, nivel, reproducir

GREETING = "¿Sí, señor?"
MAX_CALL = 1.2  # Ambos nombres duran menos. Más voz indica una mención, aunque Small solo escriba el nombre.
START_GRACE = .8  # Silero confirma la voz hasta 0.4 s tarde y abrir pide otras tramas fuertes.
MIN_PHRASE = .2  # Un golpe o la cola del saludo duran menos que «Alfred» o «La hora».
CLOCK = catalog(*PC_TOOLS)["obtener_fecha_hora"]

# Prefijos y preguntas completos. Una negación, otro objeto o una segunda
# instrucción dejan la frase fuera de esta gramática.
REQUEST = re.compile(
    r"(?:(?:dime|dame|me dices|me das|me dirias|me puedes decir|me podrias decir|"
    r"puedes decirme|podrias decirme) )?(.+)"
)
TIME_QUESTIONS = {
    "hora", "la hora", "que hora es", "que horas son", "que hora es ahora",
    "que horas son ahora", "tienes la hora", "la hora actual", "cual es la hora",
}
DATE_QUESTIONS = {
    "fecha", "la fecha", "la fecha de hoy", "que dia es hoy", "que dia era hoy", "que dia es",
    "que fecha es hoy", "que fecha es", "cual es la fecha", "cual es la fecha de hoy",
    "cual es la fecha actual", "la fecha actual", "a que fecha estamos", "que dia estamos",
    "a que dia estamos", "que dia de la semana es hoy",
}
# Lo que Small escribe a veces al oír «La hora» y «¿Qué día es hoy?». Solo como frase completa.
MISHEARD = {"laura": "la hora", "que dia soy": "que dia es hoy"}
# Una «d» final marcada basta para que Small escriba «Alfredo». Solo la 16A lo acepta.
CALLS = (Decision.CALL, Decision.SIMILAR)


class Intent(Enum):
    TIME = "hora"
    DATE = "fecha"
    UNKNOWN = "fuera de alcance"
    UNCLEAR = "pregunta dudosa"
    STOP = "cancelación verbal"


def _plain(text):
    """Sin acentos, puntuación exterior, «Alfred» inicial ni «por favor»."""
    plain = unicodedata.normalize("NFC", text.casefold()).translate(str.maketrans("áéíóú", "aeiou"))
    plain = " ".join(re.sub(r"[,¿¡?!…]", " ", plain).split()).strip(". ")
    return plain.removeprefix("alfred ").removeprefix("por favor ").removesuffix(" por favor")


def intent(text):
    """Comparación de frases completas. El texto nunca es un argumento de herramienta."""
    if not text.isprintable() or len(text) > 100:
        return Intent.UNKNOWN
    plain = _plain(text)
    if plain in ("cancelar", "cancela", "nada", "olvidalo", "para", "detente", "nada gracias",
                 "no gracias"):
        return Intent.STOP
    plain = MISHEARD.get(plain, plain)
    match = REQUEST.fullmatch(plain)
    if match and match[1] in TIME_QUESTIONS:
        return Intent.TIME
    if match and match[1] in DATE_QUESTIONS:
        return Intent.DATE
    return Intent.UNKNOWN


def answer(kind, cancel):
    check(cancel)
    if kind is Intent.UNCLEAR:
        return "No alcancé a entender la pregunta."
    if kind is Intent.UNKNOWN:
        return "No entendí la pregunta. Prueba con la hora o la fecha."
    if kind not in (Intent.TIME, Intent.DATE):
        return None
    action = Action.parse(CLOCK, "{}")
    result = execute(action, lambda a: a.tool is CLOCK and CLOCK.permission is Permission.AUTOMATIC
                     and not cancel.is_set())
    check(cancel)
    if not result.ok:
        raise CaptureError("No se pudo consultar el reloj del equipo.")
    try:
        return hora(result.text, kind.value)
    except (ValueError, TypeError):
        raise CaptureError("El reloj devolvió un dato que no pude verificar.") from None


@dataclass(frozen=True)
class Activity:
    start: float
    duration: float


@dataclass(frozen=True)
class Turn:
    call: str
    greeting: float | None = None
    question: str | None = None
    reply: float | None = None
    rejected: Activity | None = None
    name_gate: str = ""
    question_gate: str = ""
    advice: str = ""  # Solo para la pantalla. No pasa al resumen.
    misheard: bool = False  # La hora o la fecha se obtuvo mediante MISHEARD.


def summary(turns, discarded=0):
    lines = ["Alfred · Práctica 16A · Small + Serena · local",
             "Espera desde última actividad hasta inicio de salida"]
    for i, turn in enumerate(turns, 1):
        line = f"{i} · {turn.call}"
        if turn.greeting is not None:
            line += f" · saludo {turn.greeting:.2f} s · {turn.question}"
            if turn.question in (Intent.TIME.value, Intent.DATE.value):
                line += " por confusión admitida" if turn.misheard else " directa"
        if turn.reply is not None:
            line += f" · respuesta {turn.reply:.2f} s"
        if turn.name_gate:
            line += f" · nombre {turn.name_gate}"
        if turn.question_gate:
            line += f" · pregunta {turn.question_gate}"
        if turn.rejected is not None:
            phase = "nombre" if turn.greeting is None else "pregunta"
            line += (f" · actividad ({phase}) desde {turn.rejected.start:.2f} s"
                     f" · duración {turn.rejected.duration:.2f} s")
        lines.append(line)
    if discarded:
        lines.append(f"Intentos sin resultado, cancelados o con error · {discarded}")
    return "\n".join(lines)


@dataclass(frozen=True)
class Heard:
    audio: np.ndarray | None
    last_active: float = 0
    threshold: float | None = None
    reason: str = ""
    activity: Activity | None = None
    gate_info: str = ""
    advice: str = ""


def _advice(gate, brief):
    """Qué puede hacer la persona cuando Small no recibió una frase."""
    if gate.active or gate.long_count:
        return "El sonido no terminó a tiempo. Deja un segundo de silencio y aléjate de ruidos constantes."
    if brief:
        return "Solo oí sonidos muy breves. Di la frase seguida y con tu voz normal."
    if gate.noise_frames >= MIN_PHRASE * FPS:
        return "Oí ruido, pero no una voz clara. Acércate al micrófono y repite."
    if gate.signal_peak < -65:
        return "Casi no llegó sonido. Revisa en Windows qué micrófono se usa y su volumen."
    if not gate.soft and gate.signal_peak >= gate.threshold - 3:
        return "Faltó poco. Acércate al micrófono o marca «Voz suave»."
    return "No oí nada por encima del ruido. La barra de nivel debe subir al hablar. Acércate o revisa el micrófono."


def _miss(heard, text):
    if heard.activity is not None and heard.activity.start < .1:
        return "El sonido empezó casi al abrir el micrófono. Espera la señal y repite."
    return text


def _gate_info(gate):
    """Solo niveles agregados y la vía que abrió, sin audio ni transcripción."""
    if gate.threshold is None:
        return ""
    noise = gate.noise_frames / FPS
    noise = f" · ruido sin voz {noise:.2f} s" if noise >= MIN_PHRASE else ""
    if gate.used_soft or gate.max_high == OPEN:
        return (f"apertura {'suave' if gate.used_soft else 'normal'}"
                f" · máx. {gate.signal_peak - gate.threshold:+.0f} dB sobre el umbral{noise}")
    ms = 1000 // FPS
    info = (f"máx. {gate.signal_peak:.1f} dBFS · umbral {gate.threshold:.1f} dBFS"
            f" · normal {gate.max_high*ms}/{OPEN*ms} ms")
    if gate.soft:
        info += f" · suave {gate.max_soft*ms}/{SOFT_OPEN*ms} ms"
    return info + noise


def take(cancel, emit, *, threshold=None, source=listen, soft=False, speech=None, seconds=None,
         phrase=SECONDS, start=None):
    """Cierra la entrada antes de remuestrear. Reutiliza el fondo solo en la pregunta.

    Con start (17), la voz debe empezar en esos segundos desde que llega audio. Una frase que
    empieza a tiempo puede terminar después, con los límites de siempre. Si al vencer acaba de
    sonar algo fuerte, espera como mucho START_GRACE a que el detector confirme la voz.
    """
    options = {} if seconds is None else {"seconds": seconds}
    gate = Segmenter(threshold=threshold, soft=soft, early=True,
                     speech=speech() if speech is not None else None, phrase=phrase)
    segment = rate = live = None
    brief = loud_at = 0
    level, heard = -120., False
    label = "Pregunta ahora" if threshold is not None else "Di el nombre ahora"

    def consume(block, received, hz):
        nonlocal segment, rate, brief, level, heard, live, loud_at
        found = gate.feed(block, received)
        rate = hz
        if found is not None and found.duration < MIN_PHRASE:
            brief += 1  # Sigue en la misma entrada y con el mismo límite de 8 s.
        else:
            segment = found
        if start is not None and segment is None and not gate.active and gate.threshold is not None:
            if live is None and (block.any() or gate.frames > MUTE_START):
                live = gate.frames - 1  # Desde que llega audio, como la invitación a hablar.
            if gate.level >= gate.threshold:
                loud_at = gate.frames
            waited = (gate.frames - live) / FPS if live is not None else 0
            if waited >= start + START_GRACE or (waited >= start and gate.frames - loud_at >= VOICED_PRE):
                return True
            if gate.frames % 5 == 0:
                emit("window", max(0., start - waited))
        level, heard = max(level, gate.level), heard or gate.active
        if gate.frames == 1 or gate.frames % 5 == 0:
            phase = "Guarda silencio" if gate.threshold is None else label
            emit("listening", (phase, gate.frames / FPS))
            emit("level", (level, heard))
            level, heard = -120., False
        return segment is not None or gate.long_count > 0

    check(cancel)
    emit("opening", None)
    try:
        check(cancel)
        source(cancel, consume, single=True, **options)
    except CloseError:
        raise
    except Exception:
        emit("closed", None)
        raise
    emit("closed", None)
    check(cancel)
    if gate.peak < -100:
        raise CaptureError("No llegó señal. Revisa el micrófono de Windows.")
    if segment is None:
        reason = ("frase incompleta" if gate.active or gate.long_count else
                  "solo sonidos breves" if brief else "sin actividad")
        # El fondo ya medido sirve para la pregunta si F9 terminó la espera del nombre (16B).
        return Heard(None, threshold=gate.threshold, reason=reason, gate_info=_gate_info(gate), advice=_advice(gate, brief))
    audio = _resample(segment.audio, rate)
    check(cancel)
    return Heard(audio, segment.last_active, gate.threshold,
                 activity=Activity(segment.start, segment.duration), gate_info=_gate_info(gate))


def render(voice, phrase, cancel):
    check(cancel)
    samples = voice.render(phrase, np.random.default_rng(1071), cancel=cancel)
    check(cancel)
    return nivel(samples)


class Dialogue:
    def __init__(self, small, voice, greeting, *, record=take, play=reproducir, device=None,
                 speech=None):
        self.small, self.voice, self.greeting = small, voice, greeting
        self.record, self.play, self.device = record, play, device
        self.speech = speech

    def run(self, cancel, emit, *, preview=None, soft=False):
        def speak(phrase, samples, last):
            started = None

            def ready():
                nonlocal started
                started = monotonic()
                if not cancel.is_set():
                    emit("speaking", phrase)

            check(cancel)
            self.play(samples, self.voice.hz, cancel, ready)
            check(cancel)
            if started is None:
                raise CaptureError("La salida no confirmó el inicio. Revisa las bocinas.")
            return started - last

        check(cancel)
        if self.device is not None:
            emit("device", self.device())  # Solo se muestra en la ventana.
        options = {"soft": True} if soft else {}
        if self.speech is not None:
            options["speech"] = self.speech  # Cada escucha crea su propio detector.
        first = self.record(cancel, emit, **options)
        check(cancel)
        if first.audio is None:
            return Turn(first.reason, name_gate=first.gate_info, advice=first.advice)

        def missed(text):
            if preview is not None and classify(text) not in CALLS:
                preview(text)

        call = identify(self.small, first.audio, cancel, on_miss=missed)
        check(cancel)
        longer = (call in CALLS and first.activity is not None
                  and first.activity.duration > MAX_CALL)
        if longer:
            call = Decision.UNCLEAR
        if call not in CALLS:
            advice = ("La llamada duró más de 1.2 s. Di solo «Alfred» y espera el saludo." if longer else
                      "Di solo «Alfred». La pregunta va después del saludo." if call is Decision.MENTION else
                      _miss(first, "Repite solo el nombre, cerca del micrófono."))
            return Turn(call.value, rejected=first.activity, name_gate=first.gate_info, advice=advice)

        wait = speak(GREETING, self.greeting, first.last_active)
        # Evita abrir durante la cola de salida de las bocinas.
        emit("pause", None)
        cancel.wait(.25)
        check(cancel)
        second = self.record(cancel, emit, threshold=first.threshold, **options)
        check(cancel)
        gates = {"name_gate": first.gate_info, "question_gate": second.gate_info}
        if second.audio is None:
            return Turn(call.value, wait, second.reason, advice=second.advice, **gates)
        try:
            text = recognize(self.small, second.audio, cancel, require_all=True).text
            kind = intent(text)
            misheard = _plain(text) in MISHEARD
            if preview is not None and kind is Intent.UNKNOWN and not cancel.is_set():
                preview(text)
            del text
        except NoTranscript:
            kind, misheard = Intent.UNCLEAR, False
        check(cancel)
        phrase = answer(kind, cancel)
        if phrase is None:
            return Turn(call.value, wait, kind.value, **gates)
        emit("preparing", None)
        reply = speak(phrase, render(self.voice, phrase, cancel), second.last_active)
        failed = kind in (Intent.UNKNOWN, Intent.UNCLEAR)
        rejected = second.activity if failed else None
        advice = _miss(second, "Prueba con «La hora» o «La fecha».") if failed else ""
        return Turn(call.value, wait, kind.value, reply, rejected, advice=advice, misheard=misheard, **gates)


def load(cancel):
    check(cancel)
    small = load_small()
    check(cancel)
    speech = silero.load()
    check(cancel)
    voice = motor()
    return Dialogue(small, voice, render(voice, GREETING, cancel), device=input_name, speech=speech)
