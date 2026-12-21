"""Práctica 14. Solo clasifica una toma solicitada. No abre un turno."""
from dataclasses import dataclass
from enum import Enum
import re
from time import perf_counter

from .capture import CaptureCancelled
from .ensayo import Prompt
from .final_frase import DICTATION_SILENCE, capture_auto
from .reconocer import NoTranscript, recognize


@dataclass(frozen=True)
class Cue(Prompt):
    expected: bool = False


PROMPTS = (
    Cue("Llamada", "Alfred", "Llámalo una vez, con tu voz normal.", expected=True),
    Cue("Nombre parecido", "Alfredo", "Pronuncia el nombre con naturalidad, sin exagerar la última vocal."),
    Cue("Mención", "Alfred llegó temprano.", "Di la frase seguida, como si hablaras de otra persona."),
    Cue("Pregunta", "¿Alfred?", "Di solo su nombre con entonación de pregunta.", expected=True),
    Cue("Conversación", "¿Ya terminaste la tarea?", "Habla como lo harías con un amigo."),
    Cue("A distancia", "Alfred", "Aléjate un poco si puedes. Llámalo sin gritar.", expected=True),
    Cue("Silencio", "Guarda silencio.", "No hables ni teclees durante esta toma.", "Sigue en silencio"),
    Cue("Teclado", "Teclea ASDF varias veces.", "Teclea a tu ritmo sin hablar.", "Teclea ahora"),
)


class Decision(Enum):
    CALL = "Alfred solo"
    SIMILAR = "Alfredo"
    MENTION = "nombre dentro de una frase"
    OTHER = "otro texto"
    UNCLEAR = "voz dudosa"
    QUIET = "sin actividad"
    LIMIT = "límite de grabación"


@dataclass(frozen=True)
class Trial:
    decision: Decision
    seconds: float
    calculation: float | None

    @property
    def detected(self):
        return self.decision is Decision.CALL


def classify(text):
    """Admite puntuación exterior habitual y mayúsculas. No aproxima nombres."""
    name = text.lower().strip(" ¿¡?!.,…")
    if name == "alfred":
        return Decision.CALL
    if name == "alfredo":
        return Decision.SIMILAR
    if re.search(r"\balfred\b", name):
        return Decision.MENTION
    return Decision.OTHER


def identify(engine, audio, cancel, *, on_miss=None):
    """Regla común sin pistas. Solo la 16A permite inspeccionar localmente un fallo."""
    try:
        result = recognize(engine, audio, cancel, require_all=True)
    except NoTranscript:
        return Decision.UNCLEAR
    decision = classify(result.text)
    if on_miss is not None and decision is not Decision.CALL and not cancel.is_set():
        on_miss(result.text)
    return decision


def measure(engine, cancel, emit, record=capture_auto):
    """El detector desconoce la frase que muestra la interfaz."""
    def check():
        if cancel.is_set():
            raise CaptureCancelled

    check()
    end = record(cancel, lambda sec, phase: emit("progress", (sec, phase)), silence=DICTATION_SILENCE)
    check()
    emit("closed", end.seconds)
    check()
    if end.audio is None:
        return Trial(Decision.QUIET, end.seconds, None)
    if end.reason != "pausa":
        return Trial(Decision.LIMIT, end.seconds, None)
    start = perf_counter()
    decision = identify(engine, end.audio, cancel)
    check()
    return Trial(decision, end.seconds, perf_counter() - start)


def verdict(trial, prompt):
    if trial.detected:
        return "Detectada" if prompt.expected else "Falsa activación"
    return "Omitida" if prompt.expected else "Sin activación"


def summary(history):
    """Solo categorías cerradas y métricas, también para una serie parcial."""
    rows = [(cue, trial) for cue, (trial, _) in zip(PROMPTS, history)]
    calls = [trial for cue, trial in rows if cue.expected]
    controls = [trial for cue, trial in rows if not cue.expected]
    lines = [
        "Alfred · Práctica 14 · Small local · nombre aislado",
        f"Llamadas detectadas {sum(t.detected for t in calls)}/{len(calls)} · "
        f"falsas activaciones {sum(t.detected for t in controls)}/{len(controls)}",
    ]
    for i, (cue, trial) in enumerate(rows, 1):
        calc = "" if trial.calculation is None else f" · cálculo {trial.calculation:.2f} s"
        lines.append(f"{i} · {cue.title} · {verdict(trial, cue)} · {trial.decision.value} · "
                     f"escucha {trial.seconds:.2f} s{calc}")
    return "\n".join(lines)
