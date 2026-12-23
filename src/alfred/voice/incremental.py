"""Práctica 18A.4. El candidato de la 18A.3 recibiendo el audio por bloques de 20 ms.

El detector solo conoce lo captado y lo entregado a la salida hasta ese momento. No sabe si alguien va a hablar, no
abre equipos y no detiene a Serena. Las constantes y la regla de decisión son las de la 18A.3.
"""
from dataclasses import dataclass

import numpy as np

from . import eco, filtro_voz
from .capture import FPS, MODEL_RATE as RATE
from .eco import FINE, GUARD, LEAD, REACH, TAPS
from .intervencion import FROZEN, LOST, WINDOW, threshold

FRAME = RATE // FPS
CONTEXT = 64  # Muestras de la ventana anterior que Silero antepone a cada una.
HALF = 24  # Muestras a cada lado para leer una posición fraccionaria.
REAL = 1.5  # Segundos de alineación de la 18A.3.
QUIET = .1, eco.PRE - .05  # El silencio que mide el fondo.

STARTING, LISTENING, FINISHED = "sin escuchar todavía", "escuchando", "terminado"
UNALIGNED, BROKEN, UNHEARD = "sin alineación", "captura perdida", "Silero no respondió"
IRREGULAR, UNCOVERED = "bloque no válido", "tramo insuficiente"
FAILED = UNALIGNED, BROKEN, UNHEARD, IRREGULAR, UNCOVERED


@dataclass(frozen=True)
class Decision:
    """at es el final de la señal que decide, en segundos de la toma. block, la trama con la que pudo emitirse."""
    at: float
    block: int

    @property
    def ready(self):
        return (self.block + 1) / FPS


# Señal con memoria

class Tail:
    """Las últimas muestras de una señal, por su posición desde el inicio. Antes de empezar vale cero."""
    def __init__(self, size):
        self.data, self.count = np.zeros(size), 0

    def push(self, x):
        n = len(x)
        if n:
            self.data[:-n] = self.data[n:]
            self.data[-n:] = x
            self.count += n

    def get(self, start, stop):
        """Lo que aún no ha llegado también vale cero."""
        shift = len(self.data) - self.count
        if start + shift < 0 and start >= 0:
            raise IndexError("Muestras ya descartadas.")
        out = np.zeros(stop - start)
        a, b = max(start, -shift, 0), min(stop, self.count)
        if b > a:
            out[a - start:b - start] = self.data[a + shift:b + shift]
        return out


class Resampler:
    """A 16 kHz con el mismo conversor que las tomas completas. Retiene cerca de 1 ms."""
    def __init__(self, rate):
        self.rate = rate
        if rate != RATE:
            import av
            self.av, self.inner = av, av.AudioResampler(format="flt", layout="mono", rate=RATE)

    def feed(self, x):
        if self.rate == RATE:
            return x
        frame = self.av.AudioFrame.from_ndarray(np.ascontiguousarray(x, dtype=np.float32)[None], format="flt",
                                                layout="mono")
        frame.sample_rate = self.rate
        return np.concatenate([np.empty(0), *(f.to_ndarray()[0] for f in self.inner.resample(frame))])


class High:
    """El filtro de graves de la 18A.2. Necesita 20 ms posteriores a cada muestra y los espera."""
    def __init__(self):
        unit = np.zeros(1281)
        unit[640] = 1
        self.taps = eco._high(unit)[320:961]
        self.past = np.zeros(320)

    def feed(self, x):
        joined = np.concatenate([self.past, x])
        keep = min(len(joined), len(self.taps) - 1)
        self.past = joined[-keep:]
        return np.convolve(joined, self.taps, "valid") if len(joined) >= len(self.taps) else np.empty(0)


def _kernel():
    """Los mismos ocho puntos por muestra que usa eco._dense, sin transformar la señal completa."""
    away = np.arange(1 - HALF, HALF + 1) - np.arange(FINE + 1)[:, None] / FINE
    return np.sinc(away) * np.cos(np.pi * away / (2 * HALF + 2)) ** 2


class Loss:
    """La regla de la 18A.3 para la señal perdida, sin olvidar el tramo que cruza de un bloque a otro."""
    def __init__(self, rate, stop=np.inf):
        """stop es la muestra a 16 kHz donde termina lo que se evalúa. La cola posterior no cuenta."""
        self.rate, self.stop, self.seen, self.begin, self.last = rate, stop, 0, 0, None
        self.total = 0.

    def _used(self, first, last, voice):
        if last - first < FROZEN * self.rate:
            return 0.
        spans = (QUIET, (np.inf if voice is None else voice / RATE, self.stop / RATE))
        return sum(max(0., min(last, b * self.rate) - max(first, a * self.rate)) for a, b in spans)

    def feed(self, x, voice):
        """voice es la muestra a 16 kHz donde llega la voz de Serena, o None. Devuelve si ya no vale la captura."""
        before = x[:1] - 1 if self.last is None else [self.last]
        edges = np.concatenate([[self.begin], np.flatnonzero(np.diff(x, prepend=before)) + self.seen])
        for i in np.flatnonzero(np.diff(edges) >= FROZEN * self.rate):
            self.total += self._used(edges[i], edges[i + 1], voice)
        self.begin = int(edges[-1])
        self.seen, self.last = self.seen + len(x), x[-1]
        return self.total + self._used(self.begin, self.seen, voice) >= LOST * self.rate


class Silero:
    """El modelo de siempre, ventana a ventana y con la memoria que él mismo reinicia en cada llamada completa."""
    def __init__(self, model):
        self.session = model.session
        self.memory = [np.zeros((1, 1, 128), np.float32) for _ in range(2)]
        self.input = np.zeros((1, CONTEXT + filtro_voz.WINDOW), np.float32)

    def feed(self, window):
        """Una puntuación real de 0 a 1, o None si el modelo falla o devuelve otra cosa."""
        self.input[0, :CONTEXT] = self.input[0, -CONTEXT:]
        self.input[0, CONTEXT:] = window
        try:
            score, *memory = self.session.run(None, {"input": self.input, "h": self.memory[0], "c": self.memory[1]})
            score = np.asarray(score)
            if score.size != 1 or score.dtype.kind not in "fiu" or not 0 <= score.item() <= 1:  # NaN tampoco lo cumple.
                return None
            if len(memory) != 2 or not all(isinstance(x, np.ndarray) and x.shape == (1, 1, 128) and x.dtype == np.float32
                                           and np.isfinite(x).all() for x in memory):
                return None
        except Exception:
            return None
        self.memory = memory
        return float(score.item())

    def close(self):
        for x in (self.input, *self.memory):
            if x.flags.writeable:
                x.fill(0)


# Detector

class Detector:
    """Una toma. align son los segundos de voz de Serena para alinear y listen, cuándo empieza a decidir.

    listen cuenta desde que llega esa voz al micrófono. Sin él, empieza 50 ms después de alinear. stop es el segundo de
    la toma donde acaba la frase, que se conoce al empezar a reproducirla. Lo posterior solo sirve para completar el
    filtro. Sin stop no termina nunca.
    """
    def __init__(self, model, reference, rate, silero, *, align=REAL, listen=None, stop=None):
        if rate % FPS:
            raise ValueError("La frecuencia no permite bloques de 20 ms.")
        self.model, self.reference, self.silero = model, reference, silero
        self.prefix = round(align * RATE)
        self.wait = self.prefix + GUARD if listen is None else round(listen * RATE)
        if self.wait < self.prefix + GUARD:
            raise ValueError("No se puede escuchar antes de alinear.")
        self.status, self.blocks = STARTING, 0
        self.begin = self.shift = self.gain = self.limit = self.cursor = None
        self.level = self.combined = None  # Primer cruce de nivel y primera decisión.
        self.block = rate // FPS
        self.stop = np.inf if stop is None else round(stop * RATE)
        self.loss, self.clipped = Loss(rate, self.stop), 0
        self.inputs = Resampler(rate), High()
        self.outputs = Resampler(rate), High()
        self.mic = Tail(self.prefix + round(.7 * RATE))
        self.played = Tail(self.prefix + 2 * REACH + round((eco.LATENCY + .3) * RATE))
        self.kernel, self.checked = _kernel(), 0
        self.far = None
        self.levels = np.full(WINDOW, -np.inf)
        self.window, self.filled = np.zeros(filtro_voz.WINDOW + FRAME), 0
        self.speech = [False, False]
        self.frames = 0

    @property
    def failed(self):
        return self.status in FAILED

    @property
    def size(self):
        """Bytes de audio e historial que conserva. No crece con la duración."""
        arrays = (self.mic.data, self.played.data, self.kernel, self.levels, self.window, self.silero.input,
                  *self.silero.memory, self.inputs[1].past, self.outputs[1].past)
        return sum(x.nbytes for x in arrays) + (0 if self.far is None else self.far.nbytes)

    def feed(self, mic, out):
        """Un bloque de 20 ms captado y el que se entregó en la misma llamada. Devuelve la decisión si es la primera.

        Una decisión ya emitida no se borra, aunque la captura falle después. Un bloque de otro tamaño o con valores no
        válidos termina la toma sin avanzar el reloj. Rellenarlo desplazaría el eco respecto al micrófono.
        """
        if self.status is None:
            raise RuntimeError("Detector cerrado.")
        if self.failed or self.status == FINISHED:
            return None
        if not all(isinstance(x, np.ndarray) and x.shape == (self.block,) and x.dtype.kind == "f" and np.isfinite(x).all()
                   for x in (mic, out)):
            self.status = IRREGULAR
            return None
        block, self.blocks = self.blocks, self.blocks + 1
        self.clipped += np.count_nonzero(np.abs(mic) >= .99)
        if self.clipped >= 3 or self.loss.feed(mic, self.begin):
            self.status = BROKEN
            return None
        self.played.push(self.outputs[1].feed(self.outputs[0].feed(out)))
        self.mic.push(self.inputs[1].feed(self.inputs[0].feed(mic)))
        if self.begin is None:
            self._onset()
        if self.limit is None and self.mic.count >= QUIET[1] * RATE:
            self.limit = threshold(eco._background(self.mic.get(0, self.mic.count)), self.reference)
        if self.shift is None and self.begin is not None and self.mic.count >= self.begin + self.prefix:
            self._align()
        before = self.combined
        while self.status == LISTENING and self.cursor + FRAME <= min(self.mic.count, self.stop):
            x = self.mic.get(self.cursor, self.cursor + FRAME) - self._echo(self.cursor, FRAME)
            self.cursor += FRAME
            self._frame(x, block)
        if not self.failed and self.mic.count >= self.stop:  # Ya se evaluó todo lo que permite la frase.
            self.status = FINISHED if self.frames >= WINDOW else UNCOVERED
        return self.combined if before is None else None

    def _onset(self):
        """La primera trama con voz en la salida, como eco._spoken."""
        while self.begin is None and self.checked + FRAME <= self.played.count:
            if eco._level(self.played.get(self.checked, self.checked + FRAME)) > -50:
                self.begin = self.checked + self.model.delay + LEAD
            self.checked += FRAME

    def _read(self, where):
        """Lo entregado en posiciones fraccionarias, al ritmo del micrófono."""
        whole = np.floor(where).astype(np.int64)
        part = (where - whole) * FINE
        phase = part.astype(np.int64)
        part = (part - phase)[:, None]
        first = int(whole[0]) + 1 - HALF
        known = self.played.get(first, int(whole[-1]) + HALF + 1)
        pieces = np.lib.stride_tricks.sliding_window_view(known, 2 * HALF)[whole - whole[0]]
        return np.einsum("ij,ij->i", pieces, self.kernel[phase] * (1 - part) + self.kernel[phase + 1] * part)

    def _echo(self, start, count, shift=None):
        """El eco esperado con el modelo congelado. Entre tramas seguidas solo lee lo nuevo."""
        fixed = shift is None
        shift = self.shift if fixed else shift
        history = self.far if fixed else None
        first = start - (TAPS - 1 if history is None else 0)
        new = self._read((np.arange(first, start + count) - shift) * (1 - self.model.drift * 1e-6) - self.model.delay)
        far = new if history is None else np.concatenate([history, new])
        if fixed:
            self.far = far[-(TAPS - 1):]
        return np.convolve(far, self.model.taps, "valid")

    def _align(self):
        """Estima el desfase con el prefijo y lo congela. Lo que aún no salió por las bocinas no puede ser su eco."""
        begin, n = self.begin, self.prefix
        dense = eco._dense(self._echo(begin - REACH, n + 2 * REACH, 0.))
        found = eco._lag(self.mic.get(begin, begin + n), REACH, dense)
        if found is None or found[0] + self.model.delay < HALF:
            self.status = UNALIGNED
            return
        self.shift, self.gain = found
        self.cursor, self.status = begin + self.wait, LISTENING

    def _frame(self, x, block):
        """Una trama del residuo: nivel, ventanas de Silero completas y decisión."""
        self.frames += 1
        self.levels[:-1] = self.levels[1:]
        self.levels[-1] = eco._level(x)
        self.window[self.filled:self.filled + FRAME] = x
        self.filled += FRAME
        size = filtro_voz.WINDOW
        if self.filled >= size:
            score = self.silero.feed(self.window[:size])
            self.filled -= size
            self.window[:self.filled] = self.window[size:size + self.filled]
            if score is None:
                self.status = UNHEARD
                return
            self.speech = [self.speech[1], score >= filtro_voz.MIN_SCORE]
        if self.frames >= WINDOW and np.sort(self.levels)[2] >= self.limit:  # Con ocho tramas, como la 18A.3.
            now = Decision(self.cursor / RATE, block)
            self.level = self.level or now
            if self.combined is None and all(self.speech):
                self.combined = now

    def close(self):
        """Borra el audio. Quedan el estado y los tiempos."""
        for x in (self.mic.data, self.played.data, self.window, self.far, self.inputs[1].past, self.outputs[1].past):
            if x is not None:
                x.fill(0)
        self.silero.close()
        self.status = None
