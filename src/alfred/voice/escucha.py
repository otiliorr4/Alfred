"""Entrada de duración acotada para las prácticas 15 y 16A."""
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
SINGLE_SECONDS = 8
SOFT_OPEN = 6  # 120 ms a 50 tramas/s, solo en la prueba opcional de 16A.


class CloseError(CaptureError):
    """La entrada no confirmó el cierre. No se debe reabrir en esta sesión."""


def check(cancel):
    if cancel.is_set():
        raise CaptureCancelled


def listen(cancel, consume, *, single=False):
    """En modo breve, consume puede señalar que ya terminó la primera frase."""
    check(cancel)
    import sounddevice as sd

    seconds = SINGLE_SECONDS if single else DURATION
    limit = seconds * FPS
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
        if cancel.is_set() or now >= deadline or received >= limit:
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
        if received >= limit:
            raise sd.CallbackStop

    check(cancel)
    stream = sd.InputStream(samplerate=rate, channels=1, dtype="float32",
                            blocksize=size, callback=receive)
    try:
        check(cancel)
        started = monotonic()
        deadline = started + seconds
        stream.start()
        last = monotonic()
        count = 0
        complete = False
        while count < limit:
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
            done = consume(block, last, rate)
            count += 1
            if single and done is True:
                complete = True
                break
    finally:
        try:
            stream.close(ignore_errors=False)
        except Exception:
            raise CloseError("No se pudo confirmar el cierre del micrófono.") from None
    check(cancel)
    if failed.is_set() or (not complete and count < limit - FPS):
        raise CaptureError("La captura quedó incompleta. Revisa la entrada de audio.")
    return count / FPS


@dataclass(frozen=True)
class Segment:
    start: float       # Posición en la guía, en segundos de audio.
    onset: float       # Reloj monotónico del primer bloque activo recibido.
    last_active: float
    audio: np.ndarray
    duration: float  # Desde la primera hasta la última trama activa, ambas incluidas.


class Segmenter:
    """Fondo inicial de 1 s. Un tramo demasiado largo se ignora hasta la pausa."""
    def __init__(self, *, threshold=None, soft=False):
        self.frames = 0
        self.peak = -120.
        self.calibration = []
        self.long_count = self.long_frames = 0
        self.soft = soft
        self.recent = deque(maxlen=PRE + (SOFT_OPEN if soft else OPEN))
        self.soft_run = self.max_soft = self.max_high = 0
        self.signal_peak = -120.
        self.used_soft = False
        self.threshold = threshold
        self.background = None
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

        self.signal_peak = max(self.signal_peak, db)
        self.recent.append((block, received))
        if not self.active:
            self.high = self.high + 1 if db >= self.threshold else 0
            self.max_high = max(self.max_high, self.high)
            if self.soft:
                self.soft_run = self.soft_run + 1 if db >= max(-65., self.threshold - 3) else 0
                self.max_soft = max(self.max_soft, self.soft_run)
            if self.high == OPEN or self.soft_run == SOFT_OPEN:
                # Si coinciden ambas, conservar el mismo recorte que en el modo normal.
                self.used_soft = self.high < OPEN
                count = SOFT_OPEN if self.used_soft else OPEN
                self.active = True
                self.start_frame = self.frames - count
                self.onset = self.recent[-count][1]
                self.last_active = received
                self.parts = [b for b, _ in self.recent][-(PRE + count):]
                self.high = self.soft_run = self.quiet = 0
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
        # Contar tramas evita incluir márgenes o retardos del controlador.
        duration = (self.frames - QUIET - self.start_frame) / FPS
        return Segment(self.start_frame / FPS, self.onset, self.last_active, audio, duration)
