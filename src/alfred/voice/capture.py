"""Captura bajo demanda y detector de nivel. Todo queda en RAM."""

from collections.abc import Callable
from threading import Event
from time import monotonic

import numpy as np

SECONDS = 6
MODEL_RATE = 16_000
FPS = 50  # Cada trama dura 20 ms.
REFERENCE, OPEN, CLOSE = 75, 4, 20  # 1.5 s, 80 ms y 400 ms
PRE, POST = 10, 15  # Márgenes de 200 ms y 300 ms para proteger las sílabas.


class CaptureError(Exception):
    """Fallo cuya descripción se puede mostrar sin incluir datos del dispositivo."""


class NoActivity(CaptureError):
    """Entrada válida sin actividad. No equivale a un micrófono sin señal."""


class CaptureCancelled(Exception):
    """La persona interrumpió la toma. Descartar cualquier resultado."""


def _db(samples: np.ndarray) -> float:
    # El RMS sin componente continua equivale a la desviación estándar.
    return float(20 * np.log10(max(1e-6, np.std(samples, dtype=np.float64))))


def trim(audio: np.ndarray, rate: int) -> np.ndarray:
    """Devuelve los tramos activos con márgenes a la frecuencia original."""
    audio = np.asarray(audio, dtype=np.float32)
    if rate < 8_000 or audio.ndim != 1 or not np.isfinite(audio).all():
        raise CaptureError("La entrada de audio no es válida. Revisa el micrófono.")
    frames = len(audio) * FPS // rate
    if frames < REFERENCE + OPEN:
        raise CaptureError("La toma está incompleta. Intenta grabar de nuevo.")
    if np.max(np.abs(audio)) <= 1e-5:
        raise CaptureError("La entrada está en silencio. Revisa el micrófono de Windows.")

    # Las fronteras se redondean por separado para no acumular deriva.
    edges = [(i * rate + FPS // 2) // FPS for i in range(frames + 1)]
    levels = [_db(audio[a:b]) for a, b in zip(edges, edges[1:])]
    threshold = max(-65.0, float(np.median(levels[:REFERENCE])) + 10)
    clips: list[tuple[int, int]] = []
    start = None
    high = low = 0

    def close(first: int, end: int) -> None:
        a = edges[first - PRE]
        b = edges[min(frames, end + POST)]
        if clips and a <= clips[-1][1]:
            a = clips.pop()[0]
        clips.append((a, b))

    for i in range(REFERENCE, frames):
        if start is None:
            high = high + 1 if levels[i] >= threshold else 0
            if high == OPEN:
                start = i + 1 - OPEN
        else:
            low = low + 1 if levels[i] < threshold - 4 else 0
            if low == CLOSE:
                close(start, i + 1 - low)
                start = None
                high = low = 0
    if start is not None:
        close(start, frames - low)
    if not clips:
        raise NoActivity("Sin actividad clara. Espera la señal y habla más cerca.")
    return np.concatenate([audio[a:b] for a, b in clips])


def _resample(audio: np.ndarray, rate: int) -> np.ndarray:
    if rate == MODEL_RATE:
        return audio
    import av

    frame = av.AudioFrame.from_ndarray(audio[None, :], format="flt", layout="mono")
    frame.sample_rate = rate
    resampler = av.AudioResampler(format="flt", layout="mono", rate=MODEL_RATE)
    frames = resampler.resample(frame) + resampler.resample(None)
    return np.concatenate([f.to_ndarray()[0] for f in frames])


def _record(
    cancel: Event,
    progress: Callable[[float, float], None] | None,
    *,
    stop_when: Callable[[np.ndarray, int], bool] | None = None,
) -> tuple[np.ndarray, int]:
    """El hilo que abre la entrada puede evaluar el prefijo ya escrito y cerrarla antes."""
    import sounddevice as sd

    rate = round(sd.query_devices(kind="input")["default_samplerate"])
    if rate < 8_000:
        raise CaptureError("Frecuencia de entrada no compatible. Revisa el micrófono.")
    audio = np.empty(SECONDS * rate, dtype=np.float32)
    count = 0
    failed = False

    def receive(data, frames, timing, status):
        nonlocal count, failed
        if status or cancel.is_set():
            failed = bool(status)
            raise sd.CallbackAbort
        n = min(frames, len(audio) - count)
        audio[count:count + n] = data[:n, 0]
        count += n
        if count == len(audio):
            raise sd.CallbackStop

    if cancel.is_set():
        raise CaptureCancelled
    with sd.InputStream(samplerate=rate, channels=1, dtype="float32", callback=receive):
        deadline = monotonic() + SECONDS + 3
        reported = 0
        if progress is not None:
            progress(0.0, -120.0)
        while reported < len(audio):
            if cancel.is_set():
                raise CaptureCancelled
            if failed:
                raise CaptureError("Se perdieron muestras. Cierra otras aplicaciones de audio y repite.")
            if monotonic() >= deadline:
                raise CaptureError("El micrófono no respondió a tiempo. Revisa la entrada de Windows.")
            end = count
            if end > reported:
                if progress is not None:
                    progress(end / rate, _db(audio[reported:end]))
                reported = end
                if stop_when is not None and stop_when(audio[:end], rate):
                    # El prefijo ya está completo. Una pérdida durante el cierre
                    # del flujo solo afecta a muestras posteriores a la decisión.
                    if not failed:
                        return audio[:reported], rate
                    break
            if reported < len(audio):
                cancel.wait(0.04)
    if failed:
        raise CaptureError("Se perdieron muestras. Cierra otras aplicaciones de audio y repite.")
    return audio[:reported], rate


def capture(cancel: Event, progress: Callable[[float, float], None]) -> np.ndarray:
    """Graba seis segundos y devuelve el recorte mono float32 a 16 kHz.

    Invoca progress(segundos, dBFS) en el hilo que llama a capture. Al cancelar
    lanza CaptureCancelled. La falta de actividad o de entrada lanza CaptureError.
    """
    if cancel.is_set():
        raise CaptureCancelled
    try:
        audio, rate = _record(cancel, progress)
    except (CaptureError, CaptureCancelled):
        raise
    except Exception:
        raise CaptureError("No se pudo grabar. Revisa la entrada y el permiso de micrófono de Windows.") from None
    if cancel.is_set():
        raise CaptureCancelled
    clipped = trim(audio, rate)
    try:
        result = _resample(clipped, rate)
    except Exception:
        raise CaptureError("No se pudo convertir el audio a 16 kHz.") from None
    if cancel.is_set():
        raise CaptureCancelled
    return result
