"""Práctica 13B. Compara nivel y nivel más Silero sin detener la lectura."""
from dataclasses import dataclass
from functools import partial

import numpy as np

from . import interrupcion as live
from .capture import FPS, MODEL_RATE, _resample

WINDOW = 512  # 32 ms a 16 kHz.
MIN_SCORE = .5


@dataclass(frozen=True)
class Comparison:
    level: live.Trial
    filtered: float | None
    speech_fraction: float

    @property
    def sustained(self):
        return self.level.sustained


def prepare(cancel):
    clip = live.prepare(cancel)
    if cancel.is_set():
        raise InterruptedError
    try:
        from faster_whisper.vad import get_vad_model
        return clip, get_vad_model()
    except Exception:
        raise live.TrialError("No se pudo cargar el detector local de voz de faster-whisper.") from None


def first(hits, speech):
    """Primera trama de nivel cuyas dos últimas ventanas de Silero ya completas tienen voz."""
    for frame in np.flatnonzero(hits) + 1:
        # Tramas de nivel de 20 ms y ventanas de Silero de 32 ms.
        n = frame * MODEL_RATE // (FPS * WINDOW)
        if 2 <= n <= len(speech) and speech[n - 2] and speech[n - 1]:
            return int(frame)
    return None


def compare(level, audio, rate, hits, cancel, *, vad):
    """La decisión solo consulta ventanas ya terminadas en el instante del corte."""
    if cancel.is_set():
        raise InterruptedError
    samples = _resample(audio, rate)
    count = len(samples) // WINDOW
    if count < 2:
        raise live.TrialError("Toma demasiado breve para comparar.")
    # Una ventana extra evita que el ajuste de contexto del adaptador modifique
    # las últimas muestras útiles. Se excluye del análisis.
    padded = np.zeros((count + 1) * WINDOW, dtype=np.float32)
    padded[:count * WINDOW] = samples[:count * WINDOW]
    try:
        scores = np.asarray(vad(padded)).reshape(-1)[:count].copy()
    finally:
        padded.fill(0)
    if cancel.is_set():
        raise InterruptedError
    if len(scores) != count or not np.isfinite(scores).all() or np.any((scores < 0) | (scores > 1)):
        raise live.TrialError("Silero devolvió niveles de voz inválidos.")
    speech = scores >= MIN_SCORE
    frame = first(hits, speech)
    return Comparison(level, None if frame is None else frame / FPS, float(speech.mean()))


def measure(engine, reference, cancel, notify):
    clip, vad = engine
    return live.measure(clip, reference, cancel, notify, compare=partial(compare, vad=vad))


def summary(history):
    lines = ["Alfred · Práctica 13B · Cortes simulados · señal a 1.50 s"]
    for i, r in enumerate(history):
        def stamp(value):
            if value is None:
                return "sin corte"
            early = " previo" if i >= 2 and value < live.CUE / FPS else ""
            return f"{value:.2f} s{early}"

        row = f"{i+1} · {live.STEPS[i]} · VAD {r.speech_fraction:.0%}"
        if i == 0:
            row += f" · referencia {r.sustained:.1f} dBFS"
        else:
            row += (f" · 6/8 {stamp(r.level.stopped_at)} · 6/8 + VAD {stamp(r.filtered)}"
                    f" · 8/8 {stamp(r.level.consecutive_at)}")
        lines.append(row)
    return "\n".join(lines)
