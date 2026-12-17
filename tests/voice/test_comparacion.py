import unittest
from threading import Event
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")

from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.comparacion import comparar, tomar
from .test_reconocer import segment


class ComparacionTests(unittest.TestCase):
    def setUp(self):
        self.model = Mock()
        self.cancel = Event()
        self.audio = np.ones(16000, dtype=np.float32)

    def test_mismo_recorte_y_un_solo_cambio(self):
        self.model.transcribe.side_effect = [
            ([segment("Al flow inicia la prueba de vos")], None),
            ([segment("Alfred inicia la prueba de vos")], None),
        ]
        with patch("alfred.voice.comparacion.capture", return_value=self.audio) as capture:
            pair = tomar(self.model, self.cancel, Mock())
        capture.assert_called_once()
        a, b = self.model.transcribe.call_args_list
        self.assertIs(a.args[0], b.args[0])
        self.assertIs(self.audio, b.args[0])
        self.assertEqual(b.kwargs, {**a.kwargs, "hotwords": "Alfred"})
        self.assertNotIn("hotwords", a.kwargs)
        self.assertIn("Al flow", pair.text)
        self.assertEqual(pair.text.count("vos"), 2)

    def test_cancel_entre_lecturas_y_al_final(self):
        for pos in [1, 2]:
            with self.subTest(pos=pos):
                self.model.reset_mock()
                self.cancel.clear()
                def infer(*args, **kwargs):
                    if self.model.transcribe.call_count == pos:
                        self.cancel.set()
                    return [segment("tardío")], None
                self.model.transcribe.side_effect = infer
                with self.assertRaises(CaptureCancelled):
                    comparar(self.model, self.audio, self.cancel)
                self.assertEqual(pos, self.model.transcribe.call_count)

    def test_sin_actividad_no_hay_inferencia(self):
        with patch("alfred.voice.comparacion.capture", side_effect=CaptureError("Fondo")):
            with self.assertRaises(CaptureError):
                tomar(self.model, self.cancel, Mock())
        self.model.transcribe.assert_not_called()

    def test_b_sin_texto_no_copia_el_de_a(self):
        self.model.transcribe.side_effect = [([segment("Hola")], None), ([], None)]
        pair = comparar(self.model, self.audio, self.cancel)
        self.assertEqual(pair.text, "A   ·   Hola\nB   ·   Sin texto claro")
