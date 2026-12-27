"""Entrada de duración acotada para las prácticas 15, 16A y 16B."""
from collections import deque
from dataclasses import dataclass
from functools import lru_cache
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
EARLY_PERCENTILE = 35  # Una voz adelantada ocupa las tramas altas, no las bajas.
MUTE_START = FPS // 2  # Algunas entradas entregan ceros al arrancar.
VOICE_BAND = (200, 4000)  # Hz. El retumbo de los ventiladores queda casi todo por debajo.
VOICED_PRE = 20  # 400 ms. Silero confirma la voz algo después de que empiece.
OPEN_SPAN = 20  # 400 ms. Con Silero, la voz puede bajar entre sílabas sin perder la cuenta.
DROP = 20  # Sin Silero, dB por debajo de la voz que ya cuentan como pausa si el ruido sube.


class CloseError(CaptureError):
    """La entrada no confirmó el cierre. No se debe reabrir en esta sesión."""


def check(cancel):
    if cancel.is_set():
        raise CaptureCancelled


@lru_cache(maxsize=4)
def _band(size):
    window = np.hanning(size)
    hz = np.arange(size // 2 + 1) * FPS
    return window, (hz >= VOICE_BAND[0]) & (hz <= VOICE_BAND[1]), 2 / (size * np.sum(window**2))


def band_db(block):
    """Nivel RMS de una trama de 20 ms dentro de la banda de voz. No modifica el audio."""
    window, inside, scale = _band(len(block))
    spectrum = np.fft.rfft((block - np.mean(block, dtype=np.float64)) * window)[inside]
    return float(10 * np.log10(max(1e-12, scale * np.sum(np.abs(spectrum)**2))))


def input_name():
    """Nombre de la entrada que abriría listen. Consultarlo no activa el micrófono."""
    try:
        import sounddevice as sd
        name = " ".join(str(sd.query_devices(kind="input")["name"]).split())
    except Exception:
        return ""
    return name[:60] if name.isprintable() else ""


def listen(cancel, consume, *, single=False, seconds=None, device=None):
    """En modo breve, consume puede señalar que ya terminó la primera frase. Nunca pasa de un minuto.

    device es el número actual del micrófono elegido. Sin él, el predeterminado de Windows.
    """
    check(cancel)
    import sounddevice as sd

    seconds = min(seconds or (SINGLE_SECONDS if single else DURATION), DURATION)
    limit = seconds * FPS
    info = sd.query_devices(kind="input") if device is None else sd.query_devices(device)
    rate = round(info["default_samplerate"])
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
                            blocksize=size, callback=receive,
                            **({} if device is None else {"device": device}))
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
    """Fondo inicial de 1 s. Un tramo demasiado largo se ignora hasta la pausa.

    Con early (16A) también se analiza lo que suena al medir el fondo, los niveles
    se miden en la banda de voz y la pausa se juzga además respecto a la propia voz.
    Con speech (16A) una trama sin voz cuenta como silencio, por fuerte que suene. Para
    abrir se suman las tramas fuertes de una misma voz, aunque baje entre sílabas. Una
    voz más débil no es una pausa y el recorte incluye toda la espera de cierre, para que
    Small pueda oír una continuación que el detector no reconoció.
    """
    def __init__(self, *, threshold=None, soft=False, early=False, speech=None, phrase=SECONDS):
        self.early = early
        self.phrase = phrase  # Segundos que puede durar un tramo, con sus márgenes.
        self.speech = speech
        self.pre, self.post = (VOICED_PRE, QUIET) if speech else (PRE, POST)
        self.noise_frames = 0  # Superaron el umbral sin ser voz.
        self.level = self.top = -120.
        self.last = deque(maxlen=3)
        self.pending = []
        self.frames = 0
        self.peak = -120.
        self.calibration = []
        self.long_count = self.long_frames = 0
        self.soft = soft
        span = OPEN_SPAN if speech else SOFT_OPEN
        self.recent = deque(maxlen=self.pre + span)
        self.loud, self.softer = deque(maxlen=span), deque(maxlen=span)
        self.max_soft = self.max_high = 0
        self.signal_peak = -120.
        self.used_soft = False
        self.threshold = threshold
        self.background = None
        self.quiet = 0
        self.active = False
        self.parts = []

    def feed(self, block, received):
        if not np.isfinite(block).all():
            raise CaptureError("El micrófono entregó una señal no válida.")
        self.frames += 1
        db = self.level = (band_db if self.early else _db)(block)
        self.peak = max(self.peak, db)
        voiced = self.speech is None or self.speech(block)
        if self.threshold is None:
            if self.early:
                if db < -100 and not self.calibration and self.frames <= MUTE_START:
                    return
                self.pending.append((block, received, db, voiced))
            self.calibration.append(db)
            if len(self.calibration) == FPS:
                self.background = float(np.percentile(self.calibration, EARLY_PERCENTILE)
                                        if self.early else np.median(self.calibration))
                self.threshold = max(-65., self.background + 10)
                # Cerrar un tramo exige 1 s de pausa, así que ninguno termina en este repaso.
                self.frames -= len(self.pending)
                for item in self.pending:
                    self.frames += 1
                    self._detect(*item)
                self.pending.clear()
            return
        return self._detect(block, received, db, voiced)

    def _count(self, marks, loud, voiced):
        """Tramas fuertes. Sin Silero deben ser seguidas. Con él basta con que siga la voz."""
        if loud or (self.speech is not None and voiced):
            marks.append(loud)
        else:
            marks.clear()
        return sum(marks)

    def _detect(self, block, received, db, voiced):
        self.signal_peak = max(self.signal_peak, db)
        if not voiced:
            self.noise_frames += db >= self.threshold
            db = -120.
        self.recent.append((block, received))
        if not self.active:
            high = self._count(self.loud, db >= self.threshold, voiced)
            self.max_high = max(self.max_high, high)
            soft = 0
            if self.soft:
                soft = self._count(self.softer, db >= max(-65., self.threshold - 3), voiced)
                self.max_soft = max(self.max_soft, soft)
            if high == OPEN or soft == SOFT_OPEN:
                # Si coinciden ambas, conservar el mismo recorte que en el modo normal.
                self.used_soft = high < OPEN
                marks = self.softer if self.used_soft else self.loud
                count = len(marks) - marks.index(True)  # Desde la primera trama fuerte.
                self.active = True
                self.start_frame = self.frames - count
                self.onset = self.recent[-count][1]
                self.last_active = received
                self.parts = [b for b, _ in self.recent][-(self.pre + count):]
                self.loud.clear()
                self.softer.clear()
                self.quiet = 0
                self.top = -120.
                self.last.clear()
            return

        if self.parts:
            self.parts.append(block)
            if len(self.parts) > self.phrase * FPS:
                self.parts.clear()
                # Todo el tramo se perdió, incluso si ya no llega otra pausa.
                self.long_count += 1
                self.long_frames += self.frames - self.start_frame
        else:
            self.long_frames += 1
        floor = self.threshold - 4
        if self.early and self.speech is None:
            self.last.append(db)
            if len(self.last) == 3:  # Un clic aislado no fija el nivel de la voz.
                self.top = max(self.top, min(self.last))
            floor = max(floor, self.top - DROP)
        if db >= floor:
            self.last_active = received
            self.quiet = 0
        else:
            self.quiet += 1
        if self.quiet < QUIET:
            return
        self.active = False
        if not self.parts:
            return
        audio = np.concatenate(self.parts[:len(self.parts) - QUIET + self.post])
        self.parts.clear()
        # Contar tramas evita incluir márgenes o retardos del controlador.
        duration = (self.frames - QUIET - self.start_frame) / FPS
        return Segment(self.start_frame / FPS, self.onset, self.last_active, audio, duration)
