"""Práctica 18A.5. Dos detectores de la 18A.4 escuchan en vivo la misma toma mientras Serena termina su frase.

La función de audio solo transfiere bloques. Cada detector trabaja en su propio hilo, para que alinear uno no retrase
al otro. Ninguno conoce el escenario ni las señales y ninguno puede detener la salida.
"""
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
import gc
from threading import Event, Thread
from time import monotonic, perf_counter, sleep

import numpy as np

from . import cortes, eco, incremental as inc, interrupcion as live, intervencion as lab
from .capture import FPS, MODEL_RATE as RATE
from .cortes import TrialError
from .interrupcion import BACKGROUND
from .intervencion import (ALONE, CALIBRATION, CLEAN, EARLY, FALSE, HIT, KEYS, MISSED, MIXED, REFERENCE, SOFT, SPEAK, TYPE,
                           TYPING, UNKNOWN, UNSURE, VOICE, WINDOW)

START, LATER = "Voz al comienzo", "Voz a los 0.7 s"
ROUNDS = lab.ROUNDS[:2]
MAIN = tuple(s for r in ROUNDS for s in r)
STEPS = (CALIBRATION, REFERENCE, *MAIN, START, LATER)
SPOKEN, CONTROLS = lab.SPOKEN, lab.CONTROLS
HITS, CLEANS = (sum(s in group for s in MAIN) for group in (SPOKEN, CONTROLS))
# Detector: segundos de voz de Serena para alinear. El primero es el candidato provisional.
ROUTES = {"300 ms": .3, "1.5 s": inc.REAL}
CANDIDATE = "300 ms"

SLOTS = FPS  # Bloques de margen, un segundo. Un aviso más tardío ya no serviría y la espera medida no llegó a 0.7 s.
POLL = .003  # Segundos entre consultas de un detector que espera audio.
SETTLED = .02  # Un detector sigue el ritmo si en su último segundo no se atrasa más de un bloque.

WAITING, ALIGNING, LISTENING, DETECTED = "En espera", "Alineando", "Escuchando", "Primera detección"
FINISHED = "Terminado"
SATURATED, OVERFLOW, GAP = "micrófono saturado", "cola desbordada", "audio perdido"
STOPPED, STUCK, CRASHED = "salida interrumpida", "audio sin respuesta", "error del detector"
TARDY = "aviso tardío"
LATE_CUE, UNCLOSED = "señal tardía en pantalla", "cierre sin confirmar"
# Problemas del audio, no del detector. Si nadie decidió antes, la toma se descarta y se repite.
CAPTURE = {
    GAP: "Se perdió audio. Cierra otras aplicaciones de audio y repite.",
    STOPPED: "El audio se detuvo antes de tiempo. Revisa el micrófono y las bocinas y repite.",
    STUCK: "El audio no respondió. Revisa el micrófono y las bocinas y repite.",
    OVERFLOW: "El equipo no siguió el ritmo del audio. Cierra otras aplicaciones y repite.",
    SATURATED: "El micrófono se saturó. Si fue un golpe, repite. Si no, baja el volumen y reinicia la serie.",
    inc.BROKEN: "Se perdió la señal del micrófono durante la toma. Comprueba el cable y que no esté silenciado, y repite "
                "con F8.",
    inc.IRREGULAR: "El micrófono entregó datos no válidos. Comprueba el cable y repite.",
    LATE_CUE: "La pantalla mostró tarde la señal. Cierra otras aplicaciones y repite.",
    UNCLOSED: live.UNCLOSED,
}


@dataclass(frozen=True)
class Level:
    """Amplitud del eco frente a la calibración, en dB, con su margen. Diagnóstico: no interviene en nada."""
    db: float
    error: float
    seconds: float
    change: float = 0.  # Lo que más se aparta un segundo del conjunto.
    change_error: float = 0.


@dataclass(frozen=True)
class Heard:
    """Un detector en una toma. Segundos desde el primer bloque entregado, medidos por muestras.

    emitted y shown suman lo que pasó en el reloj desde que llegó el bloque que decide.
    """
    at: float | None = None  # Final de la señal que decide.
    ready: float | None = None  # Había llegado todo lo necesario.
    emitted: float | None = None
    shown: float | None = None
    problem: str | None = None  # Por qué no llegó al final. Con at, ocurrió después.
    began: float | None = None  # Empezó a escuchar.
    frames: int = 0
    expected: int = 0
    lag: tuple = ()  # Atraso mediano, máximo y máximo del último segundo.
    queue: int = 0

    @property
    def settled(self):
        return bool(self.lag) and self.lag[2] <= SETTLED


@dataclass(frozen=True)
class Take:
    onset: float  # Serena empieza y termina de sonar, en la salida.
    last: float
    seen: dict
    routes: dict
    level: Level | None = None
    fault: str | None = None  # Fallo que afecta a los dos detectores.


@dataclass(frozen=True)
class Voice(lab.Voice):
    def seconds(self, step):
        return eco.PRE + len(self.clips[phrase(step)]) / self.hz + eco.TAIL


def phrase(step):
    """Una frase por ronda y otra para las dos tomas tempranas."""
    return tuple(lab.PHRASES)[step if step < 2 else 2 + (step - 2) // len(ROUNDS[0])]


def signals(scenario):
    """{señal: segundos desde la voz de Serena}."""
    early = {START: {SPEAK: 0.}, LATER: {SPEAK: .7}}
    return early.get(scenario) or {cue: lab.WHEN[cue] for cue in lab.CUES.get(scenario, ())}


def cues(step):
    return signals(STEPS[step])


def prepare(cancel):
    return Voice(**vars(lab.prepare(cancel)))


def load(cancel):
    return prepare(cancel), cortes.scan(cancel)


class Marks(lab.Marks):
    """Además de las señales, cuándo se pintó cada detección."""
    def __init__(self):
        super().__init__()
        self.lit = {}

    def light(self, name):
        """Lo llama la ventana después de pintar."""
        self.lit.setdefault(name, perf_counter())


# Entre el audio y los detectores

class Line:
    """Los últimos bloques captados. Uno escribe sin esperar y los demás leen a su ritmo.

    El que escribe nunca se detiene. Si alguien se atrasa más de lo que cabe, lo sabe al leer.
    """
    def __init__(self, size, slots=SLOTS):
        self.blocks, self.stamps = np.zeros((slots, size), dtype=np.float32), np.zeros(slots)
        self.count, self.fault, self.ended = 0, None, False

    def put(self, block):
        slot = self.count % len(self.blocks)
        self.blocks[slot] = block
        self.stamps[slot] = perf_counter()
        self.count += 1  # Al final: hasta aquí nadie lo lee.

    def get(self, i):
        """Copia del bloque i y cuándo llegó, o None si ya se ha sobrescrito."""
        slot = i % len(self.blocks)
        block, stamp = self.blocks[slot].copy(), float(self.stamps[slot])
        return (block, stamp) if self.count - i < len(self.blocks) else None


class Watched(inc.Detector):
    """El detector de la 18A.4. Solo anota, por trama, cuánto se parece el micrófono al eco previsto."""
    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.match = []  # Dos números por trama, nunca audio.

    def _echo(self, start, count, shift=None):
        echo = super()._echo(start, count, shift)
        if shift is None:
            self.expected = echo
        return echo

    def _frame(self, x, block):
        power = float(self.expected @ self.expected)
        self.match.append((float(x @ self.expected) + power, power))
        super()._frame(x, block)


class Route:
    """Un detector en su hilo. Su atraso o su fallo no alcanzan al otro."""
    def __init__(self, name, detector, line, played, cancel, notify):
        self.name, self.detector, self.line, self.played = name, detector, line, played
        self.cancel, self.notify = cancel, notify
        self.lags, self.queue = [], 0
        self.problem = self.emitted = self.clock = None
        self.thread = Thread(target=self.run, daemon=True)

    def run(self):
        try:
            self.problem = self.attend()
        except Exception:
            self.problem = CRASHED  # Sin detalles. El otro detector y Serena siguen.
        if self.detector.combined is None and not self.cancel.is_set():
            self.notify(("route", self.name, (self.problem or FINISHED).capitalize()))

    def attend(self):
        """Devuelve por qué no se pudo evaluar la frase completa, o None."""
        detector, line, size, i, state = self.detector, self.line, len(self.line.blocks[0]), 0, WAITING
        while not self.cancel.is_set():
            over = line.fault or line.ended  # Antes de mirar cuántos hay: después de esto no llegan más.
            if i >= line.count:
                if over:
                    return line.fault or STOPPED
                sleep(POLL)
                continue
            got = line.get(i)
            if got is None:
                return OVERFLOW
            self.queue = max(self.queue, line.count - i - 1)
            found = detector.feed(got[0], self.sent(i, size))
            now = perf_counter()
            self.lags.append(now - got[1])
            i += 1
            if found:
                self.emitted, self.clock = i / FPS + self.lags[-1], now
                if self.decided():
                    return None
            if detector.failed:
                return SATURATED if detector.status == inc.BROKEN and detector.clipped >= 3 else detector.status
            if detector.status == inc.FINISHED:
                return None
            before, state = state, (LISTENING if detector.status == inc.LISTENING else
                                    WAITING if detector.begin is None else ALIGNING)
            if state != before and detector.combined is None:
                self.notify(("route", self.name, state))
        return None

    def sent(self, i, size):
        """Lo que se entregó a la salida en la misma llamada que captó el bloque i."""
        return self.played[i * size:(i + 1) * size]

    def decided(self):
        """La primera detección. Aquí solo se avisa. Devuelve si la ruta termina con ella."""
        self.notify(("route", self.name, DETECTED))
        return False

    def result(self, lit):
        d, lags = self.detector, np.array(self.lags)
        began = None if d.cursor is None else (d.begin + d.wait) / RATE
        # Con la voz de Serena ya localizada se sabe cuántas tramas permitía la frase, se haya alineado o no.
        expected = 0 if d.begin is None else max(0, int((d.stop - d.begin - d.wait) // inc.FRAME))
        first = d.combined
        shown = None if first is None or lit is None else self.emitted + lit - self.clock
        lag = (float(np.median(lags)), float(lags.max()), float(lags[-FPS:].max())) if len(lags) else ()
        return Heard(first and first.at, first and first.ready, self.emitted, shown, self.problem, began, d.frames, expected,
                     lag, self.queue)


def play(sd, played, rate, channels, device, line, due, marks, cancel, notify, cut=None):
    """Reproduce la frase entera y anota en line lo que oye el micrófono. Al volver, el flujo está cerrado.

    cut es la petición de callar de la 18B.1. Sin ella nada acorta la frase. Con cut.stays, callar no cierra el micrófono:
    se entrega silencio y se sigue captando hasta que alguien despierte a cut.wake o se agote cut.left. Ese plazo lo miran
    este hilo y la función de audio, así que no depende de los detectores, de la ventana ni de que lleguen bloques."""
    size, done = rate // FPS, cut.wake if cut else Event()
    warm = pos = 0

    def audio(data, out, frames, timing, status):
        nonlocal warm, pos
        out.fill(0)
        if cancel.is_set():
            raise sd.CallbackAbort
        quiet = cut is not None and cut.attend(pos)
        if quiet and cut.shuts():
            raise sd.CallbackAbort
        bad = bool(status) or frames != size
        if warm < BACKGROUND:  # Arranque en silencio, como en la 18A.3. No forma parte de la toma.
            if bad:
                line.fault = GAP
                raise sd.CallbackAbort
            warm += 1
            return
        if bad and line.fault is None:
            line.fault = GAP  # Falta un trozo. No se rellena y los detectores no reciben nada más.
        if line.fault is None:
            line.put(data[:, 0])
        if quiet:
            return
        count = min(frames, len(played) - pos)
        out[:count] = played[pos:pos + count, None]
        pos += count
        marks.frame = pos // size
        if pos == len(played):
            raise sd.CallbackStop

    if cancel.is_set():
        raise InterruptedError
    stream = sd.Stream(samplerate=rate, blocksize=size, channels=(1, channels), dtype="float32", callback=audio,
                       finished_callback=cut.finish if cut else done.set, latency="low", device=device)
    try:
        if cancel.is_set():
            raise InterruptedError
        stream.start()
        deadline, last = monotonic() + BACKGROUND / FPS + len(played) / rate + 3 + (cut.stays if cut else 0), None
        while not done.wait(min(.02, cut.left()) if cut else .02):
            if cancel.is_set():
                raise InterruptedError
            if cut and cut.left() <= 0:
                break
            if monotonic() >= deadline:
                line.fault = line.fault or STUCK
                break
            reached = [cue for cue, frame in due.items() if marks.frame >= frame]
            phase = reached[-1] if reached else "playing" if marks.frame else "background"
            if phase != last:
                notify(phase)
                last = phase
    finally:
        if cut and cut.stays:  # Empezar a cerrar no es haber cerrado. Lo segundo lo confirma el sistema.
            cut.closing = perf_counter()
            notify("closing")
        closed = live.closed(stream, notify)
        if cut:
            cut.shut(pos, stream, closed)
    if closed:
        notify("analysis")
    if pos != len(played) and not (cut and cut.attended):
        line.fault = line.fault or STOPPED
    return closed


def timeline(played, rate, model):
    """Segundos de la toma donde Serena empieza y termina, y hasta dónde se evalúa. Solo mira lo que se va a entregar."""
    wrong = TrialError("La voz de Serena no se preparó bien. Cierra la práctica y vuelve a abrirla.")
    if len(played) < rate or not np.isfinite(played).all():
        raise wrong  # Antes de remuestrear, que falla sin avisar bien con una señal vacía.
    sent = eco._high(eco._resample(played, rate))
    try:
        first, last = eco._spoken(sent)
        begin, start, stop = eco.span(sent, model, len(sent))
    except (IndexError, ValueError):  # En silencio no hay dónde empezar.
        raise wrong from None
    if stop - start < WINDOW * inc.FRAME:
        raise wrong
    return first / RATE, last / RATE, stop / RATE


# Diagnóstico del nivel

def _gain(match):
    """Factor del eco frente al previsto y su margen de dos errores típicos, por mínimos cuadrados. None sin eco."""
    heard, power = match.T
    total = power.sum()
    gain = heard.sum() / total if total > 0 else 0.
    if gain <= 0:
        return None
    error = 2 * np.sqrt(np.square(heard - gain * power).sum()) / total
    return 20 * np.log10(gain), 20 * np.log10(1 + error / gain)


def level(match, began, until):
    """Nivel del eco antes de until. Un segundo distinto del resto queda en change. None con menos de medio segundo."""
    match = np.array(match[:max(0, int((until - began) * FPS + 1e-6))]).reshape(-1, 2)
    whole = _gain(match) if len(match) >= FPS // 2 else None
    if whole is None:
        return None
    parts = [_gain(match[i:i + FPS]) for i in range(0, len(match) - FPS // 2 + 1, FPS)] if len(match) >= 2 * FPS else []
    db, error = max((p for p in parts if p), key=lambda p: abs(p[0] - whole[0]), default=whole)
    return Level(*whole, len(match) / FPS, db - whole[0], error)


# Una toma

@contextmanager
def unswept():
    """Sin limpiezas de memoria de Python. Una completa tarda de 13 a 33 ms y detiene todos los hilos. Un bloque dura 20."""
    before = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if before:
            gc.enable()


def measure(voice, step, chosen, prepared, marks, cancel, notify):
    """Las dos preparaciones son las de la 18A.3. Las demás observan en vivo sin recalcular nada."""
    with unswept():
        if step < 2:
            return lab.measure(voice, step, chosen, prepared, marks, cancel, notify, confirm=True)
        return _observe(voice, step, chosen, prepared, marks, cancel, notify)


def _observe(voice, step, chosen, prepared, marks, cancel, notify):
    if cancel.is_set():
        raise InterruptedError
    import sounddevice as sd

    fitted, reference = prepared
    played, rate, channels, device = eco.located(sd, voice.clips[phrase(step)], voice.hz, chosen)
    if rate != fitted.rate:
        raise TrialError("Cambió la configuración de audio desde la calibración. Reinicia la serie.")
    onset, last, stop = timeline(played, rate, fitted.model)
    due = {cue: round((onset + at) * FPS) for cue, at in cues(step).items()}
    line, routes = Line(rate // FPS), []
    try:
        for name, align in ROUTES.items():
            detector = Watched(fitted.model, reference.rest, rate, inc.Silero(voice.vad), align=align, stop=stop)
            routes.append(Route(name, detector, line, played, cancel, notify))
        for route in routes:
            route.thread.start()
        closed = play(sd, played, rate, channels, device, line, due, marks, cancel, notify)
        line.ended = True
        for route in routes:
            route.thread.join()
        # Un aviso del final puede estar aún sin pintar.
        limit = monotonic() + .3
        while any(r.emitted and r.name not in marks.lit for r in routes) and monotonic() < limit and not cancel.is_set():
            sleep(POLL)
        if cancel.is_set():
            raise InterruptedError
        heard = {r.name: r.result(marks.lit.get(r.name)) for r in routes}
        late = any(cue not in marks.seen or marks.seen[cue] - due[cue] > lab.LATE * FPS for cue in due)
        seen = {cue: frame / FPS for cue, frame in marks.seen.items()}
        fault = UNCLOSED if not closed else LATE_CUE if late else None
        _repeatable(heard, fault)
        source = next((r for r in routes if r.detector.match), None)
        echo = source and level(source.detector.match, heard[source.name].began, min([stop, *seen.values()]))
        return Take(onset, last, seen, heard, echo, fault)
    finally:
        line.ended = True
        for route in routes:
            if route.thread.ident is not None:
                route.thread.join()
            route.detector.close()
        line.blocks.fill(0)


def _repeatable(heard, fault):
    """Descarta la toma si el audio falló y nadie había decidido. Una primera decisión se conserva con su fallo."""
    if any(h.at is not None for h in heard.values()):
        return
    problems = [h.problem for h in heard.values()]
    if all(p in CAPTURE for p in problems):
        raise TrialError(CAPTURE[problems[0]])
    if fault:
        raise TrialError(CAPTURE[fault])


# Puntuación. El escenario y las señales solo se usan aquí, con las decisiones ya tomadas.

def outcome(step, take, name):
    route = take.routes[name]
    if route.at is None and (route.problem or take.fault):
        return UNKNOWN
    kind = lab.classify(STEPS[step], route.at, take.seen)
    return TARDY if kind == HIT and route.emitted > take.last else kind


def valid(take):
    return take.fault is None and all(r.problem is None for r in take.routes.values())


def tally(takes, name):
    """{escenario: Counter} de las diez tomas principales."""
    total = {s: Counter() for s in ROUNDS[0]}
    for step, take in enumerate(takes[:len(MAIN)], 2):
        total[STEPS[step]][outcome(step, take, name)] += 1
    return total


def ready(takes, name):
    """6/6 y 0/4, con las diez tomas principales completas para ese detector y sin fallos."""
    main = takes[:len(MAIN)]
    return (len(main) == len(MAIN) and all(t.fault is None and t.routes[name].problem is None for t in main)
            and all(outcome(i, t, name) == (HIT if STEPS[i] in SPOKEN else CLEAN) for i, t in enumerate(main, 2)))


# Resumen

def _ms(values):
    values = [1000 * v for v in values]
    return f"{np.median(values):.0f} ms (máximo {max(values):.0f})" if values else "sin datos"


def _signed(value):
    return f"{value if abs(value) >= .05 else 0.:+.1f}"


def _up(value):
    """Un margen nunca se redondea a la baja."""
    return f"{max(0., np.ceil(10 * value - 1e-6)) / 10:.1f}"


def _result(step, take, name):
    """Un resultado sin suponer su causa."""
    route, kind = take.routes[name], outcome(step, take, name)
    if kind == UNKNOWN:
        return f"{kind}, {route.problem or take.fault}"
    if route.at is None:
        return kind
    spoke, text = take.seen.get(SPEAK), f"{kind} a {route.at - take.onset:.2f} s"
    if spoke is not None:
        text += f" ({abs(route.at - spoke):.2f} {'tras' if route.at > spoke else 'antes de'} HABLA)"
    after = route.problem or take.fault
    return text + (f", y después {after}" if after else "")


def _problems(history):
    """Fallos de cada toma, sin decir si hubo detección."""
    lines = []
    for i, take in enumerate(history[2:], 2):
        found = [f"{name}, {r.problem}" for name, r in take.routes.items() if r.problem] + ([take.fault] if take.fault else [])
        if found:
            lines.append(f"· Toma {i + 1}, {lab._low(STEPS[i])}: {'; '.join(found)}")
    return lines


def _pace(takes, name):
    routes = [t.routes[name] for t in takes if t.routes[name].lag]
    if not routes:
        return f"· {name}: sin datos"
    ended = [r for r in routes if r.problem is None]
    full = sum(r.expected > 0 and r.frames == r.expected for r in routes)
    began = [r.began - t.onset for t in takes for r in [t.routes[name]] if r.began is not None]
    return (f"· {name}: atraso mediano {1000 * np.median([r.lag[0] for r in routes]):.0f} ms, máximo "
            f"{1000 * max(r.lag[1] for r in routes):.0f}. Cola máxima {max(r.queue for r in routes)} de {SLOTS} bloques. "
            f"Al día al final en {sum(r.settled for r in ended)} de {len(ended)} terminadas. Frase evaluada completa en "
            f"{full}/{len(takes)}, {sum(r.frames for r in routes)} tramas"
            + (f". Escucha desde {max(began):.2f} s de la voz de Serena como tarde" if began else ""))


def _levels(takes):
    lines = [f"· Toma {i + 1}, {lab._low(STEPS[i])}: {_signed(t.level.db)} dB (±{_up(t.level.error)}). El segundo más distinto se "
             f"aparta {_signed(t.level.change)} dB (±{_up(t.level.change_error)})"
             for i, t in enumerate(takes, 2) if STEPS[i] == ALONE and t.level]
    others = [t.level for i, t in enumerate(takes, 2) if STEPS[i] != ALONE and t.level]
    if others:
        lines.append(f"· Antes de la primera señal, en otras {len(others)}: de {_signed(min(v.db for v in others))} a "
                     f"{_signed(max(v.db for v in others))} dB, con márgenes de hasta ±{_up(max(v.error for v in others))}")
    return ["Nivel del eco de Serena frente a la calibración, solo diagnóstico:", *lines,
            "  Un cambio no dice si fue el micrófono, las bocinas o la posición."] if lines else []


def _verdict(takes):
    if len(takes) < len(STEPS) - 2:
        return "Serie incompleta. Sin decisión."
    lines = []
    for name in ROUTES:
        total = tally(takes, name)
        every = sum(total.values(), Counter())
        text = (f"{name}: {'cumple' if ready(takes, name) else 'no cumple'} el objetivo exploratorio de {HITS}/{HITS} con voz y "
                f"0/{CLEANS} falsos cortes")
        broken = sum(t.fault is not None or t.routes[name].problem is not None for t in takes[:len(MAIN)])
        if broken:
            text += f". {broken} de {len(MAIN)} tomas tuvieron un fallo y no valen para cumplirlo"
        lines.append(text + (f". Avisos tardíos: {every[TARDY]}" if every[TARDY] else "") + ".")
    return "\n".join(lines)


def summary(history, discarded=None, failures=(), redone=(), unclosed=False):
    """Sin audio, nombres de equipos, rutas ni textos. Con la serie a medias no incluye ningún resultado."""
    takes, done = history[2:], len(history) == len(STEPS)
    lines = ["Alfred · Práctica 18A.5 · Observación en vivo, Serena siempre termina"]
    if history:
        c = history[0].calibration
        text = f"Preparación (no cuenta): Serena {c.original - c.background:.1f} dB sobre el fondo"
        if len(history) > 1:
            text += f", la resta quita {history[1].drop:.1f} dB"
        lines.append(text)
    if not done:
        lines.append(f"Copia parcial, {len(history)} de {len(STEPS)} tomas. Los resultados aparecen al terminar.")
    else:
        lines.append(f"Principal, {len(MAIN)} tomas. Aciertos con voz y falsos cortes en controles, sobre {len(ROUNDS)}:")
        for name in ROUTES:
            total = tally(takes, name)
            every = sum(total.values(), Counter())
            parts = [f"{lab._low(s)} {total[s][HIT]}/{len(ROUNDS)}" for s in SPOKEN]
            parts += [f"{lab._low(s)} {total[s][FALSE]}/{len(ROUNDS)} falsos" for s in CONTROLS]
            extra = [f"{n} {every[k]}" for k, n in ((EARLY, "prematuras"), (TYPING, "por teclado previo"), (UNSURE, "ambiguas"),
                                                    (TARDY, "tardías"), (MISSED, "omisiones"), (UNKNOWN, "no evaluables"))
                     if every[k]]
            lines.append(f"· {name}{' (candidato)' if name == CANDIDATE else ''}: {', '.join(parts)}"
                         + (" · " + ", ".join(extra) if extra else ""))
        for title, steps in (("Cada toma. Los tiempos cuentan desde la voz de Serena:", range(2, 2 + len(MAIN))),
                             ("Hablar al principio, aparte del objetivo:", range(2 + len(MAIN), len(STEPS)))):
            lines.append(title)
            lines += [f"{i + 1} · {STEPS[i]} · " + " · ".join(f"{n}: {_result(i, takes[i - 2], n)}" for n in ROUTES) for i in steps]
        lines += lab._shown(takes[:len(MAIN)])
        lines.append("Del sonido decisivo al aviso en pantalla, medianas:")
        for name in ROUTES:
            found = [t.routes[name] for t in takes if t.routes[name].at is not None]
            drawn = [r for r in found if r.shown is not None]
            lines.append(f"· {name}, {len(found)} avisos: muestras listas a {_ms([r.ready - r.at for r in found])}, emitido a "
                         f"{_ms([r.emitted - r.at for r in found])}, pintado a {_ms([r.shown - r.at for r in drawn])}"
                         + (f". {len(found) - len(drawn)} sin pintar" if len(drawn) < len(found) else ""))
    if takes:
        lines += ["Ritmo de cada detector:", *(_pace(takes, name) for name in ROUTES)]
    problems = _problems(history)
    if problems:
        lines += ["Fallos anotados, antes o después de una posible detección:", *problems]
    if done:
        lines += _levels(takes)
    counts = discarded or {}
    lines.append(f"Tomas descartadas: {counts.get('repetidas', 0)} repetidas, {counts.get('canceladas', 0)} canceladas, "
                 f"{counts.get('fallidas', 0)} fallidas")
    lines += [f"· Repetida la {i + 1}, {lab._low(STEPS[i])}" + (f": había dado {text}" if done else "") for i, text in redone]
    lines += [f"· Fallida la {i + 1}: {text}" for i, text in failures]
    if unclosed:
        lines.append("El sistema no confirmó el cierre del micrófono en la última toma iniciada. No se abrió otra después.")
    lines.append(_verdict(takes))
    if done:
        lines.append("El tiempo desde HABLA incluye tu reacción. Los avisos se cuentan desde que el bloque llega al programa: "
                     "no incluyen el retardo del equipo ni el refresco de la pantalla. Detectar actividad no dice quién habla. "
                     "Con teclado y voz, el teclado también pudo causarla.")
    return "\n".join(lines)
