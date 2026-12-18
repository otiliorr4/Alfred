"""Prácticas 10 y 10B. Fin de frase sobre tramas de 20 ms en vivo o en una toma fija."""
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event

import numpy as np

from .capture import (
    FPS, MODEL_RATE, OPEN, POST, PRE, SECONDS, CaptureCancelled, CaptureError,
    _db, _record, _resample,
)

CALIBRATION = 0.5
SILENCE = 0.8
VALIDATION_SILENCE = 1.0
MAX_SECONDS = SECONDS
MARGINS = (600, 800, 1000, 1200)
REFERENCE_MS = MAX_SECONDS * 1000
_BACKGROUND = round(CALIBRATION * FPS)


@dataclass(frozen=True)
class Gate:
    """Medidas de apertura sin conservar el audio ni los niveles por trama."""
    background_db: float
    threshold_db: float
    peak_db: float
    max_run_ms: int


@dataclass(frozen=True)
class Endpoint:
    audio: np.ndarray | None
    seconds: float
    reason: str
    posterior: bool = False
    gate: Gate | None = None


def _edge(frame: int, rate: int) -> int:
    return (frame * rate + FPS // 2) // FPS


class _Detector:
    """Recibe prefijos crecientes y procesa cada trama completa una sola vez."""

    def __init__(self, cancel: Event, progress: Callable[[float, str], None] | None = None,
                 silence: float = SILENCE):
        self.cancel = cancel
        self.quiet = round(silence * FPS)
        self.progress = progress
        self.background = []
        self.frame = self.high = 0
        self.start = self.end = None
        self.floor = self.threshold = 0.0
        self.peak = -120.0
        self.max_high = 0

    def frames(self, audio: np.ndarray, rate: int):
        """Avanza el mismo detector tanto para la captura real como para la simulación."""
        while _edge(self.frame + 1, rate) <= len(audio):
            if self.cancel.is_set():
                raise CaptureCancelled
            chunk = audio[_edge(self.frame, rate):_edge(self.frame + 1, rate)]
            if not np.isfinite(chunk).all():
                raise CaptureError("La entrada de audio no es válida. Revisa el micrófono.")
            level = _db(chunk)
            self.frame += 1
            if self.frame > _BACKGROUND:
                self.peak = max(self.peak, level)
            if self.frame <= _BACKGROUND:
                self.background.append(level)
                phase = "fondo"
                if self.frame == _BACKGROUND:
                    self.floor = float(np.median(self.background))
                    self.threshold = max(-65.0, self.floor + 10)
                    phase = "espera"
            elif self.start is None:
                self.high = self.high + 1 if level >= self.threshold else 0
                self.max_high = max(self.max_high, self.high)
                phase = "espera"
                if self.high == OPEN:
                    self.start = self.frame - OPEN
                    self.end = self.frame
                    phase = "voz"
            elif level >= self.threshold - 4:
                self.end = self.frame
                phase = "voz"
            else:
                phase = "pausa"
            yield phase, level

    def update(self, audio: np.ndarray, rate: int) -> bool:
        for phase, _ in self.frames(audio, rate):
            if self.progress is not None:
                self.progress(self.frame / FPS, phase)
            if self.end is not None and self.frame - self.end >= self.quiet:
                return True
        return False


def _capture(cancel, progress, stop_when=None):
    if cancel.is_set():
        raise CaptureCancelled
    try:
        audio, rate = _record(cancel, progress, stop_when=stop_when)
    except (CaptureCancelled, CaptureError):
        raise
    except Exception:
        raise CaptureError("No se pudo grabar. Revisa la entrada y el permiso de micrófono de Windows.") from None
    if cancel.is_set():
        raise CaptureCancelled
    if not len(audio) or np.max(np.abs(audio)) <= 1e-5 or np.ptp(audio) == 0:
        raise CaptureError("La entrada está en silencio. Revisa el micrófono de Windows.")
    return audio, rate


def _clip(audio, rate, start, end, cancel):
    """Conserva todas las pausas internas y devuelve solo el intervalo solicitado."""
    if cancel.is_set():
        raise CaptureCancelled
    try:
        clip = _resample(audio[_edge(start, rate):_edge(end, rate)], rate)
        if rate == MODEL_RATE:
            clip = clip.copy()  # Evita retener el resto de la toma al devolver una vista.
    except Exception:
        raise CaptureError("No se pudo convertir el audio a 16 kHz.") from None
    if cancel.is_set():
        raise CaptureCancelled
    return clip


def capture_auto(cancel: Event, progress: Callable[[float, str], None], *,
                 silence: float = SILENCE) -> Endpoint:
    """Mide el tiempo de audio hasta decidir, sin contar apertura, cierre ni dictado."""
    if silence not in (SILENCE, VALIDATION_SILENCE):
        raise ValueError("Margen de pausa en vivo desconocido.")
    detector = _Detector(cancel, progress, silence)
    audio, rate = _capture(cancel, None, detector.update)
    seconds = detector.frame / FPS
    gate = Gate(detector.floor, detector.threshold, detector.peak, detector.max_high * 1000 // FPS)
    if detector.start is None:
        return Endpoint(None, seconds, "sin actividad", gate=gate)
    clip = _clip(audio, rate, detector.start - PRE, min(detector.end + POST, detector.frame), cancel)
    return Endpoint(clip, seconds, "límite" if seconds >= MAX_SECONDS else "pausa", gate=gate)


def capture_margins(cancel: Event, progress: Callable[[float, str], None]) -> dict[int, Endpoint]:
    """Simula varios cierres tras grabar una sola toma de seis segundos en memoria."""
    def report(sec, _):
        progress(sec, "fondo" if sec < CALIBRATION else "espera")

    audio, rate = _capture(cancel, report)
    if len(audio) != MAX_SECONDS * rate:
        raise CaptureError("La toma está incompleta. Intenta grabar de nuevo.")
    detector = _Detector(cancel)
    margins = {round(ms * FPS / 1000): ms for ms in MARGINS}
    decisions = {}
    high, last_onset = 0, -1
    for _, level in detector.frames(audio, rate):
        if detector.end is None:
            continue
        # Se conserva el primer cierre posible para cada margen. El resto del
        # audio sirve para evaluar márgenes mayores y detectar actividad posterior.
        ms = margins.get(detector.frame - detector.end)
        if ms is not None and ms not in decisions:
            decisions[ms] = (detector.frame, detector.end)
        high = high + 1 if level >= detector.threshold else 0
        if high >= OPEN:
            last_onset = detector.frame - OPEN

    results, clips = {}, {}
    for ms in (*MARGINS, REFERENCE_MS):
        if cancel.is_set():
            raise CaptureCancelled
        if detector.start is None:
            results[ms] = Endpoint(None, MAX_SECONDS, "sin actividad")
            continue
        frame, end = decisions.get(ms, (detector.frame, detector.end))
        # Todos los márgenes abren en la misma trama. Compartir cada recorte
        # evita volver a remuestrear y transcribir fragmentos idénticos.
        stop = min(end + POST, frame)
        if stop not in clips:
            clips[stop] = _clip(audio, rate, detector.start - PRE, stop, cancel)
        reason = "límite" if frame == detector.frame else "pausa"
        results[ms] = Endpoint(clips[stop], frame / FPS, reason, last_onset >= frame)
    return results
