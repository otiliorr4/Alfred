"""Activación por nombre sin modelos, red ni entrada de audio real."""
from threading import Event
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import llamada as lab
from alfred.voice.capture import CaptureCancelled
from alfred.voice.final_frase import Endpoint
from .test_reconocer import segment


@pytest.mark.parametrize("text", ["Alfred", "¿Alfred?", "  ¡ALFRED!  ", "Alfred.", "alfred…"])
def test_nombre_aislado(text):
    assert lab.classify(text) is lab.Decision.CALL


@pytest.mark.parametrize("text", ["Alfredo", "Alfreda", "Alfred llegó temprano.", "Oye, Alfred",
                                  "No, Alfred", "Alfred, abre MATLAB", "Alfred Alfred", "Alfred2",
                                  "Alfred\u200b", "Al fred", "al flow", "alfréd", "", " "])
def test_rechaza_nombres_parecidos_menciones_y_ordenes(text):
    assert lab.classify(text) is not lab.Decision.CALL


def recording():
    return Mock(return_value=Endpoint(np.ones(16000), 2.4, "pausa"))


@pytest.mark.parametrize("segments,decision", [
    ([segment("Alfred.")], lab.Decision.CALL),
    ([segment("Alfredo.")], lab.Decision.SIMILAR),
    ([segment("Alfred"), segment("vino a casa")], lab.Decision.MENTION),
    ([segment("Alfred"), segment("abre", confidence=-2)], lab.Decision.UNCLEAR),
    ([segment("No", silence=.9), segment("Alfred")], lab.Decision.UNCLEAR),
    ([segment("Alfred", confidence=-2)], lab.Decision.UNCLEAR),
    ([], lab.Decision.UNCLEAR),
])
def test_toma_completa_sin_pistas_y_sin_descartar_palabras_dudosas(segments, decision):
    engine, emit, record = Mock(), Mock(), recording()
    engine.transcribe.return_value = (segments, None)
    trial = lab.measure(engine, Event(), emit, record)
    assert trial.decision is decision
    assert "hotwords" not in engine.transcribe.call_args.kwargs
    assert record.call_args.kwargs["silence"] == 1.0
    emit.assert_called_once_with("closed", 2.4)


@pytest.mark.parametrize("audio,reason,decision", [
    (None, "sin actividad", lab.Decision.QUIET),
    (np.ones(16000), "límite", lab.Decision.LIMIT),
])
def test_sin_actividad_o_toma_truncada_no_transcribe(audio, reason, decision):
    engine = Mock()
    trial = lab.measure(engine, Event(), Mock(), Mock(return_value=Endpoint(audio, 6, reason)))
    assert trial.decision is decision and not trial.detected and trial.calculation is None
    engine.transcribe.assert_not_called()


def test_cancelar_al_cerrar_o_durante_el_reconocimiento():
    engine, token = Mock(), Event()
    with pytest.raises(CaptureCancelled):
        lab.measure(engine, token, lambda *_: token.set(), recording())
    engine.transcribe.assert_not_called()
    token.clear()

    def late():
        token.set()
        yield segment("Alfred")

    engine.transcribe.return_value = late(), None
    with pytest.raises(CaptureCancelled):
        lab.measure(engine, token, Mock(), recording())


def test_resumen_distingue_fallos_y_no_conserva_dictado(caplog):
    engine = Mock()
    engine.transcribe.return_value = ([segment("dato reservado")], None)
    trial = lab.measure(engine, Event(), Mock(), recording())
    call = lab.Trial(lab.Decision.CALL, 2.4, 1.7)
    history = [(t, "reservado") for t in (trial, call, trial, call, trial, call, trial, trial)]
    report = lab.summary(history)
    assert "detectadas 2/3" in report and "falsas activaciones 1/5" in report
    assert "reservado" not in report + repr(trial) + caplog.text
