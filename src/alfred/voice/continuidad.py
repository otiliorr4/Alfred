"""Práctica 12. Dos formas de leer el mismo guion, sin entrada ni despacho."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from statistics import median
from time import perf_counter

import numpy as np

from .serena import motor, nivel, reproducir

FIRST = "El sensor ya está en su sitio."
SECOND = "Ahora podemos revisar la gráfica y comparar las dos mediciones."
SCRIPT = FIRST + " " + SECOND
RATINGS = ("Natural", "Pausa rara", "Corte")


@dataclass(frozen=True)
class Trial:
    split: bool
    start: float
    gap: float | None
    total: float


def _render(model, text, seed, cancel):
    if cancel.is_set():
        raise InterruptedError
    audio = model.render(text, np.random.default_rng(seed), cancel=cancel)
    if cancel.is_set():
        raise InterruptedError
    return nivel(audio)


def prepare(cancel):
    model = motor()
    # Primera inferencia en silencio para que el orden no penalice a la primera lectura.
    _render(model, "Prueba de sonido.", 1071, cancel)
    return model


def measure(model, split, cancel, *, play=reproducir, clock=perf_counter):
    """Solo el trabajador principal reproduce. El segundo hilo solo sintetiza."""
    start = clock()
    first = _render(model, FIRST if split else SCRIPT, 1071, cancel)
    starts = []

    def output(samples, on_start=None):
        def ready():
            starts.append(clock())
            if on_start and not cancel.is_set():
                on_start()

        if cancel.is_set():
            raise InterruptedError
        count = len(starts)
        play(samples, model.hz, cancel, ready)
        if cancel.is_set():
            raise InterruptedError
        if len(starts) != count + 1:
            raise RuntimeError("No se confirmó el inicio de la salida.")

    gap = None
    if split:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = None

            def begin_next():
                nonlocal pending
                pending = pool.submit(_render, model, SECOND, 1072, cancel)

            output(first, begin_next)
            # Si se canceló durante la síntesis, output vuelve a comprobarlo.
            output(pending.result())
            gap = max(0.0, starts[1] - starts[0] - len(first) / model.hz)
    else:
        output(first)
    return Trial(split, starts[0] - start, gap, clock() - start)


def summary(history):
    lines = ["Alfred · Práctica 12 · Serena local · segundos"]
    for split, name in ((False, "Completa"), (True, "Por oraciones")):
        times = [r.start for r, _ in history if r.split == split]
        if times:
            lines.append(f"{name} · mediana hasta iniciar salida {median(times):.2f} s")
    for i, (r, rating) in enumerate(history, 1):
        mode = "por oraciones" if r.split else "completa"
        gap = "" if r.gap is None else f" · hueco estimado {r.gap:.2f}"
        lines.append(f"{i} · {mode} · inicio {r.start:.2f}{gap} · total {r.total:.2f} · {RATINGS[rating]}")
    return "\n".join(lines)
