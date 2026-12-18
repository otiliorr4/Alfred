"""Reconocimiento de una toma breve. Sin cliente de Alfred ni lectura de credenciales."""
import os
from pathlib import Path
from threading import Event
from time import perf_counter
from dataclasses import dataclass

from alfred.voice.capture import MODEL_RATE, SECONDS, CaptureCancelled, CaptureError, capture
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


def recognize(model, audio, cancel: Event, *, beam_size=3, hotwords=None) -> Result:
    if cancel.is_set():
        raise CaptureCancelled
    if not 0 < len(audio) <= MODEL_RATE * SECONDS:
        raise CaptureError("La toma está vacía o es demasiado larga.")
    started = perf_counter()
    hints = {"hotwords": hotwords} if hotwords else {}
    segments, _ = model.transcribe(
        audio, language="es", task="transcribe", beam_size=beam_size, temperature=0.0,
        condition_on_previous_text=False, max_new_tokens=64, without_timestamps=True,
        **hints,
    )
    parts = []
    for item in segments:
        if cancel.is_set():
            raise CaptureCancelled
        # Un ruido sostenido puede pasar el detector de energía.
        if item.no_speech_prob < 0.6 and item.avg_logprob >= -1.0:
            parts.append(item.text.strip())
    if cancel.is_set():
        raise CaptureCancelled
    text = " ".join(" ".join(parts).split())
    if not text:
        raise NoTranscript("No distinguí una frase con claridad. Acércate un poco y repite.")
    return Result(text, len(audio) / MODEL_RATE, perf_counter() - started)


def take(model, cancel: Event, notify, *, hotwords=None) -> Result:
    audio = capture(cancel, lambda sec, db: notify("progress", (sec, db)))
    if cancel.is_set():
        raise CaptureCancelled
    notify("transcribing", len(audio) / MODEL_RATE)
    return recognize(model, audio, cancel, hotwords=hotwords)
