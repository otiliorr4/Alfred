"""Dúplex simulado. Ninguna prueba abre el controlador de audio real."""
import sys
from threading import Event
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import interrupcion as lab


def device(levels, rate=44100, *, status=False, cancel_at=None):
    sd = Mock()
    sd.PortAudioError = type("PortAudioError", (Exception,), {})
    sd.CallbackAbort = type("Abort", (Exception,), {})
    sd.CallbackStop = type("Stop", (Exception,), {})
    sd.query_devices.return_value = {"default_samplerate": rate, "max_output_channels": 2, "hostapi": 0}
    output = []
    size = rate // 50
    tone = np.sin(np.arange(size) * 2 * np.pi * 400 / rate) * np.sqrt(2)

    def start():
        options = sd.Stream.call_args.kwargs
        assert options["blocksize"] == size and options["channels"] == (1, 2)
        try:
            for i, level in enumerate(levels):
                if cancel_at and i == cancel_at[0]:
                    cancel_at[1].set()
                data = (tone * 10 ** (level / 20)).astype("float32")[:, None]
                out = np.full((size, 2), np.nan, dtype="float32")
                output.append(out)
                options["callback"](data, out, size, None, status)
        except (sd.CallbackStop, sd.CallbackAbort):
            pass
        options["finished_callback"]()

    sd.Stream.return_value.start.side_effect = start
    return sd, output


def run(sd, cancel=None, rate=44100, reference=-38.):
    clip = np.full(rate * 4, .08, dtype="float32"), rate
    with patch.dict(sys.modules, {"sounddevice": sd}):
        return lab.measure(clip, reference, cancel or Event(), Mock())


@pytest.mark.parametrize("rate", [44100, 48000])
def test_calibracion_control_y_voz(rate):
    noise = [-55] * lab.BACKGROUND
    echo = [-38] * 200
    sd, output = device(noise + echo, rate)
    first = run(sd, rate=rate, reference=None)
    assert first.stopped_at is None and first.threshold == pytest.approx(-35)
    assert first.sustained == pytest.approx(-38)
    assert not np.any(output[:lab.BACKGROUND])
    assert np.allclose(output[lab.BACKGROUND:], .08)  # No se realimenta el micrófono.
    sd.Stream.return_value.close.assert_called_once()
    sd, output = device(noise + echo[:90] + [-25] * 10 + echo, rate)
    voice = run(sd, rate=rate, reference=first.sustained)
    assert voice.stopped_at == pytest.approx(1.92)
    assert not output[-1].any()
    assert len(output) < 240
    sd.Stream.return_value.close.assert_called_once()


def test_golpes_aislados_y_eco_no_cortan():
    sd, _ = device([-50] * lab.BACKGROUND + [-38, -38, -20, -38] * 50)
    assert run(sd).stopped_at is None


def test_nivel_de_fondo_limita_sensibilidad():
    sd, _ = device([-34] * lab.BACKGROUND + [-26] * 200)
    result = run(sd)
    assert result.threshold == pytest.approx(-24) and result.stopped_at is None


@pytest.mark.parametrize("level,status", [(-120, False), (-30, True), (float("nan"), False)])
def test_error_o_entrada_muda_no_producen_resultado(level, status):
    sd, _ = device([-44] * lab.BACKGROUND + [level] * 200, status=status)
    with pytest.raises(lab.TrialError):
        run(sd)
    sd.Stream.return_value.close.assert_called_once()


def test_esc_antes_y_durante():
    cancel = Event()
    sd, _ = device([-45] * 250, cancel_at=(65, cancel))
    cancel.set()
    with pytest.raises(InterruptedError):
        run(sd, cancel)
    sd.Stream.assert_not_called()
    cancel.clear()
    with pytest.raises(InterruptedError):
        run(sd, cancel)
    sd.Stream.return_value.close.assert_called_once()


def test_sin_respuesta_cierra_por_tiempo():
    sd, _ = device([])
    sd.Stream.return_value.start.side_effect = None
    with patch.object(lab, "monotonic", side_effect=[0, 20]), pytest.raises(TimeoutError):
        run(sd)
    sd.Stream.return_value.close.assert_called_once()


def test_frecuencia_alternativa_y_controlador_incompatible():
    sd, _ = device([])
    sd.check_output_settings.side_effect = [sd.PortAudioError(), None]
    assert lab._settings(sd) == (48000, 2)
    sd.query_devices.side_effect = [{"hostapi": 0}, {"hostapi": 1, "max_output_channels": 2}]
    with pytest.raises(lab.TrialError):
        run(sd)
    sd.Stream.assert_not_called()


def test_resumen_distingue_corte_antes_de_senal():
    control = lab.Trial(-50, -38, -35, None)
    hit = lab.Trial(-50, -25, -35, 1.2)
    text = lab.summary([control, control, hit])
    assert "antes de la señal" in text and lab.SCRIPT not in text
