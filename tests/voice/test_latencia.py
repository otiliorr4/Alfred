"""Práctica 11 con reloj, motores y audio simulados."""
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import latencia as lat
from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.final_frase import Endpoint


@pytest.fixture
def setup():
    clock = Mock(return_value=0)
    token = Event()
    calls = []

    def record(cancel, progress, *, silence):
        assert silence == 1
        progress(1, "voz")
        clock.return_value += 1
        progress(2, "voz")
        clock.return_value += 1.1
        progress(3, "pausa")
        return Endpoint(np.ones(16000), 3, "pausa")

    def decode(*args, **kwargs):
        clock.return_value += 2
        return SimpleNamespace(text="Abre MATLAB, dato reservado")

    def render(text, *args, **kwargs):
        calls.append(text)
        clock.return_value += .7
        return np.ones(200)

    def load():
        clock.return_value += 3
        return SimpleNamespace(render=render, hz=44100)

    def play(samples, rate, cancel, ready):
        clock.return_value += .2
        ready()
        clock.return_value += 9

    lab = lat.Lab(record=record, decode=decode, load=load, play=play, clock=clock)
    return lab, token, calls


def test_espera_desde_ultima_actividad_hasta_inicio_sin_duracion_de_audio(setup):
    lab, token, calls = setup
    history = []
    for i in range(5):
        r = lab.measure(None, token, Mock(), index=i)
        assert r.cold == (i == 0)
        assert r.loading == pytest.approx(3 if i == 0 else 0)
        assert (r.closing, r.whisper, r.synthesis, r.output) == pytest.approx((1.1, 2, .7, .2))
        assert r.wait == pytest.approx(7 if i == 0 else 4)
        history.append((r, "fluida"))
    assert tuple(calls) == lat.REPLIES and "reservado" not in str(calls)
    report = lat.summary(history)
    assert report.count("4.00 s · n=2") == 2 and "reservado" not in report
    history[-1] = replace(r, limit=True, wait=20), "privado"
    report = lat.summary(history)
    assert "4.00 s · n=1" in report and "límite" in report and "privado" not in report


@pytest.mark.parametrize("stage", ["antes", "record", "decode", "load", "play"])
def test_cancelacion_descarta_la_toma(setup, stage):
    lab, token, calls = setup
    if stage == "antes":
        token.set()
        lab.record = Mock()
    else:
        original = getattr(lab, stage)

        def cancel_after(*args, **kwargs):
            result = original(*args, **kwargs)
            token.set()
            return result

        setattr(lab, stage, cancel_after)
    with pytest.raises(CaptureCancelled):
        lab.measure(None, token, Mock(), index=0)
    if stage == "antes":
        lab.record.assert_not_called()
    if stage != "play":
        assert not calls


def test_silencio_no_sintetiza(setup):
    lab, token, calls = setup
    lab.record = Mock(return_value=Endpoint(None, 6, "sin actividad"))
    lab.decode = Mock()
    with pytest.raises(CaptureError, match="voz"):
        lab.measure(None, token, Mock(), index=0)
    lab.decode.assert_not_called()
    assert not calls


@pytest.mark.parametrize("error", [None, ValueError("datos privados")])
def test_sin_confirmacion_de_salida_no_hay_medida(setup, error):
    lab, token, _ = setup
    lab.play = Mock(side_effect=error)
    with pytest.raises(CaptureError) as exc:
        lab.measure(None, token, Mock(), index=0)
    assert "privados" not in str(exc.value)
    # Repetir no debe confundir una carga anterior con el primer arranque.
    lab.play = lambda data, hz, cancel, ready: ready()
    assert not lab.measure(None, token, Mock(), index=0).cold
