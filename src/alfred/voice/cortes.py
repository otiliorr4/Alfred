"""Práctica 18A. Cuándo se habría parado a Serena. La frase siempre termina.

La toma pasa por el flujo dúplex de la práctica 13. De cada trama de 20 ms solo se conserva su nivel
mientras hace falta para decidir. El audio del micrófono no se guarda, ni siquiera en memoria.
"""
from dataclasses import dataclass, field

import numpy as np

from . import interrupcion as live
from .capture import FPS
from .interrupcion import BACKGROUND, CUE, SCRIPT, TrialError
from .serena import motor, nivel

SPEED = 1.10  # El ritmo de la 16B y la 17. La 13 conserva el suyo.
PERSIST = 5  # Ventanas de 6/8 seguidas: desde la primera válida hasta 80 ms después.
CALIBRATION, ALONE, VOICE, KEYS = "Calibración", "Serena sola", "Voz", "Teclado"
# Cada tipo de toma pasa una vez por cada posición de la ronda.
STEPS = (CALIBRATION, ALONE, VOICE, KEYS, VOICE, KEYS, ALONE, KEYS, ALONE, VOICE)
CRITERIA = (("6/8", "level"), ("Persistencia", "persistent"), ("8/8", "consecutive"))
# WDM-KS toma el equipo en exclusiva. DirectSound repite los de MME y añade alias.
SKIPPED = "Windows WDM-KS", "Windows DirectSound"


@dataclass(frozen=True)
class Port:
    """Una entrada o una salida, por nombre. Su número cambia al conectar o desconectar equipos."""
    api: str
    name: str
    copies: int = field(default=1, compare=False)  # Más de uno: el nombre no dice cuál se abriría.
    preferred: bool = field(default=False, compare=False)  # El predeterminado de su sistema de audio.

    @property
    def label(self):
        return f"{self.name}{'   ·   nombre repetido' if self.copies > 1 else ''}   ·   {self.api}"


@dataclass(frozen=True)
class Take:
    """Solo niveles en dBFS y tiempos en segundos desde el inicio de la salida."""
    background: float
    sustained: float
    threshold: float
    level: float | None
    persistent: float | None
    consecutive: float | None
    longest: float  # Racha más larga de ventanas 6/8. Diagnóstico, no decide.


class Detector(live.Detector):
    """Añade la persistencia sobre las mismas tramas que ve 6/8. No conoce el tipo de toma ni la señal."""
    def __init__(self, reference):
        super().__init__(reference)
        self.run = self.longest = 0
        self.persistent = None

    def frame(self, db):
        hit = super().frame(db)
        self.run = self.run + 1 if hit else 0
        self.longest = max(self.longest, self.run)
        if self.run == PERSIST and self.persistent is None:
            self.persistent = self.frames / FPS
        return hit

    def take(self):
        r = self.result()
        return Take(r.background, r.sustained, r.threshold, r.stopped_at, self.persistent,
                    r.consecutive_at, self.longest / FPS)


def prepare(cancel):
    model = motor()
    if cancel.is_set():
        raise InterruptedError
    samples = model.render(SCRIPT, np.random.default_rng(1071), cancel=cancel, speed=SPEED)
    if not 5 * model.hz <= len(samples) <= 7 * model.hz:
        raise ValueError("Duración del guion fuera de rango.")
    return nivel(samples), model.hz


# Dispositivos

def _listed(sd):
    """{Port: [(número actual, datos)]} de entradas y de salidas. No abre ninguno."""
    apis = sd.query_hostapis()
    found = {"input": [], "output": []}
    for index, info in enumerate(sd.query_devices()):
        api = apis[info["hostapi"]]
        name = "".join(c if c.isprintable() else " " for c in str(info["name"]))
        name = " ".join(name.split())
        # El alias de MME sigue al predeterminado de Windows y oculta qué se abre.
        if api["name"] in SKIPPED or name.endswith((" - Input", " - Output")):
            continue
        for kind, entries in found.items():
            if info[f"max_{kind}_channels"] > 0:
                entries.append((api["name"], name, index, info, api[f"default_{kind}_device"] == index))
    result = []
    for entries in found.values():
        named = {}
        for api, name, index, info, preferred in entries:
            named.setdefault((api, name), []).append((index, info, preferred))
        result.append({Port(*key, len(same), any(e[2] for e in same)): [e[:2] for e in same]
                       for key, same in named.items()})
    return result


def _reload(sd):
    """PortAudio fija su lista al iniciarse. Sin recargarla, un número podría abrir otro micrófono."""
    sd._terminate()
    sd._initialize()


def scan(cancel):
    """Entradas y salidas disponibles. Llamar siempre desde el mismo hilo que measure."""
    import sounddevice as sd
    _reload(sd)
    if cancel.is_set():
        raise InterruptedError
    return tuple(map(list, _listed(sd)))


def load(cancel):
    return prepare(cancel), scan(cancel)


def _locate(sd, chosen):
    _reload(sd)
    located = []
    for port, ports in zip(chosen, _listed(sd)):
        match = ports.get(port, [])
        if len(match) > 1:
            raise TrialError("Hay más de un equipo con el nombre elegido y no se puede saber cuál es. No se abrió "
                             "ninguno. Desconecta el repetido y repite, o reinicia la serie para elegir otro.")
        if not match:
            raise TrialError("Falta el micrófono o las bocinas que elegiste. No se usó otro equipo. "
                             "Conéctalos y repite, o reinicia la serie para elegir.")
        located.append(match[0])
    return located


def measure(clip, chosen, reference, cancel, notify):
    """Una toma con los dispositivos elegidos. chosen es (entrada, salida)."""
    if cancel.is_set():
        raise InterruptedError
    import sounddevice as sd

    (source, source_info), (dest, dest_info) = _locate(sd, chosen)
    channels = min(2, dest_info["max_output_channels"])
    if source_info["hostapi"] != dest_info["hostapi"]:
        raise TrialError("Elige un micrófono y unas bocinas del mismo sistema de audio.")
    device = source, dest
    rate = live._rate(sd, source_info, dest_info, channels, device)
    gate = Detector(reference)
    live._stream(sd, live.convertir(*clip, rate), rate, channels, gate, cancel, notify,
                 complete=True, device=device)
    if cancel.is_set():
        raise InterruptedError
    return gate.take()


# Evaluación. El tipo de toma y la señal solo se usan aquí, con las decisiones ya tomadas.

@dataclass
class Score:
    voices: int = 0
    hits: int = 0
    early: int = 0
    missed: int = 0
    alone: int = 0
    alone_cuts: int = 0
    keys: int = 0
    key_cuts: int = 0

    @property
    def ready(self):
        """La referencia piloto: 3/3 intervenciones tras la señal y 0/6 cortes en los controles."""
        return (self.voices == self.hits == self.alone == self.keys == 3
                and not self.alone_cuts and not self.key_cuts)


def began(cut, criterion):
    """Cuándo se cumplió 6/8 por primera vez en la racha que decidió. Solo la persistencia espera después."""
    return (round(cut * FPS) - (PERSIST - 1 if criterion == "persistent" else 0)) / FPS


def early(cut, criterion):
    """Lo que empezó en la señal o antes no pudo responder a ella, aunque se decidiera después."""
    return began(cut, criterion) <= CUE / FPS


def score(history, criterion):
    total = Score()
    for step, take in list(zip(STEPS, history))[1:]:
        cut = getattr(take, criterion)
        if step == VOICE:
            total.voices += 1
            total.missed += cut is None
            total.early += cut is not None and early(cut, criterion)
            total.hits += cut is not None and not early(cut, criterion)
        elif step == ALONE:
            total.alone += 1
            total.alone_cuts += cut is not None
        else:
            total.keys += 1
            total.key_cuts += cut is not None
    return total


def verdict(history):
    if len(history) < len(STEPS):
        return "Serie incompleta. Sin decisión."
    level, persistent = score(history, "level"), score(history, "persistent")
    if level.ready:  # Es el más simple y nunca responde después que la persistencia.
        return "6/8 cumple la referencia piloto (3/3 y 0/6). Candidato para probar un corte real."
    if persistent.ready:
        return "Solo la persistencia cumple la referencia piloto (3/3 y 0/6). Candidata para probar un corte real."
    return "Ningún criterio cumple la referencia piloto (3/3 y 0/6). Conserva estos resultados."


def _stamp(step, take, criterion):
    cut = getattr(take, criterion)
    if cut is None:
        return "sin corte"
    if step != VOICE:
        return f"{cut:.2f} s, falso corte"
    if not early(cut, criterion):
        return f"{cut:.2f} s, {cut - CUE / FPS:.2f} tras la señal"
    start = began(cut, criterion)
    return f"{cut:.2f} s, prematuro" + (f" (racha desde {start:.2f} s)" if start < cut else "")


def summary(history, discarded=None):
    """Sin audio, nombres de equipos ni rutas."""
    lines = [f"Alfred · Práctica 18A · Cortes simulados, Serena siempre termina · señal a {CUE / FPS:.2f} s"]
    if history:
        first = history[0]
        lines.append(f"1 · {CALIBRATION} · fondo {first.background:.1f} · referencia {first.sustained:.1f} dBFS · "
                     f"Serena sobre el fondo {first.sustained - first.background:.1f} dB")
    for i, (step, take) in list(enumerate(zip(STEPS, history), 1))[1:]:
        cuts = " · ".join(f"{name} {_stamp(step, take, key)}" for name, key in CRITERIA)
        lines.append(f"{i} · {step} · fondo {take.background:.1f} · sostenido {take.sustained:.1f} · "
                     f"umbral {take.threshold:.1f} · {cuts} · racha 6/8 {take.longest * 1000:.0f} ms")
    for name, key in CRITERIA if len(history) > 1 else ():
        s = score(history, key)
        lines.append(f"{name}{' (secundario)' if key == 'consecutive' else ''}: voz tras la señal {s.hits}/{s.voices}"
                     f", prematuros {s.early}, omisiones {s.missed}, falsos cortes con Serena sola "
                     f"{s.alone_cuts}/{s.alone} y con teclado {s.key_cuts}/{s.keys}")
    counts = discarded or {}
    lines += [f"Tomas descartadas: {counts.get('repetidas', 0)} repetidas, {counts.get('canceladas', 0)} canceladas, "
              f"{counts.get('fallidas', 0)} con error de audio",
              verdict(history),
              "El tiempo tras la señal incluye tu reacción. No es la latencia desde tu voz, que no se midió. "
              "El nivel no identifica a quien habla ni cancela el eco."]
    return "\n".join(lines)
