"""Práctica 08. Comparación pareada local sin despachar órdenes."""
from dataclasses import dataclass
import gc
import re
from statistics import median
from time import perf_counter, process_time
import unicodedata

import psutil

from .capture import CaptureCancelled
from .hashes import SMALL_FILES, WHISPER_FILES
from .modelo import MODELS, WHISPER, WHISPER_URL, install
from .reconocer import NoTranscript, load, recognize

SMALL = MODELS / "whisper-small"
SMALL_URL = "https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/"
MODELS_AB = {"Base": (WHISPER, WHISPER_FILES), "Small": (SMALL, SMALL_FILES)}

BLOCKS = (
    ("Uso diario", (
        "Alfred, ¿qué hora es?",
        "¿Cuánta batería me queda?",
        "Guarda un recordatorio para mañana a las nueve.",
        "Abre el bloc de notas.",
        "¿Cómo me fue en el laboratorio?",
    )),
    ("Mecatrónica", (
        "Alfred, abre MATLAB.",
        "¿Cómo calibro el acelerómetro?",
        "Revisa el voltaje de la fuente.",
        "El servomotor vibra demasiado.",
        "Explícame el control de velocidad.",
    )),
    ("Conversación", (
        "Oye, ¿qué tengo que hacer mañana?",
        "Mejor déjalo para después.",
        "¿Me lo explicas con otro ejemplo?",
        "No abras el programa todavía.",
        "Alfred, ¿qué opinas de mi diseño?",
    )),
    ("Números y unidades", (
        "La clase empieza a las ocho.",
        "Pon una alarma a las siete.",
        "El motor consume dos amperios.",
        "Necesito una resistencia de diez ohmios.",
        "El sensor trabaja a cinco voltios.",
    )),
)
DIGITS = "cero uno dos tres cuatro cinco seis siete ocho nueve diez".split()


def words(text):
    text = unicodedata.normalize("NFC", text.casefold()).translate(str.maketrans("áéíóú", "aeiou"))
    return [DIGITS[int(w)] if w in {str(i) for i in range(11)} else w
            for w in re.findall(r"[a-zñü0-9]+", text)]


def errors(ref, hyp):
    """Distancia de edición por palabras con inserción, omisión y sustitución."""
    row = list(range(len(hyp) + 1))
    for i, word in enumerate(ref, 1):
        nxt = [i]
        for j, other in enumerate(hyp, 1):
            nxt.append(min(row[j] + 1, nxt[-1] + 1, row[j - 1] + (word != other)))
        row = nxt
    return row[-1]


@dataclass(frozen=True)
class Score:
    texts: tuple[str, ...]
    edits: tuple[int, ...]
    latency: tuple[float, ...]
    cpu: float
    ram: float
    startup: float


def prepare():
    install(WHISPER, WHISPER_FILES, WHISPER_URL)
    install(SMALL, SMALL_FILES, SMALL_URL)


def compare(block, clips, stop, notify, loader=load, decode=recognize):
    refs = BLOCKS[block][1]
    if len(clips) != len(refs):
        raise ValueError("Bloque incompleto")
    process = psutil.Process()
    results = {}
    # El primer motor varía por bloque. Se libera antes de cargar el otro.
    for name in (list(MODELS_AB) if block % 2 == 0 else list(reversed(MODELS_AB))):
        if stop.is_set():
            raise CaptureCancelled
        notify(f"Cargando Whisper {name}…")
        started = perf_counter()
        model = loader(*MODELS_AB[name])
        startup = perf_counter() - started
        try:
            texts, edits, times = [], [], []
            cpu = 0.
            rss = process.memory_info().rss
            for i, (ref, clip) in enumerate(zip(refs, clips, strict=True)):
                if stop.is_set():
                    raise CaptureCancelled
                notify(f"Whisper {name}   ·   {i+1} de {len(refs)}")
                start, cpu0 = perf_counter(), process_time()
                try:
                    text = decode(model, clip, stop).text
                except NoTranscript:
                    text = ""
                times.append(perf_counter() - start)
                cpu += process_time() - cpu0
                rss = max(rss, process.memory_info().rss)
                texts.append(text)
                edits.append(errors(words(ref), words(text)))
            results[name] = Score(tuple(texts), tuple(edits), tuple(times), cpu, rss/2**20, startup)
        finally:
            del model
            gc.collect()
    if stop.is_set():
        raise CaptureCancelled
    return results


def summary(history):
    """Solo estadísticas. No incluir audio, frases reconocidas ni identificadores."""
    lines = ["Alfred · Práctica 08 · CPU int8 · 4 hilos"]
    for block, scores in history.items():
        refs = BLOCKS[block][1]
        total = sum(len(words(s)) for s in refs)
        lines.append(f"Bloque {block + 1} · {BLOCKS[block][0]} · {len(refs)} frases")
        for name in MODELS_AB:
            s = scores[name]
            n = sum(s.edits)
            lines.append(f"{name} · WER {100*n/total:.1f}% ({n}/{total}) · exactas {s.edits.count(0)}/{len(refs)}"
                         f" · mediana {median(s.latency):.2f} s · CPU {s.cpu:.1f} s · RAM {s.ram:.0f} MiB"
                         f" · carga {s.startup:.1f} s · errores por frase {list(s.edits)}")
    return "\n".join(lines)
