"""Pruebas con señales sintéticas. No se importa el controlador real de audio."""

import sys
import unittest
from contextlib import contextmanager
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")

from alfred.voice.capture import CaptureCancelled, CaptureError, capture, trim


def signal(rate, *intervals):
    t = np.arange(6 * rate) / rate
    level = np.full(len(t), 0.005)
    for start, end, amplitude in intervals:
        level[round(start * rate):round(end * rate)] = amplitude
    return (level * np.sin(2 * np.pi * 400 * t)).astype(np.float32)


def device(rate, samples=None, status=False):
    fake = SimpleNamespace(
        query_devices=Mock(return_value={"default_samplerate": rate}),
        CallbackStop=type("Stop", (Exception,), {}),
        CallbackAbort=type("Abort", (Exception,), {}),
        closed=False,
    )

    @contextmanager
    def stream(*, samplerate, channels, dtype, callback):
        assert samplerate == rate and channels == 1 and dtype == "float32"
        try:
            if samples is not None:
                for block in np.array_split(samples, 19):
                    callback(block[:, None], len(block), None, status)
        except (fake.CallbackStop, fake.CallbackAbort):
            pass
        try:
            yield
        finally:
            fake.closed = True

    fake.InputStream = stream
    return patch.dict(sys.modules, {"sounddevice": fake}), fake


class CaptureTests(unittest.TestCase):
    def test_recorte_fijo_ignora_actividad_durante_la_calibracion(self):
        samples = signal(16000, (.8, 1.1, .08), (1.5, 2, .08))
        np.testing.assert_array_equal(trim(samples, 16000), samples[20800:36800])

    def test_signal_converted_to_mono_16k(self):
        for rate in (44100, 48000, 16000):
            context, fake = device(rate, signal(rate, (2.32, 3.56, 0.06)))
            with self.subTest(rate=rate), context:
                progress = Mock()
                result = capture(Event(), progress)
                self.assertTrue(fake.closed)
                self.assertEqual(result.dtype, np.float32)
                self.assertEqual(result.shape, (27840,))  # 1.74 s
                self.assertEqual(progress.call_args.args[0], 6)
                self.assertAlmostEqual(np.max(result), 0.06, places=3)
                spectrum = np.abs(np.fft.rfft(result))
                self.assertAlmostEqual(spectrum.argmax() / 1.74, 400)

    def test_clicks_silence_and_invalid_input(self):
        for x in (signal(16000, (2, 2.06, 0.8), (4, 4.02, 0.9)),
                  np.zeros(96000), np.full(96000, np.nan), np.zeros(50)):
            with self.assertRaises(CaptureError):
                trim(x, 16000)

    def test_hysteresis_pause_and_overlapping_margins(self):
        # +7.6 dB mantiene la puerta, aunque por sí solo no la abre.
        x = signal(16000, (2, 2.08, 0.1), (2.08, 2.7, 0.012), (3.1, 4, 0.1))
        np.testing.assert_array_equal(trim(x, 16000), x[28800:68800])
        # Una pausa mayor deja un hueco entre los dos recortes.
        x = signal(16000, (2, 2.1, 0.1), (3, 4, 0.1))
        expected = np.concatenate([x[28800:38400], x[44800:68800]])
        np.testing.assert_array_equal(trim(x, 16000), expected)

    def test_cancel_before_open_and_during_recording(self):
        context, fake = device(44100)
        cancel = Event()
        with context:
            cancel.set()
            with self.assertRaises(CaptureCancelled):
                capture(cancel, Mock())
            fake.query_devices.assert_not_called()
            cancel.clear()
            with self.assertRaises(CaptureCancelled):
                capture(cancel, lambda *_: cancel.set())
            self.assertTrue(fake.closed)

    def test_timeout_and_overflow_close_stream(self):
        context, fake = device(44100)
        with context, patch("alfred.voice.capture.monotonic", side_effect=[0, 10]):
            with self.assertRaisesRegex(CaptureError, "tiempo"):
                capture(Event(), Mock())
            self.assertTrue(fake.closed)
        context, fake = device(48000, signal(48000), status=True)
        with context, self.assertRaisesRegex(CaptureError, "muestras"):
            capture(Event(), Mock())
        self.assertTrue(fake.closed)

    def test_private_device_error_is_not_displayed(self):
        context, fake = device(44100)
        fake.query_devices.side_effect = RuntimeError("secreto")
        with context, self.assertRaises(CaptureError) as exc:
            capture(Event(), Mock())
        self.assertNotIn("secreto", str(exc.exception))


if __name__ == "__main__":
    unittest.main()
