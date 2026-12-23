"""Práctica 18A.3. Cuatro formas de decidir si alguien habla mientras suena Serena, sobre las mismas muestras.

La toma 1 ajusta la resta del eco. La 2 fija el nivel de Serena sola, antes y después de restar. Las otras quince
no recalculan nada. Las decisiones se toman con el micrófono ya cerrado y ninguna detiene a Serena.
"""
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from . import cortes, eco, filtro_voz
from . import interrupcion as live
from .capture import FPS, MODEL_RATE as RATE
from .cortes import TrialError

# El orden importa: la semilla de cada frase es su posición. La de referencia es la de mayor nivel sostenido.
PHRASES = {
    "calibración": "El tren de la costa sale temprano y cruza varios pueblos pequeños antes de llegar a la estación "
                   "donde vive mi hermana mayor.",
    "referencia": "En el mercado del barrio venden naranjas dulces, pan recién hecho y flores amarillas que duran toda "
                  "la semana en un jarrón.",
    "ronda 1": "Esta tarde voy a ordenar los libros del estante mientras la lluvia golpea suavemente las ventanas y el "
               "café se enfría en la mesa.",
    "ronda 2": "Mañana llevaré el paraguas azul a la oficina porque el cielo gris anuncia lluvia fuerte, viento frío y "
               "bastante tráfico en el centro.",
    "ronda 3": "Los sábados por la mañana salimos a caminar junto al río, saludamos a los vecinos y regresamos a casa "
               "antes del almuerzo.",
}
CALIBRATION, REFERENCE = "Calibración", "Referencia"
ALONE, VOICE, SOFT, KEYS, MIXED = "Serena sola", "Voz normal", "Voz suave", "Teclado", "Teclado y voz"
SPOKEN, CONTROLS = (VOICE, SOFT, MIXED), (ALONE, KEYS)
# Ninguna pareja de escenarios seguidos se repite y ninguno ocupa dos veces el mismo lugar de la ronda.
ROUNDS = ((ALONE, VOICE, KEYS, SOFT, MIXED), (KEYS, MIXED, VOICE, ALONE, SOFT), (MIXED, SOFT, ALONE, KEYS, VOICE))
STEPS = (CALIBRATION, REFERENCE, *(s for r in ROUNDS for s in r))
TRIALS = len(ROUNDS)

TYPE, SPEAK = "keys", "speak"
CUES = {VOICE: (SPEAK,), SOFT: (SPEAK,), KEYS: (TYPE,), MIXED: (TYPE, SPEAK)}
WHEN = {TYPE: 2., SPEAK: 4.}  # Segundos desde que empieza la voz de Serena.
SAFE = .1  # Separación mínima entre el final de la alineación y la primera señal.
LATE = .3  # Retraso máximo de la pantalla. Con más, la toma no vale.
AFTER = 3.  # Voz de Serena que debe quedar tras la señal de hablar.

WINDOW = 8  # Tramas de 20 ms de cada decisión de nivel.
MARGIN = .1  # Lo que suena antes no puede ser una respuesta a la pantalla. Cubre además el retardo de la entrada.
PREFIXES = .1, .3, .5, 1.5
FROZEN, LOST = .005, .02  # Segundos de muestras idénticas que cuentan como pérdida y total que invalida la toma.

MIC, REST = "mic", "rest"
# Método: ruta y si exige además a Silero. El candidato se eligió antes de medir.
METHODS = {"Micrófono, 6/8": (MIC, False), "Micrófono, 6/8 y Silero": (MIC, True),
           "Residuo, 6/8": (REST, False), "Residuo, 6/8 y Silero": (REST, True)}
CANDIDATE = "Residuo, 6/8 y Silero"

HIT, EARLY, TYPING, UNSURE, MISSED = "acierto", "prematura", "durante el teclado previo", "ambigua", "omisión"
CLEAN, FALSE, UNKNOWN = "sin corte", "falso corte", "no evaluable"


@dataclass(frozen=True)
class Route:
    """Una entrada al detector. Tiempos en segundos desde el inicio de la salida, al final de la ventana que decide."""
    background: float
    sustained: float
    threshold: float
    level: float | None  # Primer cruce de 6/8.
    combined: float | None  # Primera decisión con Silero.
    vad: bool = True  # Falso si Silero no respondió. Sin él, combined no significa nada.


@dataclass(frozen=True)
class Take:
    onset: float  # Inicio de la voz de Serena en la salida.
    seen: dict  # Cuándo se mostró cada señal.
    mic: Route
    rest: Route | None  # None si no hubo alineación.
    lags: tuple  # Desfase en ms con cada prefijo, o None.
    drops: tuple | None  # Reducción en dB con cada prefijo sobre el mismo tramo.


@dataclass(frozen=True)
class Reference:
    """Los niveles sostenidos de Serena sola fijan los umbrales de las quince evaluaciones."""
    mic: float
    rest: float
    drop: float


@dataclass(frozen=True)
class Fitted:
    calibration: eco.Calibration
    rate: int

    @property
    def model(self):
        return self.calibration.model


@dataclass(frozen=True)
class Voice(eco.Voice):
    starts: dict = field(default_factory=dict)  # Segundos de cada clip hasta su voz.

    def seconds(self, step):
        name = phrase(step)
        return eco.PRE + len(self.clips[name]) / self.hz + eco.TAIL


def phrase(step):
    return tuple(PHRASES)[step if step < 2 else 2 + (step - 2) // len(ROUNDS[0])]


def prepare(cancel):
    clips, hz, vad = eco.render(PHRASES, 7, 10, cancel)
    if vad is None:
        raise TrialError("Falta el detector local de voz, Silero. Sin él no se puede evaluar el método principal, así "
                         "que no conviene empezar la serie. Revisa la instalación y vuelve a cargar.")
    starts = {}
    for name, clip in clips.items():
        first, last = eco._spoken(eco._high(eco._resample(clip, hz)))
        if last - first < (WHEN[SPEAK] + AFTER) * RATE:
            raise ValueError("Queda poca voz tras la señal de hablar.")
        starts[name] = first / RATE
    return Voice(clips, hz, vad, starts)


def load(cancel):
    return prepare(cancel), cortes.scan(cancel)


# Señales de pantalla

class Marks:
    """Cuándo se vio cada señal, en tramas de la toma. El detector no lo recibe."""
    def __init__(self):
        self.frame = 0
        self.seen = {}

    def show(self, cue):
        """Lo llama la ventana después de pintar la señal."""
        self.seen.setdefault(cue, self.frame)


class Clock(live.Detector):
    """Cuenta tramas y avisa a la pantalla. No decide nada."""
    def __init__(self, due, marks):
        super().__init__(None)
        self.due, self.marks = due, marks

    @property
    def phase(self):
        reached = [cue for cue, frame in self.due.items() if self.frames >= frame]
        return reached[-1] if reached else "playing" if self.frames else "background"

    def frame(self, db):
        hit = super().frame(db)
        self.marks.frame = self.frames
        return hit


# Decisión. Solo recibe señal y parámetros: ni el escenario ni las señales de pantalla.

def threshold(background, reference):
    """La regla de la 13 y la 18A, igual para las dos rutas."""
    return max(-65., background + 10, reference + 3)


def sustained(x):
    """El nivel que alcanzan al menos seis de cada ocho tramas seguidas."""
    size = RATE // FPS
    power = np.mean(np.square(x[:len(x) // size * size].reshape(-1, size), dtype=np.float64), axis=1)
    levels = 10 * np.log10(np.maximum(power, 1e-12))
    return np.sort(np.lib.stride_tricks.sliding_window_view(levels, WINDOW), axis=1)[:, 2]


def decide(x, start, background, reference, vad):
    """Recorre una sola vez el tramo común. start es la muestra de la toma donde empieza."""
    level, limit = sustained(x), threshold(background, reference)
    hits = np.concatenate([np.zeros(WINDOW - 1, bool), level >= limit])
    found = eco.scores(vad, x)
    combined = None if found is None else filtro_voz.first(hits, found >= filtro_voz.MIN_SCORE)

    def at(frame):
        return None if frame is None else start / RATE + frame / FPS

    crossed = int(np.argmax(hits)) + 1 if hits.any() else None
    return Route(background, float(level.max()), limit, at(crossed), at(combined), found is not None)


# Análisis

def lost(x, rate, spans):
    """Segundos sin señal dentro de spans, en la entrada sin convertir.

    Un micrófono que funciona tiene ruido y nunca repite el mismo valor durante milisegundos, tampoco con una voz
    suave o en una pausa. Restar el eco de una entrada perdida deja a Serena en negativo, y Silero la oye como voz.
    """
    same = np.concatenate([[False], x[1:] == x[:-1], [False]])
    edges = np.flatnonzero(same[1:] != same[:-1])
    first, last = edges[::2], edges[1::2] + 1
    long = last - first >= FROZEN * rate
    return sum(np.maximum(0, np.minimum(last[long], b * rate) - np.maximum(first[long], a * rate)).sum()
               for a, b in spans) / rate


def _intact(x, rate, begin, end):
    """Exige señal en el silencio que mide el fondo y en el tramo indicado. No conoce el escenario ni las señales."""
    if lost(x, rate, ((.1, eco.PRE - .05), (begin / RATE, end / RATE))) >= LOST:
        raise TrialError("Se perdió la señal del micrófono durante la toma. Comprueba el cable y que no esté "
                         "silenciado, y repite con F8.")


def analyse(raw, played, model, reference, vad, seen):
    """Con reference None devuelve la referencia. La alineación usa solo el inicio, antes de cualquier señal."""
    played, mic = eco._high(played), eco._high(raw)
    rest = None
    try:
        begin, start, end = eco.span(played, model, len(mic))
        dense = eco._dense(eco.predict(model, played))
        where = np.arange(start, end)
        shifts = []
        for seconds in PREFIXES:
            found = eco._lag(mic[begin:begin + round(seconds * RATE)], begin, dense)
            shifts.append(found and found[0])
        original = eco._level(mic[start:end])
        drops = []
        for shift in shifts:
            if rest is not None:
                rest.fill(0)
            rest = None if shift is None else mic[start:end] - eco._at(dense, where - shift)
            drops.append(None if rest is None else original - eco._level(rest))
        # rest queda con el último prefijo, el de 1.5 s, que es el único que usa el candidato.
        if reference is None:
            if rest is None:
                raise TrialError("No se reconoció a Serena al inicio de la toma y no se puede fijar el umbral. Repite "
                                 "en silencio. Si vuelve a pasar, reinicia la serie.")
            return Reference(float(sustained(raw[start:end]).max()), float(sustained(rest).max()), drops[-1])
        heard = decide(raw[start:end], start, eco._background(raw), reference.mic, vad)
        left = None if rest is None else decide(rest, start, eco._background(mic), reference.rest, vad)
        return Take(eco._spoken(played)[0] / RATE, {cue: frame / FPS for cue, frame in seen.items()}, heard, left,
                    tuple(None if s is None else s * 1000 / RATE for s in shifts), tuple(drops))
    finally:
        mic.fill(0)
        if rest is not None:
            rest.fill(0)


def measure(voice, step, chosen, prepared, marks, cancel, notify, confirm=False):
    """Una toma. prepared lleva la calibración y la referencia, según se van obteniendo. confirm es el de eco.capture."""
    name, cues = phrase(step), CUES.get(STEPS[step], ())
    due = {cue: round((eco.PRE + voice.starts[name] + WHEN[cue]) * FPS) for cue in cues}
    fitted, reference = (*prepared, None, None)[:2]
    try:
        with eco.capture(voice.clips[name], voice.hz, chosen, cancel, notify, Clock(due, marks),
                         confirm) as (heard, sent, rate, mic):
            if step and rate != fitted.rate:
                raise TrialError("Cambió la configuración de audio desde la calibración. Reinicia la serie.")
            played = eco._high(sent)
            if step == 0:
                # Aún no se conoce el retardo. Tras ajustar se comprueba el tramo completo.
                first, last = eco._spoken(played)
                _intact(mic, rate, first + round(eco.LATENCY * RATE), last)
                result = Fitted(eco.fit(heard, sent), rate)
                if result.model.delay + eco.LEAD + eco.PREFIX + eco.GUARD > (WHEN[TYPE] - SAFE) * RATE:
                    raise TrialError("El sonido tarda demasiado en llegar al micrófono y la alineación se mezclaría con "
                                     "las señales. Usa bocinas con cable y repite.")
            begin, _, end = eco.span(played, result.model if step == 0 else fitted.model, len(heard))
            _intact(mic, rate, begin, end)
            if step:
                if any(cue not in marks.seen or marks.seen[cue] - due[cue] > LATE * FPS for cue in cues):
                    raise TrialError("La pantalla mostró tarde la señal. Cierra otras aplicaciones y repite.")
                result = analyse(heard, sent, fitted.model, reference, voice.vad, marks.seen)
    except eco.Saturated:
        raise TrialError("El micrófono se saturó. Si fue un golpe, repite. Si no, baja el volumen y reinicia la "
                         "serie.") from None
    return result


# Puntuación. El escenario y las señales solo se usan aquí, con las decisiones ya tomadas.

def decision(take, method):
    """Instante de la primera decisión, o UNKNOWN si el método no pudo evaluarse."""
    name, filtered = METHODS[method]
    route = getattr(take, name)
    if route is None or filtered and not route.vad:
        return UNKNOWN
    return route.combined if filtered else route.level


def outcome(step, take, method):
    at = decision(take, method)
    return UNKNOWN if at == UNKNOWN else classify(STEPS[step], at, take.seen)


def classify(scenario, at, seen):
    """La categoría de una primera decisión, o de no haberla con at None. seen son las señales ya mostradas."""
    if scenario in CONTROLS:
        return CLEAN if at is None else FALSE
    if at is None:
        return MISSED
    spoke, typed = seen.get(SPEAK, np.inf), seen.get(TYPE)
    if at <= spoke:
        return EARLY if typed is None or at <= typed else TYPING
    # La ventana de nivel es la más larga de las que deciden, también con Silero.
    return UNSURE if at - WINDOW / FPS < spoke + MARGIN else HIT


def tally(takes, method):
    """{escenario: Counter de resultados}. takes son las evaluaciones, sin las dos preparaciones."""
    total = {s: Counter() for s in ROUNDS[0]}
    for step, take in enumerate(takes, 2):
        total[STEPS[step]][outcome(step, take, method)] += 1
    return total


def ready(takes, method):
    """9/9 y 0/6. Exige tres resultados correctos por escenario: con menos tomas evaluables nunca aprueba."""
    total = tally(takes, method)
    return all(total[s][HIT] == TRIALS for s in SPOKEN) and all(total[s][CLEAN] == TRIALS for s in CONTROLS)


def verdict(takes):
    if len(takes) < len(STEPS) - 2:
        return "Serie incompleta. Sin decisión."
    if ready(takes, CANDIDATE):
        text = "El candidato cumple la referencia piloto: 9/9 con voz y 0/6 en los controles."
    else:
        blind = sum(t[UNKNOWN] for t in tally(takes, CANDIDATE).values())
        text = "El candidato no cumple la referencia piloto (9/9 con voz y 0/6 en los controles)."
        if blind:
            text += f" {blind} de 15 tomas no se pudieron evaluar y no cuentan como correctas."
    others = [m for m in METHODS if m != CANDIDATE and ready(takes, m)]
    if others:
        text += f" También la cumple: {'; '.join(others)}." if ready(takes, CANDIDATE) else \
            f" Sí la cumple: {'; '.join(others)}. No sustituye al candidato, que se eligió antes de medir."
    return text


def _when(step, take, at):
    """Tiempo desde la voz de Serena y, si procede, desde la señal de hablar."""
    text = f"{at - take.onset:.2f} s"
    spoke = take.seen.get(SPEAK)
    return text if spoke is None else f"{text} ({abs(at - spoke):.2f} {'tras' if at > spoke else 'antes de'} HABLA)"


def _why(step, take, method):
    """Explica un resultado sin suponer su causa."""
    result = outcome(step, take, method)
    if result == UNKNOWN:
        return "no evaluable, " + ("sin alineación" if getattr(take, METHODS[method][0]) is None else "Silero no respondió")
    at = decision(take, method)
    if at is None:
        return result
    if STEPS[step] == KEYS:
        typed = take.seen[TYPE]
        result += (" antes de TECLEA" if at <= typed else
                   " en el límite de TECLEA" if at - WINDOW / FPS < typed + MARGIN else " tras TECLEA")
    return f"{result} a {_when(step, take, at)}"


def _detail(step, take):
    """Qué pasó con el candidato: nivel frente a umbral y, si Silero esperó, cuánto."""
    r = take.rest
    text = _why(step, take, CANDIDATE)
    if r is None:
        return text
    text += f" · sostenido {r.sustained:.1f}, umbral {r.threshold:.1f}"
    if r.level is None:
        text += " · no llegó al nivel"
    elif r.vad and r.level != r.combined:
        text += f" · 6/8 cruzó a {_when(step, take, r.level)}{', sin voz según Silero' if r.combined is None else ''}"
    return text


def _blind(take):
    """Por qué no se pudieron evaluar todos los métodos. None si se pudo. No revela ningún resultado."""
    if take.rest is None:
        return "sin alineación"
    return None if take.mic.vad and take.rest.vad else "Silero no respondió"


def _low(name):
    return name if name == ALONE else name.lower()


def _shown(takes):
    """Cuándo se vieron las señales, desde la voz de Serena."""
    texts = []
    for cue, name in ((TYPE, "TECLEA"), (SPEAK, "HABLA")):
        times = [t.seen[cue] - t.onset for t in takes if cue in t.seen]
        if times:
            texts.append(f"{name} de {min(times):.2f} a {max(times):.2f} s")
    return [f"Señales mostradas: {', '.join(texts)}. Precisión de una trama de 20 ms, sin contar el refresco de la "
            "pantalla."] if texts else []


def _prefixes(takes):
    lines = []
    for i, seconds in enumerate(PREFIXES[:-1]):
        found = [t for t in takes if t.lags[i] is not None]
        both = [abs(t.lags[i] - t.lags[-1]) for t in found if t.lags[-1] is not None]
        text = f"{seconds:.1f} s, {len(found)}/{len(takes)}"
        if both:
            text += f", difieren hasta {max(both):.2f} ms"
        drops = [t.drops[-1] - t.drops[i] for s, t in zip(STEPS[2:], takes)
                 if s == ALONE and None not in (t.drops[i], t.drops[-1])]
        if drops:
            text += f", con Serena sola restan hasta {max(0., *drops):.1f} dB menos"
        lines.append(text)
    full = sum(t.lags[-1] is not None for t in takes)
    return f"Alineación con menos audio, solo diagnóstico: {'; '.join(lines)}. Con 1.5 s, {full}/{len(takes)}."


def summary(history, discarded=None, failures=(), redone=()):
    """Sin audio, nombres de equipos, rutas ni textos. Con la serie a medias no incluye ningún resultado."""
    takes, done = history[2:], len(history) == len(STEPS)
    lines = ["Alfred · Práctica 18A.3 · Cortes simulados, Serena siempre termina"]
    if history:
        c = history[0].calibration
        text = f"Preparación (no cuenta): Serena {c.original - c.background:.1f} dB sobre el fondo"
        if len(history) > 1:
            r = history[1]
            text += (f", la resta quita {r.drop:.1f} dB. Nivel sostenido de Serena: micrófono {r.mic:.1f}, "
                     f"residuo {r.rest:.1f} dBFS")
        lines.append(text)
    if not done:
        lines.append(f"Copia parcial, {len(history)} de {len(STEPS)} tomas. Los resultados aparecen al terminar.")
        lines += [f"· No evaluable la {i + 1}, {_low(STEPS[i])}: {_blind(take)}" for i, take in enumerate(takes, 2)
                  if _blind(take)]
    else:
        lines.append(f"Evaluadas {len(takes)} de 15. Aciertos con voz sobre 3 y falsos cortes en controles sobre 3:")
        for method in METHODS:
            total = tally(takes, method)
            every = sum(total.values(), Counter())
            parts = [f"{_low(s)} {total[s][HIT]}/{TRIALS}" for s in SPOKEN]
            parts += [f"{_low(s)} {total[s][FALSE]}/{TRIALS} falsos" for s in CONTROLS]
            extra = [f"{n} {every[k]}" for k, n in ((EARLY, "prematuras"), (TYPING, "por teclado previo"),
                                                    (UNSURE, "ambiguas"), (MISSED, "omisiones"),
                                                    (UNKNOWN, "no evaluables")) if every[k]]
            mark = "CANDIDATO " if method == CANDIDATE else ""
            lines.append(f"· {mark}{method}: {', '.join(parts)}{' · ' + ', '.join(extra) if extra else ''}")
        lines.append("Cada toma, con el candidato. Los tiempos cuentan desde la voz de Serena:")
        lines += [f"{i + 1} · {STEPS[i]} · {_detail(i, take)}" for i, take in enumerate(takes, 2)]
        bad = [(i, take, m) for i, take in enumerate(takes, 2) for m in METHODS
               if m != CANDIDATE and outcome(i, take, m) not in (HIT, CLEAN)]
        if bad:
            lines.append("Fallos de los otros métodos:")
            lines += [f"· {m}: " + "; ".join(f"{i + 1} {_why(i, take, m)}" for i, take, n in bad if n == m)
                      for m in METHODS if any(n == m for *_, n in bad)]
        lines += [*_shown(takes), _prefixes(takes)]
    counts = discarded or {}
    lines.append(f"Tomas descartadas: {counts.get('repetidas', 0)} repetidas, {counts.get('canceladas', 0)} canceladas, "
                 f"{counts.get('fallidas', 0)} fallidas")
    lines += [f"· Repetida la {i + 1}, {_low(STEPS[i])}" + (f": el candidato dio «{text}»" if done else "")
              for i, text in redone]
    lines += [f"· Fallida la {i + 1}: {text}" for i, text in failures]
    lines.append(verdict(takes))
    if done:
        lines.append("El tiempo desde HABLA incluye tu reacción y no es latencia. El análisis es posterior a la toma. "
                     "Detectar actividad no dice quién habla ni si se entienden las palabras. Con teclado y voz, el "
                     "teclado también pudo causar la detección.")
    return "\n".join(lines)
