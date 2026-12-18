"""Práctica 10. Todas las entradas son simuladas, sin controlador ni micrófono."""
from contextlib import contextmanager
from threading import Event
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")

from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.final_frase import capture_auto
from .test_capture import device, signal


@pytest.mark.parametrize("late", [False, True])
def test_perdida_de_muestras_solo_se_tolera_tras_decidir_el_cierre(late):
    samples = signal(16000, (.6, 1.0, .08))[:32000]
    context, fake = device(16000)

    @contextmanager
    def stream(*, callback, **kwargs):
        callback(samples[:, None], len(samples), None, False)

        def overflow():
            with pytest.raises(fake.CallbackAbort):
                callback(None, 1, None, True)

        if not late:
            overflow()
        try:
            yield
        finally:
            if late:
                overflow()
            fake.closed = True

    fake.InputStream = stream
    with context:
        if late:
            result = capture_auto(Event(), Mock(), silence=1.0)
            assert result.reason == "pausa" and result.seconds == 2
            np.testing.assert_array_equal(result.audio, samples[6400:20800])
        else:
            with pytest.raises(CaptureError, match="muestras"):
                capture_auto(Event(), Mock(), silence=1.0)
    assert fake.closed


@pytest.mark.parametrize("rate", [16000, 22050, 44100, 48000])
def test_cierre_y_margenes_sin_recortar_la_negacion(rate):
    # Primera sílaba justo al abrir. Pausa de 780 ms y otra palabra.
    samples = signal(rate, (.5, .64, .06), (1.42, 2.12, .08))
    context, fake = device(rate, samples)
    events = []
    with context:
        result = capture_auto(Event(), lambda sec, phase: events.append((sec, phase)))
    assert fake.closed
    assert result.seconds == 2.92 and result.reason == "pausa"
    assert result.audio.shape == (33920,)  # De 0.30 a 2.42 s, incluida la pausa.
    assert result.audio.dtype == np.float32
    assert np.max(result.audio[3200:5000]) == pytest.approx(.06, abs=.001)
    if rate == 16000:
        np.testing.assert_array_equal(result.audio, samples[4800:38720])
        assert result.audio.base is None
    assert events[0][1] == "fondo"
    assert (.5, "espera") in events and (.58, "voz") in events
    assert (1.42, "pausa") in events and (1.44, "voz") in events
    assert events[-1] == (result.seconds, "pausa")


def test_cierre_real_con_bloques_irregulares_antes_del_limite():
    samples = signal(16000, (1.0, 1.4, .1), (2.2, 4.0, .2))
    context, fake = device(16000)
    cancel = Event()
    sent = 0

    @contextmanager
    def stream(*, callback, **kwargs):
        # Entregar un bloque por sondeo. Los bloques no coinciden con las tramas.
        def tick(_):
            nonlocal sent
            block = samples[sent:sent + 733]
            sent += len(block)
            assert len(block) and sent < len(samples)
            callback(block[:, None], len(block), None, False)

        with patch.object(cancel, "wait", tick):
            try:
                yield
            finally:
                fake.closed = True

    fake.InputStream = stream
    with context:
        result = capture_auto(cancel, Mock())
    assert fake.closed and 35200 <= sent < 35200 + 733
    assert (result.seconds, result.reason) == (2.2, "pausa")
    np.testing.assert_array_equal(result.audio, samples[12800:27200])


def test_espera_hasta_que_haya_voz_y_respeta_histeresis():
    # Los 60 ms iniciales no abren. +7.6 dB mantiene la puerta ya abierta.
    samples = signal(16000, (.6, .66, .1), (3, 3.08, .1), (3.08, 4.1, .012))
    context, _ = device(16000, samples)
    with context:
        result = capture_auto(Event(), Mock())
    assert result.seconds == 4.9 and result.reason == "pausa"
    np.testing.assert_array_equal(result.audio, samples[44800:70400])


@pytest.mark.parametrize("end", [5.2, 5.8, 6])
def test_limite_incluso_si_termina_la_pausa_en_la_ultima_trama(end):
    samples = signal(16000, (1, end, .11))
    context, _ = device(16000, samples)
    with context:
        result = capture_auto(Event(), Mock())
    assert (result.seconds, result.reason) == (6, "límite")
    np.testing.assert_array_equal(result.audio, samples[12800:round((end + .3) * 16000)])


def test_fondo_y_teclas_no_abren():
    context, _ = device(44100, signal(44100, (2, 2.04, .8), (4, 4.06, .2)))
    with context:
        result = capture_auto(Event(), Mock())
    assert (result.seconds, result.reason) == (6, "sin actividad")
    assert result.audio is None


@pytest.mark.parametrize("value", [0, .01, np.nan, np.inf])
def test_senal_nula_o_invalida_no_cuenta_como_fondo(value):
    context, fake = device(16000, np.full(96000, value, dtype=np.float32))
    with context, pytest.raises(CaptureError):
        capture_auto(Event(), Mock())
    assert fake.closed


def test_cancelar_antes_y_durante_la_captura():
    context, fake = device(16000, signal(16000, (1, 2, .06)))
    cancel = Event()
    with context:
        cancel.set()
        with pytest.raises(CaptureCancelled):
            capture_auto(cancel, Mock())
        fake.query_devices.assert_not_called()
        cancel.clear()
        with pytest.raises(CaptureCancelled):
            capture_auto(cancel, lambda _, phase: cancel.set() if phase == "pausa" else None)
    assert fake.closed


def test_timeout_desbordamiento_y_detalles_privados():
    context, fake = device(44100)
    with context, patch("alfred.voice.capture.monotonic", side_effect=[0, 10]):
        with pytest.raises(CaptureError, match="tiempo"):
            capture_auto(Event(), Mock())
    assert fake.closed
    context, fake = device(44100, signal(44100), status=True)
    with context, pytest.raises(CaptureError, match="muestras"):
        capture_auto(Event(), Mock())
    assert fake.closed
    context, fake = device(44100)
    fake.query_devices.side_effect = RuntimeError("dato privado")
    with context, pytest.raises(CaptureError) as error:
        capture_auto(Event(), Mock())
    assert "privado" not in str(error.value)
