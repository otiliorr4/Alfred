"""Reloj y audio simulados. No requiere modelos ni dispositivos."""
from threading import Event
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import continuidad as lab


@pytest.mark.parametrize("split", [False, True])
def test_mismo_guion_y_segunda_sintesis_durante_la_primera_salida(split):
    model, cancel = Mock(hz=100), Event()
    second_started, release = Event(), Event()
    calls, plays = [], []
    clock = Mock(return_value=0.)

    def render(text, rng, *, cancel):
        calls.append(text)
        if text == lab.SECOND:
            second_started.set()
            assert release.wait(2)
        else:
            clock.return_value += 1
        return np.ones(200)

    def play(samples, rate, token, ready):
        assert rate == 100 and len(samples) == 200
        assert not plays or release.is_set()
        plays.append(samples)
        clock.return_value += .1
        ready()
        if split and len(plays) == 1:
            assert second_started.wait(2)
            release.set()
        clock.return_value += 2

    model.render.side_effect = render
    result = lab.measure(model, split, cancel, play=play, clock=clock)
    assert " ".join(calls) == lab.SCRIPT
    assert len(plays) == len(calls) == (2 if split else 1)
    assert result.start == pytest.approx(1.1)
    assert result.total == pytest.approx(5.2 if split else 3.1)
    if split:
        assert result.gap == pytest.approx(.1)
    else:
        assert result.gap is None


def test_esc_durante_la_segunda_sintesis_descarta_incluso_un_resultado_tardio():
    model, cancel, started = Mock(hz=100), Event(), Event()

    def render(text, rng, *, cancel):
        if text == lab.SECOND:
            started.set()
            assert cancel.wait(2)
        return np.ones(100)

    def play(samples, hz, token, ready):
        ready()
        assert started.wait(2)
        token.set()

    model.render.side_effect = render
    output = Mock(side_effect=play)
    with pytest.raises(InterruptedError):
        lab.measure(model, True, cancel, play=output)
    output.assert_called_once()
    assert model.render.call_count == 2


def test_esc_antes_de_la_salida():
    cancel, model, play = Event(), Mock(), Mock()
    cancel.set()
    with pytest.raises(InterruptedError):
        lab.measure(model, True, cancel, play=play)
    model.render.assert_not_called()
    play.assert_not_called()


def test_fallo_segunda_oracion_no_inicia_su_salida():
    model = Mock(hz=100)
    model.render.side_effect = [np.ones(100), ValueError("fallo")]
    play = Mock(side_effect=lambda samples, rate, token, ready: ready())
    with pytest.raises(ValueError):
        lab.measure(model, True, Event(), play=play)
    play.assert_called_once()


@pytest.mark.parametrize("split", [False, True])
def test_sin_senal_de_inicio_no_se_inventa_medicion(split):
    model = Mock(hz=100)
    model.render.return_value = np.ones(100)
    with pytest.raises(RuntimeError):
        lab.measure(model, split, Event(), play=Mock())
    model.render.assert_called_once()
