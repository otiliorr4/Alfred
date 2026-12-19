"""Práctica 10. Una toma por intento. No existe ruta de despacho."""
from dataclasses import dataclass
from statistics import median
from time import perf_counter

from .ajustes import GLOSSARY, tokens
from .capture import CaptureCancelled
from .final_frase import CALIBRATION, MAX_SECONDS, SILENCE, Gate, capture_auto
from .medicion import errors
from .modelo import SMALL, SMALL_FILES
from .reconocer import NoTranscript, load, recognize


@dataclass(frozen=True)
class Prompt:
    title: str
    phrase: str
    guide: str
    control: str = ""


PROMPTS = (
    Prompt("Frase corta", "¿Qué hora es?", "Pregunta una sola vez, con tu voz habitual."),
    Prompt("Negación", "No abras MATLAB todavía.", "Habla con naturalidad, sin exagerar el «No»."),
    Prompt("Nombre propio", "Alfredo llega mañana por la tarde.", "Di «Alfredo» como lo dirías normalmente."),
    Prompt("Mecatrónica", "Compara el ESP32 con el STM32.", "Pronuncia las siglas como acostumbras."),
    Prompt("Pausa breve", "Recuérdame llevar el sensor mañana.",
           "Después de «sensor» haz una pausa breve, de medio segundo, y termina la frase."),
    Prompt("Pausa larga", "No abras el bloc de notas.",
           "Después de «abras» espera un segundo y continúa. Es normal que esta prueba encuentre el límite."),
    Prompt("Silencio", "Permanece en silencio.",
           "No hables ni teclees. Espera a que se cierre el micrófono.", "Sigue en silencio"),
    Prompt("Teclado", "Teclea unas letras sin hablar.",
           "Espera la señal y pulsa algunas letras. Evita atajos y teclas de control.", "Teclea ahora sin hablar"),
)


VALIDATION = (
    Prompt("Inicio de voz", "Alfredo llega mañana por la tarde.",
           "Espera «Habla ahora» y usa tu volumen normal. No hace falta acercarse."),
    Prompt("Pausa al pensar", "No abras el bloc de notas.",
           "Después de «abras» deja una pausa algo menor a un segundo y termina la frase."),
    Prompt("Ritmo natural", "Recuérdame llevar el sensor mañana.",
           "Habla como si me lo pidieras en una conversación. Haz las pausas que necesites."),
)


@dataclass(frozen=True)
class Trial:
    text: str
    reason: str
    seconds: float
    inference: float | None
    total: float
    gate: Gate | None = None


def load_small():
    return load(SMALL, SMALL_FILES)


def measure(engine, cancel, emit, record=capture_auto, decode=recognize) -> Trial:
    """Mide desde la apertura de entrada hasta obtener texto, sin cargar el motor."""
    if cancel.is_set():
        raise CaptureCancelled
    start = perf_counter()
    result = record(cancel, lambda sec, phase: emit("progress", (sec, phase)))
    if cancel.is_set():
        raise CaptureCancelled
    emit("closed", result.seconds)
    text, inference = "", None
    if result.audio is not None:
        if cancel.is_set():
            raise CaptureCancelled
        before = perf_counter()
        try:
            text = decode(engine, result.audio, cancel, beam_size=3, hotwords=GLOSSARY).text
        except NoTranscript:
            pass
        inference = perf_counter() - before
    if cancel.is_set():
        raise CaptureCancelled
    return Trial(text, result.reason, result.seconds, inference, perf_counter() - start, result.gate)


def summary(history, *, prompts=PROMPTS, silence=SILENCE):
    """Una fila por intento aceptado, sin reproducir el texto de la toma."""
    lines = [f"Alfred · Práctica 10 · Small · fondo {CALIBRATION:.1f} s · pausa {silence:.1f} s"]
    speech = []
    for i, (trial, verdict) in enumerate(history):
        prompt = prompts[i]
        if prompt.control:
            outcome = ("filtrada" if trial.inference is None else
                       "texto inesperado" if trial.text else "actividad sin texto")
            lines.append(f"{i+1} · {prompt.title} · {outcome} · {trial.seconds:.2f} s")
            continue
        speech.append(trial)
        ref, hyp = tokens(prompt.phrase), tokens(trial.text)
        end = "sí" if hyp[-1:] == ref[-1:] else "no"
        negation = ""
        if ref[0] == "no":
            negation = " · «no» inicial " + ("sí" if hyp[:1] == ["no"] else "no")
        if "abras" in ref and "habras" in hyp:
            negation += " · variante con h"
        latency = "omitido" if trial.inference is None else f"{trial.inference:.2f} s"
        lines.append(f"{i+1} · {trial.reason} {trial.seconds:.2f} s · cálculo {latency}"
                     f" · total {trial.total:.2f} s · {verdict} · errores {errors(ref, hyp)}"
                     f" · última palabra {end}{negation}")
        if trial.gate is not None and (trial.inference is None or prompts == VALIDATION):
            gate = trial.gate
            lines.append(f"   Fondo {gate.background_db:.1f} · umbral {gate.threshold_db:.1f}"
                         f" · máxima trama {gate.peak_db:.1f} dBFS · apertura {gate.max_run_ms}/80 ms")
    if speech:
        duration = median(t.seconds for t in speech)
        elapsed = median(t.total for t in speech)
        lines.insert(1, f"Medianas de {len(speech)} frases · escucha {duration:.2f} s"
                        f" · diferencia frente a {MAX_SECONDS:g} s fijos {MAX_SECONDS-duration:.2f} s"
                        f" · total {elapsed:.2f} s")
    return "\n".join(lines)
