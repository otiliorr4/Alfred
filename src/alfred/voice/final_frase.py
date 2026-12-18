"""Práctica 10. Fin de frase por energía sobre tramas de 20 ms en tiempo real."""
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
MAX_SECONDS = SECONDS
_BACKGROUND = round(CALIBRATION * FPS)
_QUIET = round(SILENCE * FPS)


@dataclass(frozen=True)
class Endpoint:
    audio: np.ndarray | None
    seconds: float
    reason: str


def _edge(frame: int, rate: int) -> int:
    return (frame * rate + FPS // 2) // FPS


class _Detector:
    """Recibe prefijos crecientes y procesa cada trama completa una sola vez."""

    def __init__(self, cancel: Event, progress: Callable[[float, str], None]):
        self.cancel = cancel
        self.progress = progress
        self.background = []
        self.frame = self.high = 0
        self.start = self.end = None
        self.threshold = 0.0

    def update(self, audio: np.ndarray, rate: int) -> bool:
        while _edge(self.frame + 1, rate) <= len(audio):
            if self.cancel.is_set():
                raise CaptureCancelled
            chunk = audio[_edge(self.frame, rate):_edge(self.frame + 1, rate)]
            if not np.isfinite(chunk).all():
                raise CaptureError("La entrada de audio no es válida. Revisa el micrófono.")
            level = _db(chunk)
            self.frame += 1
            if self.frame <= _BACKGROUND:
                self.background.append(level)
                phase = "fondo"
                if self.frame == _BACKGROUND:
                    self.threshold = max(-65.0, float(np.median(self.background)) + 10)
                    phase = "espera"
            elif self.start is None:
                self.high = self.high + 1 if level >= self.threshold else 0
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
            self.progress(self.frame / FPS, phase)
            if self.end is not None and self.frame - self.end >= _QUIET:
                return True
        return False


def capture_auto(cancel: Event, progress: Callable[[float, str], None]) -> Endpoint:
    """Mide el tiempo de audio hasta decidir, sin contar apertura, cierre ni dictado."""
    if cancel.is_set():
        raise CaptureCancelled
    detector = _Detector(cancel, progress)
    try:
        audio, rate = _record(cancel, None, stop_when=detector.update)
    except (CaptureCancelled, CaptureError):
        raise
    except Exception:
        raise CaptureError("No se pudo grabar. Revisa la entrada y el permiso de micrófono de Windows.") from None
    if cancel.is_set():
        raise CaptureCancelled

    seconds = detector.frame / FPS
    if detector.start is None:
        if np.max(np.abs(audio)) <= 1e-5 or np.ptp(audio) == 0:
            raise CaptureError("La entrada está en silencio. Revisa el micrófono de Windows.")
        return Endpoint(None, seconds, "sin actividad")

    # Conservar pausas internas y limitar la cola a los datos previos a la decisión.
    a = _edge(detector.start - PRE, rate)
    b = _edge(min(detector.end + POST, detector.frame), rate)
    try:
        clip = _resample(audio[a:b], rate)
        if rate == MODEL_RATE:
            clip = clip.copy()  # Evita retener el resto de la toma al devolver una vista.
    except Exception:
        raise CaptureError("No se pudo convertir el audio a 16 kHz.") from None
    if cancel.is_set():
        raise CaptureCancelled
    return Endpoint(clip, seconds, "límite" if seconds >= MAX_SECONDS else "pausa")
