"""Pruebas sin claves, red, micrófono, modelo ni ventanas."""
import unittest
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import reconocer as stt
from alfred.voice.modelo import matches, verify


def segment(text="Hola", confidence=-0.3, silence=0.04):
    return SimpleNamespace(text=text, avg_logprob=confidence, no_speech_prob=silence)


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.cancel = Event()
        self.model = Mock()
        self.audio = np.ones(16_000, dtype=np.float32)

    def test_carga_offline_cpu_int8_cuatro_hilos(self):
        constructor = Mock()
        fake = SimpleNamespace(WhisperModel=constructor)
        with (patch.dict(sys.modules, {"faster_whisper": fake}),
              patch.dict(stt.os.environ, {}), patch.object(stt, "verify", return_value=True) as check):
            folder, files = Path("small"), {"pesos": (1, "hash")}
            self.assertIs(stt.load(folder, files), constructor.return_value)
            check.assert_called_once_with(folder, files)
            constructor.assert_called_once_with(
                str(folder.resolve()), local_files_only=True, device="cpu", compute_type="int8",
                cpu_threads=4, num_workers=1,
            )
            self.assertEqual(stt.os.environ["HF_HUB_OFFLINE"], "1")

    def test_local_model_missing_or_changed(self):
        with TemporaryDirectory() as folder:
            target = Path(folder)
            self.assertFalse(verify(target))
            (target / "config.json").write_bytes(b"x" * 2309)
            self.assertFalse(matches(target / "config.json", "config.json"))
            with self.assertRaises(stt.CaptureError):
                stt.load(target)

    def test_separate_clips_no_prompt_or_cloud_model(self):
        self.model.transcribe.return_value = iter([segment(" hola\n"), segment("mundo")]), None
        r = stt.recognize(self.model, self.audio, self.cancel)
        self.assertEqual(r.text, "hola mundo")
        self.assertEqual(r.seconds, 1)
        options = self.model.transcribe.call_args.kwargs
        self.assertEqual(options["language"], "es")
        self.assertFalse(options["condition_on_previous_text"])
        self.assertFalse(options.get("initial_prompt"))

    def test_reject_empty_silence_unclear_and_long(self):
        for items in ([], [segment(confidence=-2)], [segment(silence=.97)]):
            self.model.transcribe.return_value = iter(items), None
            with self.assertRaises(stt.CaptureError):
                stt.recognize(self.model, self.audio, self.cancel)
        for n in [0, 96001]:
            with self.assertRaises(stt.CaptureError):
                stt.recognize(self.model, np.zeros(n), self.cancel)

    def test_cancel_before_and_during_inference(self):
        self.cancel.set()
        with self.assertRaises(stt.CaptureCancelled):
            stt.recognize(self.model, self.audio, self.cancel)
        self.model.transcribe.assert_not_called()
        self.cancel.clear()

        def late():
            yield segment()
            self.cancel.set()
            yield segment("dato tardío")

        self.model.transcribe.return_value = late(), None
        with self.assertRaises(stt.CaptureCancelled):
            stt.recognize(self.model, self.audio, self.cancel)

    def test_senal_fija_espera_un_segundo_y_medio(self):
        def recording(cancel, progress):
            for sec in (0.5, 1.49, 1.5):
                progress(sec, -40)
            return self.audio

        self.model.transcribe.return_value = [segment()], None
        events = []
        with patch.object(stt, "capture", side_effect=recording):
            stt.take(self.model, self.cancel, lambda key, value: events.append((key, value)), fixed=True)
        self.assertEqual([value for key, value in events if key == "progress"],
                         [(0.5, "fondo"), (1.49, "fondo"), (1.5, "espera")])

    def test_no_inference_after_failed_or_cancelled_recording(self):
        with patch("alfred.voice.reconocer.capture", side_effect=stt.CaptureError("Silencio")):
            with self.assertRaises(stt.CaptureError):
                stt.take(self.model, self.cancel, Mock(), fixed=True)
        with patch("alfred.voice.reconocer.capture", return_value=self.audio):
            with self.assertRaises(stt.CaptureCancelled):
                stt.take(self.model, self.cancel, lambda *_: self.cancel.set(), fixed=True)
        self.model.transcribe.assert_not_called()
