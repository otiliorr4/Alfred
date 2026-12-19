"""Compara detecciones sobre la misma señal sin micrófono ni modelos."""
import sys
from threading import Event
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import filtro_voz as vad
from alfred.voice import interrupcion as live
from .test_interrupcion import device


@pytest.mark.parametrize("rate", [44100, 48000])
@pytest.mark.parametrize("speech", [True, False])
def test_misma_toma_sin_corte_y_silero_solo_despues_de_cerrar(rate, speech):
    levels = [-60] * live.BACKGROUND + [-43] * 90 + [-25] * 110
    fake, blocks = device(levels, rate)
    clip = np.full(rate * 4, .08, dtype="float32"), rate
    inputs = []

    def predict(samples):
        fake.Stream.return_value.close.assert_called_once()
        inputs.append(samples)
        assert samples.dtype == np.float32 and samples.size % 512 == 0
        return np.full(samples.size // 512, float(speech))

    with patch.dict(sys.modules, {"sounddevice": fake}):
        result = vad.measure((clip, predict), -43, Event(), Mock())
    assert len(blocks) == len(levels) and np.allclose(blocks[-1], .08)
    assert len(inputs) == 1 and not inputs[0].any()
    assert result.level.stopped_at == 1.92
    assert result.level.consecutive_at == 1.96
    assert result.filtered == (1.92 if speech else None)
    assert result.speech_fraction == float(speech)


def test_no_anticipa_ventanas_futuras_ni_reutiliza_un_pico_pasado():
    level = live.Trial(-60, -25, -40, .16)
    audio = np.zeros(16000, dtype="float32")
    hits = np.zeros(50, dtype=bool)
    hits[7] = True  # 160 ms. Solo han terminado cinco ventanas de Silero.
    scores = np.zeros(32)
    scores[4:6] = .9  # La segunda termina a los 192 ms.
    model = Mock(return_value=scores)
    assert vad.compare(level, audio, 16000, hits, Event(), vad=model).filtered is None
    hits[8:10] = True
    r = vad.compare(level, audio, 16000, hits, Event(), vad=model)
    assert r.filtered == .20
    assert "6/8 + VAD 0.20 s" in vad.summary([r, r])


def test_rafaga_discontinua_no_pasa_ocho_de_ocho():
    levels = [-60] * live.BACKGROUND + [-25, -25, -25, -43] * 50
    fake, _ = device(levels)
    clip = np.ones(4 * 44100, dtype="float32"), 44100
    with patch.dict(sys.modules, {"sounddevice": fake}):
        r = vad.measure((clip, lambda x: np.ones(len(x)//512)), -43, Event(), Mock())
    assert r.level.stopped_at == r.filtered == .16
    assert r.level.consecutive_at is None
    assert "8/8 sin corte" in vad.summary([r, r])


def test_error_o_cancelacion_no_acepta_una_toma_incompleta():
    fake, _ = device([-45] * live.BACKGROUND + [-25] * 30)
    clip = np.ones(4 * 44100, dtype="float32"), 44100
    model = Mock()
    with patch.dict(sys.modules, {"sounddevice": fake}), pytest.raises(live.TrialError):
        vad.measure((clip, model), -43, Event(), Mock())
    model.assert_not_called()


def test_esc_durante_analisis_descarta_el_resultado():
    cancel = Event()
    fake, _ = device([-45] * 240)
    clip = np.ones(4 * 44100, dtype="float32"), 44100

    def late(data):
        cancel.set()
        return np.ones(len(data) // 512)

    with patch.dict(sys.modules, {"sounddevice": fake}), pytest.raises(InterruptedError):
        vad.measure((clip, late), -43, cancel, Mock())
    fake.Stream.return_value.close.assert_called_once()


@pytest.mark.parametrize("invalid", [np.ones(1), np.full(32, np.nan), np.full(32, 1.1)])
def test_resultados_invalidos_se_rechazan(invalid):
    with pytest.raises(live.TrialError):
        vad.compare(live.Trial(-60, -25, -40, .16), np.ones(16000), 16000,
                    np.ones(50), Event(), vad=Mock(return_value=invalid))
