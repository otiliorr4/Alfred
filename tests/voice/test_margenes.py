"""Comparación de pausas en una toma fija, sin abrir dispositivos."""
from threading import Event
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")

from alfred.voice import final_frase as ff
from alfred.voice.capture import CaptureCancelled, CaptureError
from .test_capture import device, signal


@pytest.mark.parametrize("rate", [16000, 22050, 44100, 48000])
def test_misma_toma_margenes_y_referencia(rate):
    # Pausa de 900 ms. Los dos primeros márgenes cortan antes de la segunda palabra.
    samples = signal(rate, (.5, 1, .06), (1.9, 2.6, .08))
    context, fake = device(rate, samples)
    progress = Mock()
    with context, patch.object(ff, "_resample", wraps=ff._resample) as resample:
        found = ff.capture_margins(Event(), progress)
    assert fake.closed and fake.query_devices.call_count == 1
    assert progress.call_args_list[0].args == (0, "fondo")
    assert progress.call_args_list[-1].args == (6, "espera")
    assert list(found) == [600, 800, 1000, 1200, 6000]
    assert [d.seconds for d in found.values()] == [1.6, 1.8, 3.6, 3.8, 6]
    assert [d.posterior for d in found.values()] == [True, True, False, False, False]
    assert [d.reason for d in found.values()] == ["pausa"]*4 + ["límite"]
    assert resample.call_count == 2
    assert found[600].audio is found[800].audio
    assert found[1000].audio is found[1200].audio is found[6000].audio
    assert found[600].audio.shape == (16000,)
    assert found[6000].audio.shape == (41600,)
    assert found[6000].audio.dtype == np.float32
    context, _ = device(rate, samples)
    with context:
        live = ff.capture_auto(Event(), Mock())
    assert live.seconds == found[800].seconds
    np.testing.assert_array_equal(live.audio, found[800].audio)


@pytest.mark.parametrize("ms", [600, 800, 1000, 1200])
def test_pausa_exacta_cierra_y_una_trama_menos_no(ms):
    for delta in (0, -.02):
        start = 1 + ms / 1000 + delta
        context, _ = device(16000, signal(16000, (.7, 1, .1), (start, 3, .1)))
        with context:
            results = ff.capture_margins(Event(), Mock())
        assert results[ms].seconds == (1 if not delta else 3) + ms / 1000
        assert results[ms].posterior == (delta == 0)
        assert results[6000].seconds == 6


@pytest.mark.parametrize("duration,posterior", [(.06, False), (.08, True)])
def test_actividad_posterior_requiere_cuatro_tramas(duration, posterior):
    context, _ = device(16000, signal(16000, (.7, 1, .1), (4, 4+duration, .1)))
    with context:
        found = ff.capture_margins(Event(), Mock())
    assert found[1200].posterior is posterior
    assert found[6000].posterior is False


def test_final_en_limite_y_recorte_compartido():
    samples = signal(16000, (1, 5.2, .1))
    context, _ = device(16000, samples)
    with context:
        found = ff.capture_margins(Event(), Mock())
    assert found[600].reason == "pausa" and found[600].seconds == 5.8
    assert found[800].reason == "límite" and found[800].seconds == 6
    assert all(d.audio is found[6000].audio for d in found.values())


def test_cada_margen_se_queda_con_su_primer_cierre():
    samples = signal(16000, (.6, 1, .1), (1.7, 2, .1), (2.9, 3.2, .1), (4.3, 4.6, .1))
    context, _ = device(16000, samples)
    with context:
        found = ff.capture_margins(Event(), Mock())
    assert [d.seconds for d in found.values()] == [1.6, 2.8, 4.2, 5.8, 6]
    assert [d.posterior for d in found.values()] == [True, True, True, False, False]
    assert len({id(d.audio) for d in found.values()}) == 4


def test_sin_actividad_entrada_nula_y_corrupcion_tras_el_corte():
    context, _ = device(16000, signal(16000))
    with context:
        found = ff.capture_margins(Event(), Mock())
    assert all(d.reason == "sin actividad" and d.audio is None for d in found.values())
    bad = signal(16000, (1, 2, .1))
    bad[-1] = np.nan
    for samples in [np.zeros(96000), bad]:
        context, fake = device(16000, samples)
        with context, pytest.raises(CaptureError):
            ff.capture_margins(Event(), Mock())
        assert fake.closed
    with patch.object(ff, "_record", return_value=(bad[:-1], 16000)), pytest.raises(CaptureError):
        ff.capture_margins(Event(), Mock())


def test_cancelar_antes_de_abrir_durante_la_toma_y_al_convertir():
    stop = Event()
    context, fake = device(16000, signal(16000, (1, 2, .1)))
    with context:
        stop.set()
        with pytest.raises(CaptureCancelled):
            ff.capture_margins(stop, Mock())
        fake.query_devices.assert_not_called()
        stop.clear()
        with pytest.raises(CaptureCancelled):
            ff.capture_margins(stop, lambda *_: stop.set())
        assert fake.closed
        stop.clear()
        with patch.object(ff, "_resample", side_effect=lambda a, r: stop.set() or a):
            with pytest.raises(CaptureCancelled):
                ff.capture_margins(stop, Mock())
