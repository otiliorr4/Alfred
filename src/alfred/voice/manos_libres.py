"""Una sesión de escucha. El reconocedor nunca ve el guion de la prueba."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from statistics import median
from time import monotonic, process_time

import psutil

from .capture import CaptureError, FPS, _resample
from .escucha import DURATION, CloseError, Segmenter, check, listen
from .llamada import Decision, identify


@dataclass(frozen=True)
class Observation:
    start: float
    decision: Decision
    latency: float
    calculation: float
    overlap: bool


@dataclass(frozen=True)
class Report:
    seconds: float
    events: tuple[Observation, ...]
    long: int
    busy: int
    partial: bool
    cpu_seconds: float
    cpu_percent: float
    ram_mib: float
    background: float
    threshold: float
    long_seconds: float


def run(engine, cancel, emit, *, source=listen, decode=identify):
    """Un cálculo a la vez y espacio para una frase adicional mientras se escucha."""
    check(cancel)
    process = psutil.Process()
    peak = process.memory_info().rss
    segmenter = Segmenter()
    observations = []
    pending = deque()
    previous = []
    busy = 0
    started, cpu = monotonic(), process_time()

    def analyze(segment, rate):
        check(cancel)
        audio = _resample(segment.audio, rate)
        check(cancel)
        before = monotonic()
        decision = decode(engine, audio, cancel)
        check(cancel)
        return decision, before, monotonic()

    def collect():
        while pending and pending[0][0].done():
            check(cancel)
            future, start, onset, last = pending.popleft()
            decision, before, after = future.result()
            overlap = any(onset < b and last >= a for a, b in previous)
            previous.append((before, after))
            item = Observation(start, decision, after - last, after - before, overlap)
            observations.append(item)
            check(cancel)
            emit("result", item)

    def consume(block, received, rate):
        nonlocal peak, busy
        check(cancel)
        collect()
        segment = segmenter.feed(block, received)
        if segmenter.frames % FPS == 0:
            peak = max(peak, process.memory_info().rss)
        if segmenter.frames % 5 == 0:
            emit("progress", (segmenter.frames / FPS, bool(pending)))
        if segment is None:
            return
        if len(pending) >= 2:
            busy += 1
        else:
            check(cancel)
            future = worker.submit(analyze, segment, rate)
            pending.append((future, segment.start, segment.onset, segment.last_active))

    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="small-15") as worker:
        try:
            # La fuente libera la entrada antes de regresar o propagar un fallo.
            # Informa a Tk antes de que el ejecutor espere a la inferencia activa.
            status = "closed"
            try:
                seconds = source(cancel, consume)
            except CloseError:
                status = "unconfirmed"
                raise
            finally:
                emit(status, None)
            check(cancel)
            elapsed = monotonic() - started
            used = process_time() - cpu
            if segmenter.peak < -100:
                raise CaptureError("No llegó señal. Revisa el micrófono de Windows.")
            # La entrada ya está cerrada. Solo quedan frases completas en la cola.
            while pending:
                check(cancel)
                collect()
                if pending:
                    cancel.wait(.02)
        finally:
            for future, *_ in pending:
                future.cancel()
    check(cancel)
    percent = 100 * used / max(.001, elapsed) / (psutil.cpu_count() or 1)
    return Report(seconds, tuple(observations), segmenter.long_count, busy, bool(segmenter.parts),
                  used, percent, peak / 2**20, segmenter.background, segmenter.threshold,
                  segmenter.long_frames / FPS)


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str
    target: bool = False


GUIDE = (
    Cue(4, 8, "Di «Alfred»", True),
    Cue(11, 15, "Di «Alfredo»"),
    Cue(18, 22, "Di «Alfred llegó temprano»"),
    Cue(25, 29, "Teclea ASDF varias veces"),
    Cue(33, 35, "Primera llamada · Di «Alfred»", True),
    Cue(35.5, 38, "Segunda llamada · Di «Alfred»", True),
    Cue(43, 47, "Di «¿Ya terminaste la tarea?»"),
    Cue(51, 55, "Di «¿Alfred?»", True),
)


def instruction(seconds):
    for cue in GUIDE:
        if cue.start <= seconds < cue.end:
            return cue.text
        if seconds < cue.start:
            return "Guarda silencio"
    return "Guarda silencio hasta el final"


def summary(report):
    """Se atribuye cada llamada por el inicio de actividad, no por su respuesta tardía."""
    calls = [e for e in report.events if e.decision is Decision.CALL]
    targets = [c for c in GUIDE if c.target]
    hits = sum(any(c.start <= e.start < c.end for e in calls) for c in targets)
    lines = [
        f"Alfred · Práctica 15 · Small · entrada {report.seconds:.2f}/{DURATION} s",
        f"Según la guía · llamadas {hits}/{len(targets)} · activaciones extra {len(calls)-hits}",
        f"Descartes · largos {report.long} · cola llena {report.busy} · final parcial {int(report.partial)}",
        f"Fondo {report.background:.1f} dBFS · umbral {report.threshold:.1f} dBFS",
        f"Proceso · CPU {report.cpu_seconds:.1f} s ({report.cpu_percent:.1f} % del equipo) · RAM máx. muestreada {report.ram_mib:.0f} MiB",
    ]
    if report.long:
        lines.append(f"Sin reconocimiento por tramos largos · {report.long_seconds:.2f} s")
    if not report.events:
        lines.append("Ningún recorte llegó a Small. Repite con silencio al inicio y revisa el ruido de fondo.")
    if calls:
        lines.append(f"Mediana desde última actividad hasta detección {median(e.latency for e in calls):.2f} s")
    for e in report.events:
        overlap = " · durante cálculo anterior" if e.overlap else ""
        lines.append(f"{e.start:.2f} s · {e.decision.value} · espera {e.latency:.2f} s · cálculo {e.calculation:.2f} s{overlap}")
    return "\n".join(lines)
