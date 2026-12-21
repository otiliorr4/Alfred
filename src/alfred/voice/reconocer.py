"""Reconocimiento de una toma breve. Sin cliente de Alfred ni lectura de credenciales."""
import os
from pathlib import Path
from threading import Event
from time import perf_counter
from dataclasses import dataclass, replace

from alfred.voice.capture import FPS, MODEL_RATE, REFERENCE, SECONDS, CaptureCancelled, CaptureError, NoActivity, capture
from alfred.voice.final_frase import DICTATION_SILENCE, capture_auto
from alfred.voice.modelo import verify, WHISPER_FILES


class NoTranscript(CaptureError):
    """Una toma válida sin transcripción se cuenta como omisión en la práctica."""


def load(folder: Path, files=WHISPER_FILES):
    if not verify(folder, files):
        raise CaptureError("Faltan archivos del modelo o están dañados. Revisa la instalación local.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    from faster_whisper import WhisperModel

    return WhisperModel(
        str(folder.resolve()), local_files_only=True, device="cpu", compute_type="int8",
        cpu_threads=4, num_workers=1,
    )


@dataclass(frozen=True)
class Result:
    text: str
    seconds: float
    latency: float
    listening: float | None = None
    at_limit: bool = False


def recognize(model, audio, cancel: Event, *, beam_size=3, hotwords=None, require_all=False,
              limit=SECONDS, max_new_tokens=64) -> Result:
    if cancel.is_set():
        raise CaptureCancelled
    if not 0 < len(audio) <= MODEL_RATE * limit:
        raise CaptureError("La toma está vacía o es demasiado larga.")
    started = perf_counter()
    hints = {"hotwords": hotwords} if hotwords else {}
    segments, _ = model.transcribe(
        audio, language="es", task="transcribe", beam_size=beam_size, temperature=0.0,
        condition_on_previous_text=False, max_new_tokens=max_new_tokens, without_timestamps=True,
        **hints,
    )
    parts = []
    for item in segments:
        if cancel.is_set():
            raise CaptureCancelled
        # Un ruido sostenido puede pasar el detector de energía.
        if item.no_speech_prob < 0.6 and item.avg_logprob >= -1.0:
            parts.append(item.text.strip())
        elif require_all:
            # Omitir palabras dudosas podría convertir una mención en una llamada.
            raise NoTranscript("Hay un tramo de voz dudoso.")
    if cancel.is_set():
        raise CaptureCancelled
    text = " ".join(" ".join(parts).split())
    if not text:
        raise NoTranscript("No distinguí una frase con claridad. Acércate un poco y repite.")
    return Result(text, len(audio) / MODEL_RATE, perf_counter() - started)


def take(model, cancel: Event, notify, *, hotwords=None, fixed=False) -> Result:
    """F8. La entrada se cierra antes de transcribir y nunca se reabre sola."""
    def progress(sec, phase):
        notify("progress", (sec, phase))

    if cancel.is_set():
        raise CaptureCancelled
    if fixed:
        audio = capture(cancel, lambda sec, _: progress(sec, "fondo" if sec < REFERENCE / FPS else "espera"))
        listening, at_limit = SECONDS, False
    else:
        end = capture_auto(cancel, progress, silence=DICTATION_SILENCE)
        audio, listening, at_limit = end.audio, end.seconds, end.reason == "límite"
    if cancel.is_set():
        raise CaptureCancelled
    if audio is None:
        raise NoActivity("No detecté voz sostenida. Espera «Habla ahora» y prueba más cerca del micrófono.")
    notify("transcribing", len(audio) / MODEL_RATE)
    result = recognize(model, audio, cancel, hotwords=hotwords)
    return replace(result, listening=listening, at_limit=at_limit)
