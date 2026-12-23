"""Práctica 13. Interrupción por nivel sostenido, sin transcripción ni despacho."""
from collections import deque
from dataclasses import dataclass
from threading import Event
from time import monotonic

import numpy as np

from .capture import FPS, _db
from .serena import convertir, motor, nivel

SCRIPT = "En esta prueba voy a seguir hablando mientras observas la señal en la pantalla."
STEPS = ("Calibración", "Silencio", "Voz", "Teclado", "Voz")
BACKGROUND = 40  # 800 ms antes de iniciar la salida.
UNCLOSED = "El equipo no confirmó el cierre del micrófono. La toma no cuenta."
CUE = 75  # 1.5 s después del inicio de la salida, sin contar el fondo.


class TrialError(Exception):
    """Mensaje local sin nombres de dispositivos ni datos del controlador."""


@dataclass(frozen=True)
class Trial:
    background: float
    sustained: float
    threshold: float
    stopped_at: float | None
    consecutive_at: float | None = None


def prepare(cancel):
    model = motor()
    if cancel.is_set():
        raise InterruptedError
    samples = model.render(SCRIPT, np.random.default_rng(1071), cancel=cancel)
    if not 4 * model.hz <= len(samples) <= 10 * model.hz:
        raise ValueError("Duración del guion fuera de rango.")
    return nivel(samples), model.hz


class Detector:
    """La referencia es la mayor actividad sostenida con Serena sola."""
    def __init__(self, reference):
        self.reference = reference
        self.noise = []
        self.window = deque(maxlen=8)
        self.background = self.peak = self.maximum = -120.0
        self.frames = 0
        self.stop = self.consecutive = None

    @property
    def threshold(self):
        echo = self.maximum if self.reference is None else self.reference
        return max(-65., self.background + 10, echo + 3)

    @property
    def phase(self):
        """Lo que se anuncia a la pantalla. No interviene en la decisión."""
        return "cue" if self.frames >= CUE else "playing" if self.frames else "background"

    def frame(self, db):
        if not np.isfinite(db):
            raise ValueError("Nivel inválido.")
        if len(self.noise) < BACKGROUND:
            self.noise.append(db)
            if len(self.noise) == BACKGROUND:
                self.background = sorted(self.noise)[BACKGROUND // 2]
            return
        self.frames += 1
        self.peak = max(self.peak, db)
        self.window.append(db)
        if len(self.window) == self.window.maxlen:
            # El tercer menor supera el umbral si al menos seis de ocho lo superan.
            level = sorted(self.window)[2]
            self.maximum = max(self.maximum, level)
            if self.reference is not None and level >= self.threshold:
                if self.stop is None:
                    self.stop = self.frames / FPS
                if self.consecutive is None and min(self.window) >= self.threshold:
                    self.consecutive = self.frames / FPS
                return True
        return False

    def result(self):
        if self.peak <= -100 or self.frames < self.window.maxlen:
            raise TrialError("Sin señal de entrada. Revisa el micrófono y repite.")
        return Trial(self.background, self.maximum, self.threshold, self.stop, self.consecutive)


def _settings(sd):
    source, dest = sd.query_devices(kind="input"), sd.query_devices(kind="output")
    channels = min(2, dest["max_output_channels"])
    if channels < 1 or source["hostapi"] != dest["hostapi"]:
        raise TrialError("Usa el micrófono y las bocinas de la laptop y vuelve a abrir la práctica.")
    return _rate(sd, source, dest, channels), channels


def _rate(sd, source, dest, channels, device=None):
    """Frecuencia común. device es (entrada, salida). Sin él se usan los predeterminados."""
    into, out = ({}, {}) if device is None else ({"device": device[0]}, {"device": device[1]})
    rates = (round(source["default_samplerate"]), round(dest["default_samplerate"]), 48000, 44100)
    for rate in dict.fromkeys(rates):
        if not 8000 <= rate <= 192000 or rate % FPS:
            continue
        try:
            sd.check_input_settings(channels=1, samplerate=rate, dtype="float32", **into)
            sd.check_output_settings(channels=channels, samplerate=rate, dtype="float32", **out)
        except sd.PortAudioError:
            continue
        return rate
    raise TrialError("La entrada y la salida necesitan una frecuencia de audio común.")


def measure(clip, reference, cancel, notify, *, compare=None):
    """La 13 corta en vivo. La 13B compara en RAM tras cerrar la misma toma."""
    if cancel.is_set():
        raise InterruptedError
    import sounddevice as sd

    rate, channels = _settings(sd)
    samples = convertir(*clip, rate)
    size = rate // FPS
    gate = Detector(reference)
    if compare is None:
        return _stream(sd, samples, rate, channels, gate, cancel, notify)
    blocks = (len(samples) + size - 1) // size
    mic = np.empty((blocks, size), dtype=np.float32)
    hits = np.zeros(blocks, dtype=bool)
    try:
        result = _stream(sd, samples, rate, channels, gate, cancel, notify, mic, hits)
        notify("analysis")
        comparison = compare(result, mic.ravel(), rate, hits, cancel)
        if cancel.is_set():
            raise InterruptedError
        return comparison
    finally:
        mic.fill(0)


def closed(stream, notify):
    """Cierra y dice si el sistema lo confirmó. Si no, avisa con «unclosed». Por defecto, sounddevice calla ese fallo."""
    try:
        stream.close(ignore_errors=False)
        return True
    except Exception:
        notify("unclosed")
        return False


def _stream(sd, samples, rate, channels, gate, cancel, notify, mic=None, hits=None, *,
            complete=False, device=None, confirm=False):
    """Con complete, la salida llega al final aunque el detector decida cortar. Con confirm, exige confirmar el cierre."""
    size = rate // FPS
    cuts = mic is None and not complete
    done = Event()
    failed = False
    pos = 0

    def audio(data, out, frames, timing, status):
        nonlocal failed, pos
        out.fill(0)
        if cancel.is_set() or failed:
            raise sd.CallbackAbort
        if status or frames != size:
            failed = True
            raise sd.CallbackAbort
        calibrating = len(gate.noise) < BACKGROUND
        try:
            block = data[:, 0]
            if not np.isfinite(block).all():
                raise ValueError
            hit = gate.frame(_db(block))
            if mic is not None and not calibrating:
                mic[gate.frames - 1] = block
                hits[gate.frames - 1] = hit
        except Exception:
            failed = True
            raise sd.CallbackAbort from None
        if calibrating:
            return
        if (cuts and gate.stop is not None) or cancel.is_set():
            raise sd.CallbackAbort
        count = min(frames, len(samples) - pos)
        out[:count] = samples[pos:pos+count, None]
        pos += count
        if pos == len(samples):
            raise sd.CallbackStop

    if cancel.is_set():
        raise InterruptedError
    stream = sd.Stream(samplerate=rate, blocksize=size, channels=(1, channels), dtype="float32",
                       callback=audio, finished_callback=done.set, latency="low",
                       **({} if device is None else {"device": device}))
    try:
        if cancel.is_set():
            raise InterruptedError
        stream.start()
        deadline = monotonic() + len(samples) / rate + 4
        last = None
        while not done.wait(.02):
            if cancel.is_set():
                raise InterruptedError
            if monotonic() >= deadline:
                raise TimeoutError
            phase = gate.phase
            if phase != last:
                notify(phase)
                last = phase
    finally:
        if confirm:
            confirmed = closed(stream, notify)
            failed = failed or not confirmed  # Si el flujo siguiera vivo, no volvería a guardar audio.
        else:
            stream.close()
    if cancel.is_set():
        raise InterruptedError
    if confirm and not confirmed:
        raise TrialError(UNCLOSED)
    if failed or (pos != len(samples) and (not cuts or gate.stop is None)):
        raise TrialError("Se perdió audio. Cierra otras aplicaciones de audio y repite.")
    return gate.result()


def summary(history):
    lines = ["Alfred · Práctica 13 · Serena · dBFS · señal a 1.50 s"]
    for i, r in enumerate(history):
        status = "completa"
        if r.stopped_at is not None:
            status = f"corte a {r.stopped_at:.2f} s"
            if i >= 2 and r.stopped_at < CUE / FPS:
                status += " antes de la señal"
        lines.append(f"{i+1} · {STEPS[i]} · fondo {r.background:.1f} · sostenido {r.sustained:.1f} · "
                     f"umbral {r.threshold:.1f} · {status}")
    return "\n".join(lines)
