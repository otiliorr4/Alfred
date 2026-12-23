"""Práctica 18A.4. Banco de simulación del detector por bloques. No abre equipos, no usa la red y no guarda audio.

El banco conoce la toma completa, porque la fabrica. El detector recibe cada bloque de 20 ms y nada más.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
from queue import Queue
import sys
from threading import Event, Thread
from time import perf_counter, sleep
import tracemalloc
from typing import NamedTuple

import numpy as np

from alfred.voice import eco, incremental as inc, intervencion as lab
from alfred.voice.capture import FPS, MODEL_RATE as RATE
from alfred.voice.intervencion import ALONE, KEYS, MIXED, SOFT, SPEAK, TYPE, VOICE
from alfred.voice.serena import convertir

BLOCK = 1 / FPS
REACTION = .4  # Segundos entre la señal y el sonido de la persona simulada.
ECHO, NOISE = -50., -68.  # dBFS de Serena en el micrófono y del fondo, a 16 kHz.
LOUD = {VOICE: -32., SOFT: -43., KEYS: -40.}
CHANGE = 4.42  # Cuándo falla el micrófono, desde la voz de Serena. Es el instante de la auditoría de la 18A.3.
# Recorrido: alineación y cuándo empieza a escuchar, en segundos de voz de Serena.
FULL = "Toma completa, 1.5 s"
PATHS = {"Por bloques, 1.5 s": (1.5, None), "Por bloques, 0.3 s, mismo tramo": (.3, 1.55),
         "Por bloques, 0.3 s, desde el inicio": (.3, None)}
FIRST = lab.WINDOW * BLOCK + .02  # Ocho tramas y la espera del filtro. Antes no cabe ninguna decisión.
SAME, EARLY = list(PATHS)[0], list(PATHS)[-1]


@dataclass(frozen=True)
class Scene:
    """Una toma. Los instantes cuentan desde que empieza la voz de Serena en la salida."""
    name: str
    phrase: str
    speaks: float | None = None
    types: float | None = None
    loud: float = LOUD[VOICE]
    gain: float = 0.  # dB que cambia el micrófono desde CHANGE.
    lost: tuple = ()  # Tramo en ceros.


INCOMPLETE = "captura incompleta"  # Los bloques se acabaron antes que el tramo.


@dataclass(frozen=True)
class Run:
    """Lo que hizo un recorrido. Tiempos en segundos de la toma.

    problem dice por qué no llegó al final. Con at, el fallo fue posterior a la decisión, que se conserva.
    """
    at: float | None
    crossed: float | None  # Primer cruce de nivel.
    problem: str | None = None
    ready: float | None = None  # Cuándo habían llegado las muestras necesarias.
    emitted: float | None = None  # Además, con el cálculo y la cola, a partir de costes medidos.
    costs: tuple = ()
    behind: float = 0.
    queue: int = 0
    heard: float | None = None  # Cuándo empezó a escuchar.
    size: int = 0
    frames: int = 0  # Tramas de 20 ms evaluadas.


class Pace(NamedTuple):
    """Atraso de cada bloque atendido y mayor cola. Solo es una medición si problem es None."""
    late: list
    depth: int
    problem: str | None
    blocks: int
    frames: int
    decision: inc.Decision | None


# Señales

def room(rng):
    """Respuesta de una sala pequeña con una bocina sin graves. A 48 kHz."""
    n = 9600
    t = np.arange(n) / 48000
    h = rng.normal(size=n) * np.exp(-t / .036) * .02
    h[0] = 1
    for at in rng.integers(20, 960, 12):
        h[at] += rng.uniform(-.5, .5)
    f = 1j * np.fft.rfftfreq(2 * n, 1 / 48000)
    return np.fft.irfft(np.fft.rfft(h, 2 * n) * (f / (f + 300)) ** 2 * (8000 / (f + 8000)) ** 2, 2 * n)


def _level(x, db):
    return x * 10 ** (db / 20) / np.std(x)


def typing(rng, n, rate):
    """Pulsaciones a ritmo humano, cada una con su golpe y su vuelta."""
    x, at = np.zeros(n + rate), 0
    t = np.arange(rate // 25) / rate
    while at < n:
        for late, force in ((0, 1.), (rng.uniform(.05, .09), .5)):
            hit = rng.normal(size=len(t)) * np.exp(-t / rng.uniform(.003, .009))
            hit += .6 * np.sin(2 * np.pi * rng.uniform(180, 420) * t) * np.exp(-t / .012)
            a = at + round(late * rate)
            x[a:a + len(t)] += force * rng.uniform(.6, 1.2) * hit
        at += round(rng.uniform(.09, .17) * rate)
    return x[:n]


class Studio:
    """Serena, una sala y una persona simulada con la misma voz sintética a otro tono."""
    def __init__(self, voice, person, rate, seed, ppm=30.):
        self.voice, self.person, self.rate, self.ppm = voice, person, rate, ppm
        self.rng = np.random.default_rng(seed)
        self.room = room(self.rng)
        self.level = None

    def sent(self, phrase):
        """Lo que se entrega a la salida, con sus silencios y en bloques completos."""
        clip, size = convertir(self.voice.clips[phrase], self.voice.hz, self.rate), self.rate // FPS
        blocks = -(-(round((eco.PRE + eco.TAIL) * self.rate) + len(clip)) // size)
        out = np.zeros(blocks * size, dtype=np.float32)
        a = round(eco.PRE * self.rate)
        out[a:a + len(clip)] = clip
        return out

    def heard(self, scene, delay):
        """La entrada del micrófono con 16 bits, y en qué segundo de la toma empieza la persona."""
        out, rate = self.sent(scene.phrase), self.rate
        n, rng = len(out), self.rng
        size = 1 << (2 * n).bit_length()
        f = np.fft.rfftfreq(size, 1 / rate)
        gain = np.interp(f, np.fft.rfftfreq(len(self.room), 1 / 48000), np.fft.rfft(self.room))
        wide = np.fft.irfft(np.fft.rfft(out, size) * gain, 8 * size) * 8
        echo = np.interp((np.arange(n) * (1 - self.ppm * 1e-6) - delay * rate) * 8, np.arange(8 * n), wide[:8 * n])
        if self.level is None:  # El volumen queda fijo desde la primera toma.
            self.level = 10 ** (ECHO / 20) / np.std(echo[round((eco.PRE + .8) * rate):-rate])
        x = echo * self.level + rng.normal(size=n) * 10 ** (NOISE / 20) * (rate / RATE) ** .5
        zero, onset = eco.PRE + self.voice.starts[scene.phrase], None
        if scene.types is not None:
            a = round((zero + scene.types) * rate)
            x[a:] += _level(typing(rng, n - a, rate), LOUD[KEYS])
        if scene.speaks is not None:
            onset = zero + scene.speaks
            words = convertir(self.person[rng.integers(len(self.person))], self.voice.hz, rate)
            a = round(onset * rate)
            x[a:a + len(words)] += _level(words, scene.loud)[:n - a]
        x[round((zero + CHANGE) * rate):] *= 10 ** (scene.gain / 20)
        if scene.lost:
            x[slice(*(round((zero + t) * rate) for t in scene.lost))] = 0
        return (np.round(np.clip(x, -1, 1) * 32767) / 32767).astype(np.float32), out, onset

    def prepare(self):
        """La calibración y la referencia de la 18A.3, con las tomas completas."""
        self.rng = np.random.default_rng(self.rng.integers(2 ** 32))
        mic, out, _ = self.heard(Scene("calibración", "calibración"), .130)
        self.model = eco.fit(self._down(mic), self._down(out)).model
        mic, out, _ = self.heard(Scene("referencia", "referencia"), .121)
        self.reference = lab.analyse(self._down(mic), self._down(out), self.model, None, None, {})

    def _down(self, x):
        return np.array(eco._resample(x, self.rate), dtype=np.float64)

    def full(self, mic, out):
        """La 18A.3 con la toma completa. También devuelve dónde termina el tramo evaluado."""
        raw, played = self._down(mic), self._down(out)
        end = ending(self.model, played)
        if len(raw) < end * RATE:
            return Run(None, None, INCOMPLETE), end
        try:
            lost = lab.lost(mic, self.rate, (inc.QUIET, (self._begin(played), end))) >= lab.LOST
            rest = lab.analyse(raw, played, self.model, self.reference, self.voice.vad, {}).rest
        finally:
            raw.fill(0)
        if lost or rest is None or not rest.vad:
            return Run(None, None, inc.BROKEN if lost else inc.UNALIGNED if rest is None else inc.UNHEARD), end
        return Run(rest.combined, rest.level), end

    def _begin(self, played):
        return eco.span(eco._high(played), self.model, len(played))[0] / RATE

    def blocks(self, mic, out, end, align, listen, cancel=None):
        """Entrega la toma bloque a bloque hasta que el detector termina. end es el final de la frase en la toma."""
        size = self.rate // FPS
        detector = inc.Detector(self.model, self.reference.rest, self.rate, inc.Silero(self.voice.vad), align=align,
                                listen=listen, stop=end)
        costs, emitted, heard = [], None, None
        try:
            for i in range(min(len(mic), len(out)) // size):
                if cancel is not None and cancel.is_set():
                    raise InterruptedError
                start = perf_counter()
                found = detector.feed(mic[i * size:(i + 1) * size], out[i * size:(i + 1) * size])
                costs.append(perf_counter() - start)
                if found:
                    emitted = i
                if heard is None and detector.cursor is not None:
                    heard = (detector.begin + detector.wait) / RATE
                if ended(detector):
                    break
            done, first, crossed = clock(costs), detector.combined, detector.level
            late = [d - (i + 1) * BLOCK for i, d in enumerate(done)]
            return Run(first and first.at, crossed and crossed.at, trouble(detector), first and first.ready,
                       first and done[emitted], tuple(costs), max(late, default=0.), queued(done), heard, detector.size,
                       detector.frames)
        finally:
            detector.close()


def ending(model, played):
    """Segundo de la toma donde acaba la frase, según lo entregado a la salida. No mira el micrófono."""
    return eco.span(eco._high(played), model, len(played))[2] / RATE


def ended(detector):
    return detector.failed or detector.status == inc.FINISHED


def trouble(detector):
    """None solo si evaluó el tramo completo."""
    return None if detector.status == inc.FINISHED else detector.status if detector.failed else INCOMPLETE


def clock(costs):
    """Cuándo terminaría cada bloque si llegara uno cada 20 ms y se atendieran en orden."""
    done, now = [], 0.
    for i, cost in enumerate(costs):
        now = max(now, (i + 1) * BLOCK) + cost
        done.append(now)
    return done


def queued(done):
    """Bloques que llegan a esperar mientras se calcula otro."""
    arrived = (np.arange(len(done)) + 1) * BLOCK
    return int(max((np.searchsorted(arrived, d - 1e-12) - i - 1 for i, d in enumerate(done)), default=0))


# Escenas

def scenes(phrase):
    """Los cinco escenarios de la 18A.3."""
    speak, key = lab.WHEN[SPEAK] + REACTION, lab.WHEN[TYPE] + REACTION
    return [Scene(ALONE, phrase), Scene(VOICE, phrase, speak), Scene(SOFT, phrase, speak, loud=LOUD[SOFT]),
            Scene(KEYS, phrase, types=key), Scene(MIXED, phrase, speak, key)]


STARTS = .1, .3, .5, .7, 1., 1.5, 1.8


def early(phrase):
    """Alguien habla o teclea mientras se alinea o apenas termina."""
    return ([Scene(f"{name} a {at:.1f} s", phrase, at, loud=LOUD[name]) for name in (VOICE, SOFT) for at in STARTS]
            + [Scene(f"{KEYS} desde {at:.1f} s", phrase, types=at) for at in (.1, .7)])


def faults(phrase):
    """Nadie habla. Una decisión siempre es falsa, salvo en la última, donde se pierde la señal tras la voz."""
    return ([Scene(f"Ganancia {db:+.0f} dB", phrase, gain=db) for db in (0., -3., -6.)]
            + [Scene("Ceros 300 ms", phrase, lost=(CHANGE, CHANGE + .3)), Scene("Ceros hasta el final", phrase, lost=(CHANGE, 99.)),
               Scene("Voz y después ceros", phrase, 3., lost=(5., 99.))])


def outcome(scene, run, onset, zero):
    """Las categorías de la 18A.3. onset es el inicio conocido de la voz, sin reacción que descontar."""
    if run.at is None:
        return lab.UNKNOWN if run.problem else lab.CLEAN if onset is None else lab.MISSED
    if onset is None:
        return lab.FALSE
    if run.at <= onset:
        return lab.EARLY if scene.types is None or run.at <= zero + scene.types else lab.TYPING
    return lab.HIT


def play(studio, scene, delay):
    """{recorrido: (resultado, Run)} y el inicio de la voz, sobre exactamente la misma toma."""
    mic, out, onset = studio.heard(scene, delay)
    zero = eco.PRE + studio.voice.starts[scene.phrase]
    try:
        whole, end = studio.full(mic, out)
        runs = {FULL: whole} | {name: studio.blocks(mic, out, end, *path) for name, path in PATHS.items()}
    finally:
        mic.fill(0)
    return {name: (outcome(scene, run, onset, zero), run) for name, run in runs.items()}, onset


# Ritmo real

def paced(studio, scene, delay, path):
    """Un hilo entrega los bloques cada 20 ms de reloj y otro los atiende. Sin equipos, pero con esperas de verdad.

    Se detiene cuando el detector termina o falla. Un detector parado atendería la cola sin trabajar.
    """
    mic, out, _ = studio.heard(scene, delay)
    size, line, late, depth = studio.rate // FPS, Queue(), [], []
    detector = inc.Detector(studio.model, studio.reference.rest, studio.rate, inc.Silero(studio.voice.vad),
                            align=path[0], listen=path[1], stop=ending(studio.model, eco._resample(out, studio.rate)))
    count, gone = min(len(mic), len(out)) // size, Event()
    start = perf_counter()

    def deliver():
        for i in range(count):
            sleep(max(0., start + (i + 1) * BLOCK - perf_counter()))
            if gone.is_set():
                return
            line.put(i)

    sender = Thread(target=deliver, daemon=True)
    sender.start()
    try:
        for _ in range(count):
            i = line.get(timeout=2)
            depth.append(line.qsize())
            detector.feed(mic[i * size:(i + 1) * size], out[i * size:(i + 1) * size])
            late.append(perf_counter() - start - (i + 1) * BLOCK)
            if ended(detector):
                break
        return Pace(late, max(depth, default=0), trouble(detector), detector.blocks, detector.frames, detector.combined)
    finally:
        gone.set()
        sender.join()
        detector.close()
        mic.fill(0)


# Informe

def _ms(values):
    return "  --  " if not len(values) else "/".join(f"{1000 * f(values):.0f}" for f in (np.median, lambda v: np.percentile(v, 95), max))


def compare(results):
    """Resultados por recorrido y diferencias con la 18A.3. results es [(escena, {recorrido: (resultado, Run)}, inicio)]."""
    lines = []
    for name in (FULL, *PATHS):
        kinds = {}
        for scene, runs, _ in results:
            kind, run = runs[name]
            after = f" y después {run.problem}" if run.at is not None and run.problem else ""
            kinds.setdefault(scene.name, Counter())[kind + after] += 1
        lines.append(f"{name}: " + "; ".join(f"{s} {', '.join(f'{k} {n}' for k, n in c.items())}" for s, c in kinds.items()))
    for name in PATHS:
        pairs = [(runs[FULL], runs[name]) for _, runs, _ in results]
        moved = [round(1000 * (b.at - a.at)) for (_, a), (_, b) in pairs if None not in (a.at, b.at)]
        same = sum(x == y and (a.at is None or abs(a.at - b.at) < 1e-6) for (x, a), (y, b) in pairs)
        lines.append(f"{name}: mismo resultado e instante que la toma completa en {same}/{len(pairs)}"
                     + (f", diferencia de {min(moved):+d} a {max(moved):+d} ms" if moved else ""))
    return lines


def delays(results, starts):
    """Demora desde el inicio conocido de la voz. Mediana, p95 y máximo en ms."""
    lines = []
    opening = [(s, runs, eco.PRE + starts[s.phrase]) for s, runs, _ in results]
    for name in PATHS:
        hits = [(run, onset) for _, runs, onset in results for kind, run in [runs[name]] if kind == lab.HIT]
        lines.append(f"{name}: {len(hits)} aciertos · señal decisiva {_ms([r.at - o for r, o in hits])} · muestras disponibles "
                     f"{_ms([r.ready - o for r, o in hits])} · emitida {_ms([r.emitted - o for r, o in hits])}")
        heard = [(r.heard - z) * 1000 for _, runs, z in opening for r in [runs[name][1]] if r.heard is not None]
        if heard:
            lines.append(f"{name}: escucha desde {min(heard):.0f} a {max(heard):.0f} ms de voz de Serena. Con ocho tramas de nivel y "
                         f"la espera del filtro no puede avisar antes de {min(heard) + 1000 * FIRST:.0f} ms")
    return lines


def load(results):
    """Coste por bloque y cola simulada con esos costes. Solo de las tomas que llegaron al final."""
    lines = []
    for name in PATHS:
        runs = [r[name][1] for _, r, _ in results if r[name][1].problem is None]
        if not runs:
            lines.append(f"{name}: ninguna toma llegó al final, sin medición de coste")
            continue
        costs = np.array([c for r in runs for c in r.costs]) * 1000
        lines.append(f"{name}: {len(runs)}/{len(results)} tomas completas · por bloque {np.median(costs):.2f}/{np.percentile(costs, 95):.2f}/{costs.max():.1f} ms · atraso máximo "
                     f"{1000 * max(r.behind for r in runs):.0f} ms · cola máxima {max(r.queue for r in runs)} bloques · atraso al "
                     f"final {1000 * max(clock(r.costs)[-1] - len(r.costs) * BLOCK for r in runs):.1f} ms · memoria del detector "
                     f"{max(r.size for r in runs) / 1024:.0f} KiB")
    return lines


def voices(cancel):
    """Serena y dos personas simuladas, con su misma voz a otro tono y ritmo."""
    voice = lab.prepare(cancel)
    clips, hz, _ = eco.render({"persona": "Alfred, espera."}, .5, 4, cancel)
    clip = clips["persona"]
    loud = np.flatnonzero(np.abs(clip) > .02)
    clip = clip[loud[0]:loud[-1]]
    return voice, [np.interp(np.arange(0, len(clip) - 1, step), np.arange(len(clip)), clip).astype(np.float32)
                   for step in (.82, 1.25)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--semilla", type=int, default=1, help="cambia la sala, los ruidos y los retardos")
    parser.add_argument("--frecuencia", type=int, choices=(44100, 48000), default=48000)
    parser.add_argument("--deriva", type=float, default=30., help="diferencia entre los dos relojes, en ppm")
    parser.add_argument("--parte", choices=("comparar", "tempranas", "fallos", "ritmo", "todo"), default="todo")
    args = parser.parse_args(argv)
    voice, person = voices(Event())
    studio = Studio(voice, person, args.frecuencia, args.semilla, args.deriva)
    studio.prepare()
    print(f"Alfred · Práctica 18A.4 · Simulación · {args.frecuencia} Hz · semilla {args.semilla} · deriva {studio.ppm:.0f} ppm, "
          f"estimada {studio.model.drift:.1f}")
    print(f"Serena sostenida {studio.reference.mic:.1f} dBFS, residuo {studio.reference.rest:.1f} dBFS")
    rng = np.random.default_rng(args.semilla + 100)
    for part, title, make in (("comparar", "Los cinco escenarios de la 18A.3", scenes),
                              ("tempranas", "Al principio de la frase", early), ("fallos", "Cambios y pérdidas de señal", faults)):
        if args.parte not in (part, "todo"):
            continue
        results = [(s, *play(studio, s, rng.uniform(.095, .165))) for p in list(lab.PHRASES)[2:] for s in make(p)]
        print(f"\n== {title}")
        for line in compare(results) + ["Demora desde el inicio de la voz, mediana/p95/máximo en ms:"] + delays(results, voice.starts) + load(results):
            print("·", line)
    valid = True
    if args.parte in ("ritmo", "todo"):
        print("\n== Al ritmo real, con dos hilos y sin equipos")
        for name in (SAME, EARLY):
            pace = paced(studio, scenes("ronda 1")[-1], .13, PATHS[name])
            mic, out, _ = studio.heard(scenes("ronda 1")[-1], .13)
            end = ending(studio.model, studio._down(out))
            tracemalloc.start()  # En otra pasada, porque retrasa el cálculo.
            again = studio.blocks(mic, out, end, *PATHS[name])
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            if pace.problem or again.problem:
                valid = False
                print(f"· {name}: MEDICIÓN NO VÁLIDA, {pace.problem or again.problem} tras {pace.blocks} bloques y "
                      f"{pace.frames} tramas evaluadas")
                continue
            late, depth = pace.late, pace.depth
            print(f"· {name}: atraso {np.median(late) * 1000:.1f}/{np.percentile(late, 95) * 1000:.1f}/{max(late) * 1000:.1f} ms · "
                  f"cola máxima {depth} · último segundo {max(late[-FPS:]) * 1000:.1f} ms · pico del detector con sus cálculos {peak / 2 ** 20:.1f} MiB · "
                  f"{pace.blocks} bloques, {pace.frames} tramas evaluadas, {'decidió' if pace.decision else 'sin decisión'}")
    print("\nEl atraso y la cola de las tres primeras partes se calculan con costes medidos, no en vivo.")
    return 0 if valid else 1


if __name__ == "__main__":
    sys.exit(main())
