"""Práctica 18A.2. Cuánto eco de Serena se puede restar del micrófono al reabrir el audio y cambiar de frase.

La toma 1 ajusta un modelo y las otras dos lo evalúan sin cambiarlo. El audio del micrófono se borra al terminar
cada toma. Entre tomas solo quedan el modelo y las métricas.
"""
from contextlib import contextmanager
from dataclasses import dataclass

import numpy as np

from . import cortes, filtro_voz
from . import interrupcion as live
from .capture import FPS, MODEL_RATE as RATE, _resample
from .cortes import SPEED, TrialError
from .serena import convertir, motor, nivel

PHRASES = {"A": live.SCRIPT,
           "B": "Mañana llevaré el paraguas azul, porque el cielo gris anuncia lluvia fuerte y viento."}
STEPS = ("Calibración con la frase A", "La misma frase A", "Una frase B distinta")
PLAYS = "AAB"

PRE, TAIL = .6, .8  # Segundos de silencio entregados antes y después de la frase, dentro de la toma.
LATENCY = .6  # Retardo máximo entre lo entregado y lo captado.
REACH = round(.4 * RATE)  # Cambio máximo de retardo entre tomas, en los dos sentidos.
PREFIX = round(1.5 * RATE)  # Tramo inicial con voz. Solo estima el desfase.
GUARD = round(.05 * RATE)  # Separa ese tramo del evaluado. Supera el alcance de los filtros.
TAPS, LEAD = 1600, 80  # Respuesta de 100 ms que empieza 5 ms antes del retardo estimado.
RIDGE = 1e-3
FINE = 8  # Sobremuestreo para desplazar fracciones de muestra.
HEADROOM = 6.  # dB que debe superar Serena al fondo para poder medir.
BETTER, WORSE = 3., -1.  # Reducción en dB. Fijados antes de la prueba física.
MOVED = .1  # ms de cambio dentro de una toma que se avisan.
INSUFFICIENT = "evidencia insuficiente"
FOCUS = .4  # Parte de la respuesta que deben reunir 100 ms para creer el retardo.
ARRIVAL = .3  # El sonido directo es lo primero que llega a esta parte del pico. Un rebote puede ser mayor.
DRIFTS = np.arange(-300., 301., 20.)  # Partes por millón.
SIMILAR, RIVAL = .5, .9  # Parecido mínimo y cuánto puede acercarse otro retardo.
NEAR = round(.002 * RATE)  # A menos de 2 ms es el mismo retardo.


class Saturated(TrialError):
    """El micrófono llegó a su límite y la toma no vale."""


@dataclass(frozen=True, eq=False)
class Model:
    """Lo único que pasa de la calibración a las otras tomas."""
    taps: np.ndarray
    delay: int  # Muestras a 16 kHz.
    drift: float  # Partes por millón entre los relojes de salida y entrada.


@dataclass(frozen=True)
class Calibration:
    model: Model
    background: float
    original: float
    fitted: float  # Reducción sobre la propia toma del ajuste. No es una prueba.


@dataclass(frozen=True)
class Take:
    """Niveles en dBFS sobre las mismas muestras. Desfases en ms respecto a la calibración."""
    background: float
    original: float
    fixed: float
    aligned: float | None
    shift: float | None
    final: float | None
    gain: float | None  # Cambio del nivel del eco en dB respecto a la calibración. Solo se informa.
    speech: tuple[float, float] | None = None  # Ventanas con voz según Silero, antes y después.

    @property
    def headroom(self):
        return self.original - self.background


# Señal

def _size(n):
    """Tamaño de la transformada con sitio para no dar la vuelta."""
    return 1 << (n - 1).bit_length()


def _power(x):
    return float(np.mean(np.square(x, dtype=np.float64)))


def _level(x):
    return 10 * np.log10(max(1e-12, _power(x)))


def _high(x):
    """Quita el retumbo por debajo de unos 150 Hz. Simétrico y de alcance corto, sin retrasar la señal."""
    n = np.arange(-320, 321)
    low = np.sinc(2 * 150 / RATE * n) * np.hamming(len(n))
    low /= -low.sum()
    low[320] += 1
    return np.convolve(x, low, "same")


def _dense(x):
    size = _size(len(x) + 4 * RATE // 10)
    return np.fft.irfft(np.fft.rfft(x, size), size * FINE)[:len(x) * FINE] * FINE


def _at(dense, where):
    """La señal en posiciones fraccionarias. Fuera de ella es cero, nunca da la vuelta."""
    where = np.asarray(where) * FINE
    whole = np.floor(where).astype(np.int64)
    inside = (whole >= 0) & (whole < len(dense) - 1)
    whole, out = whole[inside], np.zeros(len(where))
    part = where[inside] - whole
    out[inside] = dense[whole] * (1 - part) + dense[whole + 1] * part
    return out


def _filter(x, taps):
    size = _size(len(x) + len(taps))
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(taps, size), size)[:len(x)]


def _lag(mic, start, dense):
    """Desplazamiento del eco esperado que más se parece a este tramo del micrófono, y su ganancia.

    mic empieza en la muestra start. None si se parece poco o si compite otro retardo.
    """
    n, lags = len(mic), np.arange(-REACH, REACH + 1)
    known = _at(dense, np.arange(start - REACH, start + REACH + n))
    size = _size(len(known) + n)
    dots = np.fft.irfft(np.fft.rfft(known, size) * np.conj(np.fft.rfft(mic, size)), size)[:len(lags)][::-1]
    total = np.concatenate([[0.], np.cumsum(known ** 2)])
    energy = (total[n:] - total[:-n])[::-1]
    if energy.max() <= 0 or not mic.any():
        return None
    alike = dots / np.sqrt(np.maximum(energy, 1e-20) * np.sum(mic ** 2))
    best = int(np.argmax(alike))
    others = alike[np.abs(lags - lags[best]) > NEAR]
    if alike[best] < SIMILAR or others.max() > RIVAL * alike[best]:
        return None
    where = np.arange(start, start + n)
    fine = []
    for lag in lags[best] + np.linspace(-1, 1, 65):
        piece = _at(dense, where - lag)
        dot, power = piece @ mic, max(piece @ piece, 1e-20)
        fine.append((dot / np.sqrt(power), lag, dot / power))
    _, lag, gain = max(fine)
    return float(lag), float(20 * np.log10(max(gain, 1e-6)))


def _spoken(played):
    """Primera y última muestra con voz en lo que se entregó."""
    size = RATE // FPS
    loud = np.flatnonzero([_level(b) > -50 for b in played[:len(played) // size * size].reshape(-1, size)])
    return int(loud[0]) * size, int(loud[-1] + 1) * size


def _background(mic):
    quiet = mic[RATE // 10:round((PRE - .05) * RATE)]
    size = RATE // FPS
    frames = quiet[:len(quiet) // size * size].reshape(-1, size)
    return 10 * np.log10(max(1e-12, np.median(np.mean(frames ** 2, axis=1))))


def _source(played, drift):
    """Lo entregado, al ritmo del reloj del micrófono."""
    return np.arange(len(played) + REACH) * (1 - drift * 1e-6)


def _delay(mic, played):
    """Llegada del sonido directo, en los 100 ms que reúnen más energía de la respuesta de la sala."""
    size = _size(len(mic) + len(played))
    x, y = np.fft.rfft(played, size), np.fft.rfft(mic, size)
    power = np.abs(x) ** 2
    response = np.fft.irfft(np.conj(x) * y / (power + .1 * power.mean()), size)[:round(LATENCY * RATE) + TAPS]
    total = np.concatenate([[0.], np.cumsum(response ** 2)])
    energy = total[TAPS:] - total[:-TAPS]
    best = int(np.argmax(energy))
    if energy[best] < FOCUS * total[-1]:
        return None
    window = np.abs(response[best:best + TAPS])
    return max(0, best + int(np.argmax(window >= ARRIVAL * window.max())) - LEAD)


def fit(mic, played):
    """Ajusta el modelo con la toma 1. Las señales van a 16 kHz."""
    mic = _high(mic)
    try:
        return _fit(mic, _high(played))
    finally:
        mic.fill(0)


def _fit(mic, played):
    first, last = _spoken(played)
    background, delay = _background(mic), _delay(mic, played)
    begin = first + (delay or 0) + LEAD
    end = min(len(mic), last + (delay or 0) + LEAD)
    original = _level(mic[begin:end])
    if original - background < HEADROOM:
        raise TrialError(f"Serena casi no llega al micrófono: {original - background:.1f} dB sobre el fondo y hacen "
                         f"falta {HEADROOM:.0f}. Sube un poco el volumen y repite.")
    if delay is None:
        raise TrialError("Lo que captó el micrófono no se parece a Serena. Comprueba las bocinas elegidas y repite.")
    size = _size(len(played) + REACH + TAPS)
    heard, dense = np.fft.rfft(mic, size), _dense(played)

    def spectrum(drift):
        return np.fft.rfft(_at(dense, _source(played, drift) - delay), size)

    # Mínimos cuadrados con la autocorrelación de lo entregado, que apenas cambia con el ritmo.
    auto = np.fft.irfft(np.abs(spectrum(0.)) ** 2, size)[:TAPS]
    normal = auto[np.abs(np.subtract.outer(np.arange(TAPS), np.arange(TAPS)))]
    normal[np.diag_indices(TAPS)] += RIDGE * auto[0]

    def solve(drifts):
        cross = np.array([np.fft.irfft(np.conj(spectrum(d)) * heard, size)[:TAPS] for d in drifts]).T
        taps = np.linalg.solve(normal, cross)
        return taps, np.sum(cross * taps, axis=0)

    taps, explained = solve(DRIFTS)
    best, zero = int(np.argmax(explained)), len(DRIFTS) // 2
    drift = 0.
    # Sin una ventaja clara, el ritmo no se corrige.
    if explained[best] - explained[zero] > .01 * max(1e-12, np.sum(mic ** 2) - explained[zero]):
        drift = float(DRIFTS[best])
        if 0 < best < len(DRIFTS) - 1:  # Vértice de la parábola entre los tres mejores.
            a, b, c = explained[best - 1:best + 2]
            drift += float((DRIFTS[1] - DRIFTS[0]) * (a - c) / (2 * (a - 2 * b + c)))
    model = Model(solve([drift])[0][:, 0], delay, drift)
    residual = mic - predict(model, played)[:len(mic)]
    fitted = original - _level(residual[begin:end])
    residual.fill(0)
    return Calibration(model, background, original, fitted)


def predict(model, played):
    """El eco esperado. Sigue REACH muestras más, con silencio, para poder desplazarlo sin inventar datos."""
    return _filter(_at(_dense(played), _source(played, model.drift) - model.delay), model.taps)


def span(played, model, size):
    """Muestras del micrófono donde empieza a alinearse, empieza a puntuarse y termina la frase."""
    first, last = _spoken(played)
    begin = first + model.delay + LEAD
    return begin, begin + PREFIX + GUARD, min(size, last + model.delay + LEAD)


def evaluate(mic, played, model, vad=None):
    """Aplica el modelo congelado. El tramo inicial estima el desfase y el resto se puntúa."""
    mic, played = _high(mic), _high(played)
    begin, start, end = span(played, model, len(mic))
    dense = _dense(predict(model, played))
    where = np.arange(start, end)
    heard = mic[start:end]
    fixed = heard - _at(dense, where)
    found = _lag(mic[begin:begin + PREFIX], begin, dense)
    shift, gain = found or (None, None)
    aligned = None if shift is None else heard - _at(dense, where - shift)
    # Diagnóstico posterior. No cambia ninguna cifra ya calculada.
    last_found = _lag(mic[end - PREFIX:end], end - PREFIX, dense)
    ms = 1000 / RATE
    return Take(_background(mic), _level(heard), _level(fixed), None if aligned is None else _level(aligned),
                None if shift is None else shift * ms, None if last_found is None else last_found[0] * ms, gain,
                None if aligned is None else _voices(vad, heard, aligned))


def scores(vad, x):
    """Puntuación de voz, de 0 a 1, de cada ventana completa de 32 ms. None si Silero falta, falla o da otra cosa."""
    size = filtro_voz.WINDOW
    count = len(x) // size
    padded = np.zeros((count + 1) * size, dtype=np.float32)  # Una ventana extra, como en la 13B.
    try:
        padded[:count * size] = x[:count * size]
        result = np.array(vad(padded)).reshape(-1)
    except Exception:
        return None
    finally:
        padded.fill(0)  # También si Silero falla.
    if len(result) != count + 1 or result.dtype.kind not in "fiu":
        return None
    result = result[:count]
    return result if ((result >= 0) & (result <= 1)).all() else None  # NaN tampoco lo cumple.


def _voices(vad, *signals):
    """Indicador secundario. Si Silero falta o falla, la medición del eco sigue siendo válida."""
    if vad is None:
        return None
    result = []
    for x in signals:
        found = scores(vad, x)
        if found is None:
            return None
        result.append(float(np.mean(found >= filtro_voz.MIN_SCORE)))
    return tuple(result)


# Audio

@dataclass(frozen=True)
class Voice:
    clips: dict
    hz: int
    vad: object = None

    def seconds(self, step):
        """Lo que dura la toma desde que empieza la salida, con sus silencios."""
        return PRE + len(self.clips[PLAYS[step]]) / self.hz + TAIL


def render(phrases, shortest, longest, cancel):
    """Las frases con la voz de Serena, su frecuencia y Silero si está disponible."""
    model, clips = motor(), {}
    for i, (name, text) in enumerate(phrases.items()):
        if cancel.is_set():
            raise InterruptedError
        samples = model.render(text, np.random.default_rng(1071 + i), cancel=cancel, speed=SPEED)
        if not shortest * model.hz <= len(samples) <= longest * model.hz:
            raise ValueError("Duración de la frase fuera de rango.")
        clips[name] = nivel(samples)
    try:
        from faster_whisper.vad import get_vad_model
        vad = get_vad_model()
    except Exception:
        vad = None
    return clips, model.hz, vad


def prepare(cancel):
    return Voice(*render(PHRASES, 5, 7, cancel))


def load(cancel):
    return prepare(cancel), cortes.scan(cancel)


def located(sd, clip, hz, chosen):
    """Los equipos elegidos y lo que se les entrega: la frase entre silencios, en bloques completos.

    Devuelve (salida, frecuencia, canales, equipos). No abre nada."""
    (source, source_info), (dest, dest_info) = cortes._locate(sd, chosen)
    channels = min(2, dest_info["max_output_channels"])
    if source_info["hostapi"] != dest_info["hostapi"]:
        raise TrialError("Elige un micrófono y unas bocinas del mismo sistema de audio.")
    device = source, dest
    rate = live._rate(sd, source_info, dest_info, channels, device)
    size = rate // FPS
    clip = convertir(clip, hz, rate)
    before = round(PRE * rate)
    blocks = -(-(before + len(clip) + round(TAIL * rate)) // size)
    played = np.zeros(blocks * size, dtype=np.float32)
    played[before:before + len(clip)] = clip
    return played, rate, channels, device


@contextmanager
def capture(clip, hz, chosen, cancel, notify, gate=None, confirm=False):
    """Una toma con el flujo ya cerrado: micrófono y salida a 16 kHz, frecuencia usada y micrófono sin convertir.

    Al salir borra el audio."""
    if cancel.is_set():
        raise InterruptedError
    import sounddevice as sd

    played, rate, channels, device = located(sd, clip, hz, chosen)
    size = rate // FPS
    blocks = len(played) // size
    mic, heard = np.zeros((blocks, size), dtype=np.float32), None
    try:
        # La trama n de la entrada y la n de la salida pertenecen a la misma llamada del flujo.
        live._stream(sd, played, rate, channels, gate or live.Detector(None), cancel, notify, mic,
                     np.zeros(blocks, bool), complete=True, device=device, confirm=confirm)
        notify("analysis")
        if np.count_nonzero(np.abs(mic) >= .99) >= 3:
            raise Saturated("El micrófono se saturó. Baja el volumen y empieza la serie otra vez.")
        heard = _resample(mic.ravel(), rate)
        yield heard, _resample(played, rate), rate, mic.ravel()
        if cancel.is_set():
            raise InterruptedError
    finally:
        mic.fill(0)
        if heard is not None and heard.flags.writeable:
            heard.fill(0)


def measure(voice, step, chosen, model, cancel, notify):
    """Una toma. La primera devuelve la calibración. Las otras necesitan su modelo y no lo cambian."""
    with capture(voice.clips[PLAYS[step]], voice.hz, chosen, cancel, notify) as (heard, sent, *_):
        result = fit(heard, sent) if step == 0 else evaluate(heard, sent, model, voice.vad)
    return result


# Resultado

def outcome(take):
    """La resta realineada es la que se juzga. Se decidió antes de medir, no por ser la mejor."""
    if take.aligned is None or take.headroom < HEADROOM:
        return INSUFFICIENT
    gain = take.original - take.aligned
    return "mejora" if gain >= BETTER else "empeora" if gain <= WORSE else "sin cambio claro"


def verdict(history):
    if len(history) < len(STEPS):
        return "Serie incompleta. Sin conclusión."
    same, new = map(outcome, history[1:])
    if INSUFFICIENT in (same, new):
        return f"Evidencia insuficiente. Frase A: {same}. Frase B: {new}."
    if same == new == "mejora":
        return "Mejora repetida: la resta redujo el eco al reabrir el audio y también con una frase nueva."
    if "mejora" in (same, new):
        which, other, rest = ("A", "B", new) if same == "mejora" else ("B", "A", same)
        return f"Mejora solo con la frase {which}. Con la {other}: {rest}. No se considera un éxito."
    if "empeora" in (same, new):
        return f"La resta empeora la señal. Frase A: {same}. Frase B: {new}."
    return "Sin mejora clara en ninguna de las dos frases."


def _timing(history):
    """Cuánto ayuda o perjudica realinear en cada toma. No cambia cuál se juzga."""
    effects, moved, level = [], [], []
    for name, take in zip(PLAYS[1:], history[1:]):
        if outcome(take) == INSUFFICIENT:
            effects.append(f"frase {name}, no se puede valorar")
            continue
        gain = take.fixed - take.aligned
        word = "ayuda" if gain >= BETTER else "perjudica" if gain <= -BETTER else "apenas cambia"
        effects.append(f"frase {name}, {word} ({gain:+.1f} dB)")
        if take.final is not None and abs(take.final - take.shift) >= MOVED:
            moved.append(f"frase {name}, {take.final - take.shift:+.2f} ms")
        if abs(take.gain) >= 1:
            level.append(f"frase {name}, {take.gain:+.1f} dB")
    lines = [f"Realinear frente a la resta fija: {'; '.join(effects)}."]
    if moved:
        lines.append(f"El desfase cambió dentro de la toma: {'; '.join(moved)}. La causa no se conoce.")
    if level:
        lines.append(f"El nivel del eco cambió respecto a la calibración: {'; '.join(level)}. No se corrige y limita "
                     "la resta. La ganancia automática del micrófono es solo una explicación posible.")
    return " ".join(lines)


def _ms(value):
    return "indeterminado" if value is None else f"{value:+.2f} ms"


def summary(history, discarded=None, failures=()):
    """Sin audio, nombres de equipos ni rutas."""
    lines = ["Alfred · Práctica 18A.2 · Eco de Serena · dBFS por encima de 150 Hz"]
    if history:
        c = history[0]
        lines.append(f"1 · {STEPS[0]} · fondo {c.background:.1f} · Serena {c.original:.1f} · sobre el fondo "
                     f"{c.original - c.background:.1f} dB · retardo {(c.model.delay + LEAD) * 1000 / RATE:.1f} ms · "
                     f"corrección de ritmo {c.model.drift:+.0f} ppm · ajuste {c.fitted:.1f} dB (no es una prueba)")
    for i, t in enumerate(history[1:], 2):
        aligned = ("realineada indeterminada" if t.aligned is None else
                   f"realineada {t.aligned:.1f} (reducción {t.original - t.aligned:.1f} dB)")
        gain = "" if t.gain is None else f" · nivel del eco {t.gain:+.1f} dB"
        voices = "" if t.speech is None else f" · Silero {t.speech[0]:.0%} → {t.speech[1]:.0%}"
        lines.append(f"{i} · {STEPS[i - 1]} · fondo {t.background:.1f} · original {t.original:.1f} · sobre el fondo "
                     f"{t.headroom:.1f} dB · resta fija {t.fixed:.1f} (reducción {t.original - t.fixed:.1f} dB) · "
                     f"{aligned} · desfase {_ms(t.shift)}, al final {_ms(t.final)}{gain}{voices} · {outcome(t)}")
    lines.append(verdict(history))
    if len(history) > 1:
        lines.append(_timing(history))
    counts = discarded or {}
    lines.append(f"Tomas descartadas: {counts.get('repetidas', 0)} repetidas, {counts.get('canceladas', 0)} canceladas, "
                 f"{counts.get('fallidas', 0)} fallidas")
    lines += [f"Fallo en la toma {step + 1}: {text}" for step, text in failures]
    lines.append("Lo que Serena destaca sobre el fondo es una referencia aproximada de la reducción posible. El fondo se "
                 "mide en el silencio inicial y puede cambiar. La reducción no demuestra que se conserve tu voz, que "
                 "desaparezca el teclado ni que funcione en vivo.")
    return "\n".join(lines)
