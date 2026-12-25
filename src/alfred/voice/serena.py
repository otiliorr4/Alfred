"""Síntesis local con Supertonic 3 M5. La reproducción es cancelable y no crea WAV."""
from threading import Event
from time import monotonic

import numpy as np


def motor():
    from .supertonic import Spanish
    return Spanish()


def nivel(samples):
    peak = np.max(np.abs(samples))
    rms = np.sqrt(np.mean(samples ** 2))
    if not np.isfinite(peak) or not np.isfinite(rms) or rms < .001:
        raise ValueError("Audio no válido.")
    return np.ascontiguousarray(samples * min(.90 / peak, .090 / rms), dtype=np.float32)


def recortar(samples, hz, antes, despues=None):
    """Reduce el silencio exterior sin tocar la voz. Devuelve el audio y en qué segundos suena.

    Solo quita tramas de 10 ms por debajo de -60 dBFS, unos 40 dB menos que la voz. Una
    consonante suave o una respiración quedan por encima. Con despues=None conserva el final.
    """
    size = max(1, hz // 100)
    frames = samples[:len(samples) // size * size].reshape(-1, size)
    loud = np.flatnonzero(np.mean(frames ** 2, axis=1) > 1e-6)
    if not len(loud):
        return samples, 0., len(samples) / hz
    first, last = int(loud[0]) * size, min(len(samples), int(loud[-1] + 1) * size)
    if last >= len(frames) * size:
        last = len(samples)  # El resto sin analizar también es voz.
    begin = max(0, first - round(antes * hz))
    end = len(samples) if despues is None else min(len(samples), last + round(despues * hz))
    if begin or end < len(samples):
        samples = samples[begin:end]
    return samples, (first - begin) / hz, (last - begin) / hz


def convertir(samples, original, destino):
    if original == destino:
        return samples
    import av
    frame = av.AudioFrame.from_ndarray(samples[None, :], format="flt", layout="mono")
    frame.sample_rate = original
    resampler = av.AudioResampler(format="flt", layout="mono", rate=destino)
    frames = resampler.resample(frame) + resampler.resample(None)
    return np.clip(np.concatenate([f.to_ndarray()[0] for f in frames]), -.95, .95)


def reproducir(samples, rate, cancel, listo, device=None):
    """device es el número actual de la salida elegida. Sin él, la predeterminada de Windows."""
    if cancel.is_set():
        return
    import sounddevice as sd

    info = sd.query_devices(kind="output") if device is None else sd.query_devices(device)
    hz = round(info["default_samplerate"])
    channels = min(2, info["max_output_channels"])
    if channels < 1 or not 8000 <= hz <= 192000:
        raise ValueError("Salida incompatible.")
    samples = convertir(samples, rate, hz)
    pos = 0
    finished = Event()

    def escribir(out, frames, timing, status):
        nonlocal pos
        out.fill(0)
        if cancel.is_set():
            raise sd.CallbackAbort
        count = min(frames, len(samples) - pos)
        out[:count] = samples[pos:pos+count, None]
        pos += count
        if pos == len(samples):
            raise sd.CallbackStop

    if cancel.is_set():
        return
    stream = sd.OutputStream(samplerate=hz, channels=channels, dtype="float32",
                             callback=escribir, finished_callback=finished.set, latency="low",
                             **({} if device is None else {"device": device}))
    try:
        if cancel.is_set():
            return
        end = monotonic() + len(samples) / hz + 3
        stream.start()
        listo()
        while not finished.wait(.02):
            if cancel.is_set():
                stream.abort()
                return
            if monotonic() > end:
                stream.abort()
                raise TimeoutError
        if not cancel.is_set() and pos < len(samples):
            raise RuntimeError("Reproducción incompleta.")
    finally:
        stream.close()


class Serena:
    def __init__(self, cargar=motor, salida=reproducir):
        self.cargar = cargar
        self.salida = salida
        self.modelo = None

    def hablar(self, partes, cancel, emit):
        if not 1 <= len(partes) <= 3 or any(not 0 < len(p) <= 145 for p in partes):
            raise ValueError("La lectura excede el límite.")
        if cancel.is_set():
            return
        if self.modelo is None:
            self.modelo = self.cargar()
        for i, texto in enumerate(partes):
            if cancel.is_set():
                return
            emit("voz", "Preparando la voz de Serena…")
            try:
                y = self.modelo.render(texto, np.random.default_rng(1071 + i), cancel=cancel)
            except InterruptedError:
                if cancel.is_set():
                    return
                raise
            if cancel.is_set():
                return
            self.salida(nivel(y), self.modelo.hz, cancel,
                        lambda: emit("voz", "Hablando   ·   Esc para detener"))
