"""Práctica 09. Compara tres ajustes de Small sobre cada recorte local."""
from dataclasses import dataclass
import re
from statistics import median
from time import perf_counter
import unicodedata

from .capture import CaptureCancelled
from .hashes import SMALL_FILES
from .medicion import DIGITS, errors
from .modelo import SMALL
from .reconocer import NoTranscript, load, recognize

GLOSSARY = "Alfred, MATLAB, Simulink, Arduino, ESP32, STM32"
PROFILES = {
    "Normal": (3, None),
    "Glosario": (3, GLOSSARY),
    "Rápido": (1, GLOSSARY),
}
BLOCKS = (
    ("Mecatrónica", (
        "Alfred, abre MATLAB.",
        "Compara MATLAB con Simulink.",
        "Conecta el sensor al Arduino.",
        "¿Cómo programo el ESP32?",
        "Revisa el código del STM32.",
    )),
    ("Conversación sin tecnicismos", (
        "Alfredo llega mañana por la tarde.",
        "No abras el programa todavía.",
        "¿Me lo explicas con otro ejemplo?",
        "La fuente entrega cinco voltios.",
        "Recuérdame llamar a mi hermano.",
    )),
    ("Sin voz", (
        "Permanece en silencio durante toda la toma.",
        "Teclea unas letras sin hablar cuando veas la señal.",
    )),
)
CONTROL = 2
TERMS = set(GLOSSARY.casefold().split(", "))
NUMBERS = {str(i): word for i, word in enumerate(DIGITS)}


def tokens(text):
    # Conservar palabras de otros alfabetos. Un texto inesperado también cuenta.
    text = unicodedata.normalize("NFC", text.casefold()).translate(str.maketrans("áéíóú", "aeiou"))
    text = re.sub(r"\b(esp|stm)[\s-]+32\b", r"\g<1>32", text)
    return [NUMBERS.get(w, w) for w in re.findall(r"[^\W_]+", text)]


@dataclass(frozen=True)
class Score:
    texts: tuple[str, ...]
    latency: tuple[float, ...]
    skipped: tuple[bool, ...]


def compare(block, clips, stop, notify, loader=load, decode=recognize):
    refs = BLOCKS[block][1]
    if len(clips) != len(refs) or (block != CONTROL and any(c is None for c in clips)):
        raise ValueError("Bloque incompleto")
    if stop.is_set():
        raise CaptureCancelled
    skipped = tuple(c is None for c in clips)
    if all(skipped):
        return {n: Score(("",) * len(clips), (), skipped) for n in PROFILES}
    notify("Cargando Small en CPU…")
    if stop.is_set():
        raise CaptureCancelled
    model = loader(SMALL, SMALL_FILES)
    names = list(PROFILES)
    previous = sum(len(phrases) for _, phrases in BLOCKS[:block])
    texts = {name: [] for name in names}
    times = {name: [] for name in names}
    for i, clip in enumerate(clips):
        # Rotar el primer ajuste para repartir el coste de la primera inferencia.
        offset = (i + previous) % len(names)
        for name in names[offset:] + names[:offset]:
            if stop.is_set():
                raise CaptureCancelled
            if clip is None:
                texts[name].append("")
                continue
            beam, hints = PROFILES[name]
            notify(f"Toma {i+1} de {len(refs)}   ·   {name}")
            if stop.is_set():
                raise CaptureCancelled
            start = perf_counter()
            try:
                text = decode(model, clip, stop, beam_size=beam, hotwords=hints).text
            except NoTranscript:
                text = ""
            times[name].append(perf_counter() - start)
            texts[name].append(text)
    if stop.is_set():
        raise CaptureCancelled
    return {n: Score(tuple(texts[n]), tuple(times[n]), skipped) for n in names}


def summary(history):
    """Solo métricas, sin transcripciones, identificadores ni datos de dispositivo."""
    lines = ["Alfred · Práctica 09 · Small · CPU int8 · 4 hilos"]
    for block, scores in history.items():
        title, refs = BLOCKS[block]
        lines.append(f"Bloque {block+1} · {title} · {len(refs)} tomas")
        for name in PROFILES:
            score = scores[name]
            if block == CONTROL:
                outcomes = ["filtrada" if skip else "texto" if text else "sin texto"
                            for skip, text in zip(score.skipped, score.texts, strict=True)]
                lines.append(f"{name} · silencio {outcomes[0]} · teclado {outcomes[1]}")
                continue
            edits = []
            total = hits = expected = extra = 0
            for ref, text in zip(refs, score.texts, strict=True):
                target, actual = tokens(ref), tokens(text)
                total += len(target)
                edits.append(errors(target, actual))
                wanted, found = TERMS.intersection(target), TERMS.intersection(actual)
                expected += len(wanted)
                hits += len(wanted & found)
                extra += len(found - wanted)
            terms = f" · términos {hits}/{expected}" if expected else ""
            n = sum(edits)
            lines.append(f"{name} · WER {100*n/total:.1f}% ({n}/{total})"
                         f" · exactas {edits.count(0)}/{len(refs)} · mediana {median(score.latency):.2f} s"
                         f"{terms} · términos extra {extra} · errores por frase {edits}")
    return "\n".join(lines)
