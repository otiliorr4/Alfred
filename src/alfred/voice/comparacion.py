"""Dos lecturas del mismo recorte. Ninguna da permiso para actuar."""
from dataclasses import dataclass
from threading import Event
from time import perf_counter

from alfred.voice.capture import CaptureCancelled, CaptureError, MODEL_RATE, capture
from alfred.voice.reconocer import Result, recognize


class ConNombre:
    """Cambia un único parámetro del motor. No corrige ni sustituye texto."""
    def __init__(self, model):
        self.model = model

    def transcribe(self, samples, **options):
        return self.model.transcribe(samples, hotwords="Alfred", **options)


@dataclass(frozen=True)
class Par:
    normal: Result | None
    nombre: Result | None
    seconds: float
    latency: float

    @property
    def text(self) -> str:
        a = self.normal.text if self.normal else "Sin texto claro"
        b = self.nombre.text if self.nombre else "Sin texto claro"
        return f"A   ·   {a}\nB   ·   {b}"


def comparar(model, audio, cancel: Event) -> Par:
    def leer(engine):
        if cancel.is_set():
            raise CaptureCancelled
        try:
            return recognize(engine, audio, cancel)
        except CaptureError:
            return None

    inicio = perf_counter()
    a = leer(model)
    b = leer(ConNombre(model))
    if cancel.is_set():
        raise CaptureCancelled
    if not (a or b):
        raise CaptureError("Ninguna variante obtuvo texto claro. Repite con otra frase.")
    return Par(a, b, len(audio) / MODEL_RATE, perf_counter() - inicio)


def tomar(model, cancel: Event, notify) -> Par:
    audio = capture(cancel, lambda sec, db: notify("progress", (sec, db)))
    if cancel.is_set():
        raise CaptureCancelled
    notify("transcribing", len(audio) / MODEL_RATE)
    return comparar(model, audio, cancel)
