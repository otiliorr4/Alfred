"""Práctica 18B.1. El detector de 300 ms de la 18A.5 calla de verdad a Serena, una vez por toma.

Quien decide es el hilo del detector, que solo conoce los bloques ya captados y cuándo acaba la frase. Al decidir
despierta al hilo de audio sin pasar por la ventana. La función de audio deja de entregar voz y el hilo de audio cierra
el flujo, porque solo al cerrarlo se descarta lo que el equipo tenía en cola.
"""
from dataclasses import dataclass
from threading import Event
from time import perf_counter

import numpy as np

from . import cortes, eco, incremental as inc, intervencion as lab, observacion as obs
from .capture import FPS
from .cortes import TrialError
from .intervencion import (ALONE, CALIBRATION, CLEAN, EARLY, FALSE, HIT, KEYS, MISSED, MIXED, REFERENCE, SOFT, TYPING, UNKNOWN,
                           UNSURE, VOICE, WINDOW)
from .observacion import LATER, START

MAIN = ALONE, VOICE, KEYS, SOFT, ALONE, MIXED
STEPS = (CALIBRATION, REFERENCE, *MAIN, START, LATER)
HITS, CLEANS = (sum(s in group for s in MAIN) for group in (lab.SPOKEN, lab.CONTROLS))
DETECTOR = "Detector"
ALIGN = obs.ROUTES[obs.CANDIDATE]

LATE = "detección tardía"  # Ya no quedaba voz que callar.
NAMES = {HIT: "corte útil", LATE: "detección tardía, sin nada que cortar", EARLY: "falso corte antes de HABLA",
         TYPING: "falso corte durante el teclado previo", UNSURE: "corte ambiguo, en el límite de HABLA",
         MISSED: "omisión, Serena terminó", CLEAN: "sin corte, Serena terminó", FALSE: "falso corte"}
FLAWED = "corte con un fallo"  # Se cortó tras HABLA, pero la toma no vale.
# Lo que oyó la persona. Se anota aparte y no cambia lo registrado.
SMOOTH, SLOW, CLICK, TRAIL, WHOLE, DOUBT = FELT = ("Corte limpio", "Corte tardío", "Con chasquido", "Con restos de voz",
                                                   "Siguió hasta el final", "Tengo dudas")


@dataclass(frozen=True)
class Stop:
    """Una petición atendida. given se mide por muestras. Lo demás, en segundos de reloj desde la petición."""
    given: float  # Segundos de la toma ya entregados a la salida.
    attended: float  # Desde aquí no se entrega más voz.
    closed: float | None  # Cierre confirmado del flujo.
    latency: float | None  # Cola de salida que anuncia el controlador. Se descarta al cerrar.


@dataclass(frozen=True)
class Take:
    onset: float  # Serena empieza y terminaría de sonar, en la salida.
    last: float
    seen: dict
    heard: obs.Heard
    stop: Stop | None = None
    level: obs.Level | None = None
    fault: str | None = None

    @property
    def cut(self):
        """Si la petición dejó voz sin entregar."""
        return self.stop is not None and self.stop.given < self.last


class Voice(obs.Voice):
    def seconds(self, step):
        return eco.PRE + len(self.clips[phrase(step)]) / self.hz + eco.TAIL


def phrase(step):
    """Una frase para cada tres tomas principales y otra para las dos tempranas."""
    return tuple(lab.PHRASES)[step if step < 2 else 2 + (step - 2) // 3]


def prepare(cancel):
    return Voice(**vars(lab.prepare(cancel)))


def load(cancel):
    return prepare(cancel), cortes.scan(cancel)


# El corte

class Cut:
    """La petición de callar a Serena en una sola toma. Se hace una vez y no se retira.

    La escribe el detector y la atienden la función de audio y el hilo que cierra el flujo. Nadie espera a nadie.
    """
    stays = 0  # Segundos que el micrófono puede seguir abierto después. Aquí se cierra con la voz.

    def __init__(self):
        self.wake = Event()  # Despierta al hilo que cierra el flujo.
        self.over = False  # El flujo terminó antes de cualquier petición.
        self.asked = self.attended = self.pos = self.closed = self.latency = None

    def request(self):
        if self.asked is None and not self.over:
            self.asked = perf_counter()
            self.wake.set()

    def attend(self, pos):
        """Lo llaman la función de audio y quien cierra. pos son las muestras ya entregadas."""
        if self.asked is None or self.over:
            return False
        if self.attended is None:
            self.pos, self.attended = pos, perf_counter()
        return True

    def shuts(self):
        """Si, una vez pedido el silencio, la función de audio ya no debe aceptar nada más."""
        return True

    def left(self):
        """Segundos que aún puede durar la captura tras la petición."""
        return float("inf")

    def finish(self):
        """El flujo terminó. Sin petición previa, fue el fin de la frase o una avería."""
        self.over = self.asked is None
        self.wake.set()

    def shut(self, pos, stream, confirmed):
        """El flujo ya no puede sonar, si el sistema lo confirma."""
        self.attend(pos)
        self.closed = perf_counter() if confirmed else None
        try:
            self.latency = float(stream.latency[1])
        except Exception:
            pass  # Solo es un dato del informe.

    def result(self, rate):
        if self.attended is None:
            return None
        return Stop(self.pos / rate, self.attended - self.asked, self.closed and self.closed - self.asked, self.latency)


class Cutter(obs.Route):
    """La ruta de la 18A.5, que al decidir pide el corte y termina."""
    def __init__(self, cut, *args):
        super().__init__(*args)
        self.cut = cut

    def decided(self):
        self.cut.request()  # Antes que el aviso a la pantalla.
        super().decided()
        return True


# Una toma

def measure(voice, step, chosen, prepared, marks, cancel, notify):
    """Las dos preparaciones son las de la 18A.3 y nunca cortan."""
    with obs.unswept():
        if step < 2:
            return lab.measure(voice, step, chosen, prepared, marks, cancel, notify, confirm=True)
        return _talk(voice, step, chosen, prepared, marks, cancel, notify)


def _talk(voice, step, chosen, prepared, marks, cancel, notify):
    if cancel.is_set():
        raise InterruptedError
    import sounddevice as sd

    fitted, reference = prepared
    played, rate, channels, device = eco.located(sd, voice.clips[phrase(step)], voice.hz, chosen)
    if rate != fitted.rate:
        raise TrialError("Cambió la configuración de audio desde la calibración. Reinicia la serie.")
    onset, last, stop = obs.timeline(played, rate, fitted.model)
    due = {cue: round((onset + at) * FPS) for cue, at in obs.signals(STEPS[step]).items()}
    cut, line = Cut(), obs.Line(rate // FPS)
    detector = obs.Watched(fitted.model, reference.rest, rate, inc.Silero(voice.vad), align=ALIGN, stop=stop)
    route = Cutter(cut, DETECTOR, detector, line, played, cancel, notify)
    try:
        route.thread.start()
        closed = obs.play(sd, played, rate, channels, device, line, due, marks, cancel, notify, cut)
        line.ended = True
        route.thread.join()
        if cancel.is_set():
            raise InterruptedError
        heard, done = route.result(None), cut.result(rate)
        seen = {cue: frame / FPS for cue, frame in marks.seen.items()}
        reached = (done.given if done else len(played) / rate) - lab.LATE
        # Una señal que aún podía mostrarse a tiempo cuando se cortó no falta.
        late = any(at / FPS < reached if cue not in seen else seen[cue] - at / FPS > lab.LATE for cue, at in due.items())
        fault = (obs.UNCLOSED if not closed else line.fault if heard.at is not None and line.fault else
                 obs.LATE_CUE if late else None)
        obs._repeatable({DETECTOR: heard}, fault)
        until = min([stop, *seen.values()] + ([heard.at - WINDOW / FPS] if heard.at is not None else []))
        level = None if heard.began is None else obs.level(detector.match, heard.began, until)
        return Take(onset, last, seen, heard, done, level, fault)
    finally:
        line.ended = True
        if route.thread.ident is not None:
            route.thread.join()
        detector.close()
        line.blocks.fill(0)


# Puntuación. El escenario y las señales solo se usan aquí, con el corte ya hecho.

def outcome(step, take, steps=STEPS):
    at = take.heard.at
    if at is None and (take.heard.problem or take.fault):
        return UNKNOWN
    kind = lab.classify(steps[step], at, take.seen)
    return LATE if kind == HIT and not take.cut else kind


def valid(take):
    return take.fault is None and take.heard.problem is None


def ready(takes):
    """3/3 y 0/3, con las seis tomas principales sin fallos."""
    main = takes[:len(MAIN)]
    return len(main) == len(MAIN) and all(
        valid(t) and outcome(i, t) == (HIT if STEPS[i] in lab.SPOKEN else CLEAN) for i, t in enumerate(main, 2))


# Resumen

def told(step, take, steps=STEPS):
    """Lo que registró el programa, sin suponer la causa."""
    kind, h, spoke = outcome(step, take, steps), take.heard, take.seen.get(lab.SPEAK)
    if kind == UNKNOWN:
        return f"{kind}, {h.problem or take.fault}. Serena terminó" if not take.fault else f"{kind}, {take.fault}"
    if h.at is None:
        return NAMES[kind]
    text = f"{FLAWED if kind == HIT and not valid(take) else NAMES[kind]} · detección a {h.at - take.onset:.2f} s"
    if spoke is not None:
        text += f" ({abs(h.at - spoke):.2f} {'tras' if h.at > spoke else 'antes de'} HABLA)"
    if take.cut:
        text += f" · quedaban {take.last - take.stop.given:.1f} s de voz"
    elif kind != LATE:
        text += " · sin efecto, la voz ya se había entregado"
    return text + (f" · y además {take.fault}" if take.fault else "")


def disagree(take, felt):
    """Lo oído contradice lo registrado. No dice cuál de los dos falla."""
    return felt not in (None, DOUBT) and take.cut == (felt == WHOLE)


def _times(takes):
    cuts = [t for t in takes if t.cut]
    if not cuts:
        return []
    ended = [t.stop.closed for t in cuts if t.stop.closed is not None]
    lines = [f"Tiempos de los {len(cuts)} cortes, medianas:",
             f"· Del final del sonido que decide a pedir el corte: {obs._ms([t.heard.emitted - t.heard.at for t in cuts])}. "
             "Suma muestras y reloj",
             f"· De pedirlo a no entregar más voz: {obs._ms([t.stop.attended for t in cuts])}. Reloj",
             f"· De pedirlo a confirmar el cierre: {obs._ms(ended)}. Reloj"]
    queue = [t.stop.latency for t in cuts if t.stop.latency is not None]
    if queue:
        lines.append(f"· Cola de salida que anuncia el equipo: {obs._ms(queue)}. Se descarta al cerrar, no se suma")
    return lines + ["  Nada de esto mide cuándo se callan las bocinas. Para eso está lo que oíste."]


def _pace(takes):
    lags = [t.heard.lag for t in takes if t.heard.lag]
    if not lags:
        return []
    began = [t.heard.began - t.onset for t in takes if t.heard.began is not None]
    return [f"Ritmo del detector: atraso mediano {1000 * np.median([x[0] for x in lags]):.0f} ms, máximo "
            f"{1000 * max(x[1] for x in lags):.0f}. Cola máxima {max(t.heard.queue for t in takes)} de {obs.SLOTS} bloques"
            + (f". Escucha desde {max(began):.2f} s de la voz de Serena como tarde" if began else "")]


def _levels(takes):
    found = [t.level for t in takes if t.level]
    if not found:
        return []
    return [f"Nivel del eco frente a la calibración, solo diagnóstico, en {len(found)} tomas: de "
            f"{obs._signed(min(v.db for v in found))} a {obs._signed(max(v.db for v in found))} dB (±"
            f"{obs._up(max(v.error for v in found))})"]


def _head(takes):
    """El recuento principal. Solo cuenta como útil un corte de una toma sin fallos, igual que ready."""
    main = [(s, t, outcome(i, t)) for i, (s, t) in enumerate(zip(MAIN, takes), 2)]
    cuts = [valid(t) for _, t, kind in main if kind == HIT]
    flawed, blind = cuts.count(False), sum(kind == UNKNOWN for *_, kind in main)
    text = (f"Principal, {len(MAIN)} tomas: {sum(cuts)}/{HITS} cortes útiles con voz, "
            f"{sum(kind == FALSE for *_, kind in main)}/{CLEANS} falsos cortes en controles")
    if flawed:
        text += f" · {flawed} {'corte' if flawed == 1 else 'cortes'} con un fallo, que no {'cuenta' if flawed == 1 else 'cuentan'}"
    return text + (f" · {blind} no {'evaluable' if blind == 1 else 'evaluables'}" if blind else "")


def _verdict(takes, done):
    if not done:
        return "Serie incompleta. Sin decisión."
    broken = sum(not valid(t) for t in takes[:len(MAIN)])
    return (f"{'Cumple' if ready(takes) else 'No cumple'} el objetivo exploratorio de {HITS}/{HITS} cortes útiles con voz y "
            f"0/{CLEANS} falsos." + (f" {broken} de {len(MAIN)} tomas {'tuvo un fallo y no vale' if broken == 1 else 'tuvieron un fallo y no valen'} "
                                     "para cumplirlo." if broken else ""))


def summary(history, felt=None, discarded=None, failures=(), redone=(), unclosed=False, pending=False):
    """Sin audio, nombres de equipos, rutas ni textos. Con la serie a medias no incluye ningún resultado.

    pending es que falta decir cómo sonó la última toma. Hasta entonces la serie sigue a medias."""
    takes, felt, done = history[2:], felt or {}, len(history) == len(STEPS) and not pending
    lines = ["Alfred · Práctica 18B.1 · Serena se calla al detectar voz"]
    if history:
        c = history[0].calibration
        text = f"Preparación (no cuenta): Serena {c.original - c.background:.1f} dB sobre el fondo"
        lines.append(text + (f", la resta quita {history[1].drop:.1f} dB" if len(history) > 1 else ""))
    if not done:
        lines.append(f"Copia parcial, {len(history)} de {len(STEPS)} tomas. Los resultados aparecen al terminar."
                     if len(history) < len(STEPS) else
                     f"Copia parcial, {len(history)} de {len(STEPS)} tomas: falta decir cómo sonó la última. Después aparecen los "
                     "resultados.")
    else:
        lines.append(_head(takes))
        for title, steps in (("Cada toma. Los tiempos cuentan desde la voz de Serena:", range(2, 2 + len(MAIN))),
                             ("Hablar al principio, aparte del objetivo:", range(2 + len(MAIN), len(STEPS)))):
            lines.append(title)
            for i in steps:
                lines += [f"{i + 1} · {STEPS[i]} · {told(i, takes[i - 2])}", f"   Oíste: {felt.get(i, 'sin respuesta').lower()}"]
        odd = [str(i + 1) for i, t in enumerate(takes, 2) if disagree(t, felt.get(i))]
        if odd:
            lines.append(f"Lo oído y lo registrado no coinciden en: {', '.join(odd)}")
        lines += [*_times(takes), *lab._shown(takes[:len(MAIN)])]
    lines += _pace(takes)
    lines += [f"· Toma {i + 1}, {lab._low(STEPS[i])}, con un fallo: {t.fault or t.heard.problem}"
              for i, t in enumerate(takes, 2) if not valid(t)]
    if done:
        lines += _levels(takes)
    counts = discarded or {}
    lines.append(f"Tomas descartadas: {counts.get('repetidas', 0)} repetidas, {counts.get('canceladas', 0)} canceladas, "
                 f"{counts.get('fallidas', 0)} fallidas")
    lines += [f"· Repetida la {i + 1}, {lab._low(STEPS[i])}" + (f": había dado {text}" if done else "") for i, text in redone]
    lines += [f"· Fallida la {i + 1}: {text}" for i, text in failures]
    if unclosed:
        lines.append("El sistema no confirmó el cierre del micrófono en la última toma iniciada. No se abrió otra después.")
    lines.append(_verdict(takes, done))
    if done:
        lines.append("El tiempo desde HABLA incluye tu reacción. Detectar actividad no dice quién habla. Con teclado y voz, el "
                     "teclado también pudo causar el corte.")
    return "\n".join(lines)
