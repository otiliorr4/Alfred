"""Práctica 15. Una entrada de duración acotada y recortes de voz en memoria."""
from collections import deque
from dataclasses import dataclass
from queue import Empty, Full, Queue
from threading import Event
from time import monotonic

import numpy as np

from .capture import CaptureCancelled, CaptureError, FPS, OPEN, POST, PRE, SECONDS, _db
from .final_frase import DICTATION_SILENCE

DURATION = 60
QUIET = round(DICTATION_SILENCE * FPS)
FRAMES = DURATION * FPS


class CloseError(CaptureError):
    """La entrada no confirmó el cierre. No se debe reabrir en esta sesión."""


def check(cancel):
    if cancel.is_set():
        raise CaptureCancelled


def listen(cancel, consume):
    """Bucle propietario del micrófono. El callback nunca espera a Whisper."""
    check(cancel)
    import sounddevice as sd

    rate = round(sd.query_devices(kind="input")["default_samplerate"])
    if not 8000 <= rate <= 192000 or rate % FPS:
        raise CaptureError("Prueba una frecuencia de entrada de 44.1 o 48 kHz.")
    size = rate // FPS
    incoming = Queue(maxsize=FPS)  # Un segundo como máximo.
    failed = Event()
    received = 0

    def receive(data, frames, timing, status):
        nonlocal received
        now = monotonic()
        if cancel.is_set() or now >= deadline or received >= FRAMES:
            raise sd.CallbackAbort
        if status or frames != size:
            failed.set()
            raise sd.CallbackAbort
        try:
            incoming.put_nowait((data[:, 0].copy(), now))
        except Full:
            failed.set()
            raise sd.CallbackAbort from None
        received += 1
        if received >= FRAMES:
            raise sd.CallbackStop

    check(cancel)
    stream = sd.InputStream(samplerate=rate, channels=1, dtype="float32",
                            blocksize=size, callback=receive)
    try:
        check(cancel)
        started = monotonic()
        deadline = started + DURATION
        stream.start()
        last = monotonic()
        count = 0
        while count < FRAMES:
            check(cancel)
            if failed.is_set():
                raise CaptureError("Se perdieron muestras. Cierra otras aplicaciones de audio y repite.")
            now = monotonic()
            if now >= deadline:
                break
            if not count and now - started > 1:
                raise CaptureError("El micrófono tardó más de un segundo en arrancar. Vuelve a intentarlo.")
            if now - last > 2:
                raise CaptureError("El micrófono dejó de responder.")
            try:
                block, last = incoming.get(timeout=min(.02, deadline - now))
            except Empty:
                continue
            check(cancel)
            consume(block, last, rate)
            count += 1
    finally:
        try:
            stream.close(ignore_errors=False)
        except Exception:
            raise CloseError("No se pudo confirmar el cierre del micrófono.") from None
    check(cancel)
    if failed.is_set() or count < FRAMES - FPS:
        raise CaptureError("La captura quedó incompleta. Revisa la entrada de audio.")
    return count / FPS


@dataclass(frozen=True)
class Segment:
    start: float       # Posición en la guía, en segundos de audio.
    onset: float       # Reloj monotónico del primer bloque activo recibido.
    last_active: float
    audio: np.ndarray


class Segmenter:
    """Fondo inicial de 1 s. Un tramo demasiado largo se ignora hasta la pausa."""
    def __init__(self):
        self.frames = 0
        self.peak = -120.
        self.calibration = []
        self.long_count = self.long_frames = 0
        self.recent = deque(maxlen=PRE + OPEN)
        self.background = self.threshold = None
        self.high = self.quiet = 0
        self.active = False
        self.parts = []

    def feed(self, block, received):
        if not np.isfinite(block).all():
            raise CaptureError("El micrófono entregó una señal no válida.")
        self.frames += 1
        db = _db(block)
        self.peak = max(self.peak, db)
        if self.threshold is None:
            self.calibration.append(db)
            if len(self.calibration) == FPS:
                self.background = float(np.median(self.calibration))
                self.threshold = max(-65., self.background + 10)
            return

        self.recent.append((block, received))
        if not self.active:
            self.high = self.high + 1 if db >= self.threshold else 0
            if self.high == OPEN:
                self.active = True
                self.start_frame = self.frames - OPEN
                self.onset = self.recent[-OPEN][1]
                self.last_active = received
                self.parts = [b for b, _ in self.recent]
                self.high = self.quiet = 0
            return

        if self.parts:
            self.parts.append(block)
            if len(self.parts) > SECONDS * FPS:
                self.parts.clear()
                # Todo el tramo se perdió, incluso si ya no llega otra pausa.
                self.long_count += 1
                self.long_frames += self.frames - self.start_frame
        else:
            self.long_frames += 1
        if db >= self.threshold - 4:
            self.last_active = received
            self.quiet = 0
        else:
            self.quiet += 1
        if self.quiet < QUIET:
            return
        self.active = False
        if not self.parts:
            return
        audio = np.concatenate(self.parts[:len(self.parts) - QUIET + POST])
        self.parts.clear()
        return Segment(self.start_frame / FPS, self.onset, self.last_active, audio)
