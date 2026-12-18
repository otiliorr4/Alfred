"""Práctica 10B. Comparación pareada de pausas en una sola toma por frase."""
from dataclasses import dataclass
from statistics import median

from .ajustes import GLOSSARY, tokens
from .capture import CaptureCancelled
from .ensayo import Prompt
from .final_frase import MARGINS, MAX_SECONDS, REFERENCE_MS, capture_margins
from .medicion import errors
from .reconocer import NoTranscript, recognize

PROMPTS = (
    Prompt("Ritmo habitual", "No abras MATLAB todavía.",
           "Di la frase de corrido, sin forzar el «no»."),
    Prompt("Conversación", "Alfredo llega mañana por la tarde.",
           "Habla a tu ritmo normal. Deja el resto de la toma en silencio."),
    Prompt("Pausa breve", "Recuérdame llevar el sensor mañana.",
           "Después de «sensor» haz una pausa de medio segundo y termina la frase."),
    Prompt("Pausa intermedia", "Compara MATLAB con Simulink.",
           "Espera algo menos de un segundo después de «MATLAB» y continúa."),
    Prompt("Pausa larga", "No abras el bloc de notas.",
           "Espera aproximadamente un segundo después de «abras» y termina la frase."),
)
OPTIONS = (*MARGINS, REFERENCE_MS)


@dataclass(frozen=True)
class Reading:
    text: str
    seconds: float
    reason: str
    posterior: bool


def measure(engine, cancel, emit, record=capture_margins, decode=recognize):
    if cancel.is_set():
        raise CaptureCancelled
    clips = record(cancel, lambda sec, phase: emit("progress", (sec, phase)))
    if cancel.is_set():
        raise CaptureCancelled
    emit("closed", MAX_SECONDS)
    cache, readings = {}, {}
    for margin in OPTIONS:
        if cancel.is_set():
            raise CaptureCancelled
        endpoint = clips[margin]
        # clips mantiene vivos los arrays. Reutilizar solo recortes idénticos de esta toma.
        key = id(endpoint.audio)
        if endpoint.audio is not None and key not in cache:
            try:
                result = decode(engine, endpoint.audio, cancel, beam_size=3, hotwords=GLOSSARY)
                cache[key] = result.text
            except NoTranscript:
                cache[key] = ""
        readings[margin] = Reading(cache.get(key, ""), endpoint.seconds, endpoint.reason, endpoint.posterior)
    if cancel.is_set():
        raise CaptureCancelled
    return readings


def label(margin):
    return "Referencia" if margin == REFERENCE_MS else f"{margin} ms"


def summary(history):
    """Solo métricas de tomas aceptadas. Nunca copiar texto dictado."""
    lines = [f"Alfred · Práctica 10B · Small · {len(history)} tomas de {MAX_SECONDS:g} s · cierres simulados"]
    if not history:
        return lines[0]
    targets = [tokens(p.phrase) for p in PROMPTS[:len(history)]]
    negatives = sum(t[0] == "no" for t in targets)
    silent = [i for i, (readings, _) in enumerate(history, 1)
              if readings[REFERENCE_MS].reason == "sin actividad"]
    if silent:
        lines.append(f"Tomas sin actividad detectada {silent}")
    for margin in OPTIONS:
        rows = [readings[margin] for readings, _ in history]
        later, missing, no_missing, confusion = [], [], [], []
        edits = []
        for i, (target, row) in enumerate(zip(targets, rows, strict=True), 1):
            heard = tokens(row.text)
            edits.append(errors(target, heard))
            if row.posterior:
                later.append(i)
            if heard[-1:] != target[-1:]:
                missing.append(i)
            if target[0] == "no":
                if heard[:1] != ["no"]:
                    no_missing.append(i)
                if "habras" in heard and "abras" in target:
                    confusion.append(i)
        times = [r.seconds for r in rows]
        lines.append(f"{label(margin)} · mediana {median(times):.2f} s · tiempos {times}"
                     f" · actividad posterior {later} · final distinto {missing}"
                     f" · «no» inicial {negatives-len(no_missing)}/{negatives}"
                     f" · variante con h {confusion} · errores por frase {edits}")
    return "\n".join(lines)
