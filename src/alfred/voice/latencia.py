"""Práctica 11. Cronometra Small y Serena con respuestas fijas, sin despacho."""
from dataclasses import dataclass
from statistics import median
from time import perf_counter

from .ajustes import GLOSSARY
from .capture import CaptureCancelled, CaptureError
from .ensayo import Prompt
from .final_frase import DICTATION_SILENCE, capture_auto
from .reconocer import recognize
from .serena import Serena, motor, reproducir

SHORT = "Aquí estoy. ¿Qué necesitas?"
LONG = "Aquí estoy. Si quieres, podemos revisar el circuito paso a paso antes de conectar el sensor a la placa."
REPLIES = (SHORT, LONG, SHORT, LONG, SHORT)
PROMPTS = tuple(
    Prompt("Respuesta breve" if reply == SHORT else "Respuesta larga", "Alfred, ¿estás ahí?",
           "Habla con naturalidad y espera a Serena. La respuesta es fija y se reproduce en voz alta.")
    for reply in REPLIES
)


@dataclass(frozen=True)
class Trial:
    text: str
    seconds: float
    limit: bool
    cold: bool
    closing: float
    whisper: float
    loading: float
    synthesis: float
    output: float
    wait: float


class Lab:
    """Conserva el motor de voz entre intentos, incluso al descartar una toma."""

    def __init__(self, *, record=capture_auto, decode=recognize, load=motor, play=reproducir, clock=perf_counter):
        self.record, self.decode = record, decode
        self.load, self.play, self.clock = load, play, clock
        self.model = None

    def measure(self, engine, cancel, emit, *, index):
        reply = REPLIES[index]
        last_active = output_start = started = None
        cold = self.model is None
        loading = 0.0

        def check():
            if cancel.is_set():
                raise CaptureCancelled

        def progress(sec, phase):
            nonlocal last_active
            if phase == "voz":
                last_active = self.clock()
            emit("progress", (sec, phase))

        def load():
            nonlocal loading
            check()
            if self.model is None:
                before = self.clock()
                self.model = self.load()
                loading = self.clock() - before
            return self.model

        def ready():
            nonlocal started
            started = self.clock()
            emit("status", "Serena está hablando    ·    Esc para detener")

        def play(samples, rate, token, _ready):
            nonlocal output_start
            check()
            output_start = self.clock()
            self.play(samples, rate, token, ready)

        check()
        end = self.record(cancel, progress, silence=DICTATION_SILENCE)
        closed = self.clock()
        check()
        emit("closed", end.seconds)
        if end.audio is None or last_active is None:
            raise CaptureError("No detecté voz. Espera «Habla ahora» y repite.")
        result = self.decode(engine, end.audio, cancel, beam_size=3, hotwords=GLOSSARY)
        decoded = self.clock()
        check()
        emit("status", "Micrófono cerrado    ·    Preparando la respuesta de prueba…")
        try:
            # Solo recibe la frase del guion. El dictado nunca se reproduce.
            Serena(cargar=load, salida=play).hablar((reply,), cancel, lambda *_: None)
        except CaptureCancelled:
            raise
        except Exception:
            raise CaptureError("Revisa el modelo de Serena y la salida de audio. Repite la toma.") from None
        check()
        if output_start is None or started is None:
            raise CaptureError("No pude confirmar el inicio de la reproducción. Repite la toma.")
        return Trial(result.text, end.seconds, end.reason == "límite", cold,
                     closed - last_active, decoded - closed, loading, output_start - decoded - loading,
                     started - output_start, started - last_active)


def summary(history):
    """Solo tiempos y opciones cerradas. La espera termina al iniciar el flujo de salida."""
    lines = ["Alfred · Práctica 11 · Small + Serena · segundos hasta iniciar la salida"]
    for reply, name in ((SHORT, "breve"), (LONG, "larga")):
        waits = [r.wait for i, (r, _) in enumerate(history)
                 if not r.cold and not r.limit and REPLIES[i] == reply]
        if waits:
            lines.append(f"Mediana {name} con Serena cargada · {median(waits):.2f} s · n={len(waits)}")
    for i, (r, rating) in enumerate(history):
        kind = "breve" if REPLIES[i] == SHORT else "larga"
        flags = (" · primera carga" if r.cold else "") + (" · límite" if r.limit else "")
        score = rating if rating in ("fluida", "aceptable", "lenta") else "sin valorar"
        lines.append(f"{i+1} · {kind}{flags} · cierre {r.closing:.2f} · Small {r.whisper:.2f} · "
                     f"carga {r.loading:.2f} · síntesis {r.synthesis:.2f} · salida {r.output:.2f} · "
                     f"espera {r.wait:.2f} · {score}")
    return "\n".join(lines)
