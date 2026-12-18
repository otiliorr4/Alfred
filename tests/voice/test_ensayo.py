"""Práctica 10. El texto reconocido nunca se copia ni se despacha."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
from alfred.voice.ajustes import GLOSSARY
from alfred.voice.capture import CaptureCancelled
from alfred.voice.ensayo import PROMPTS, Trial, measure, summary
from alfred.voice.final_frase import Endpoint
from alfred.voice.reconocer import NoTranscript


def test_transcribir_solo_tras_cerrar_con_glosario_fijo():
    engine, stop = object(), Event()
    order = []
    clip = np.ones(16000)

    def record(token, progress):
        progress(.5, "espera")
        order.append("fin")
        return Endpoint(clip, 2.4, "pausa")

    def decode(model, audio, token, **options):
        assert model is engine and token is stop and audio is clip
        assert options == {"hotwords": GLOSSARY, "beam_size": 3}
        order.append("decode")
        return SimpleNamespace(text="Alfred, abre MATLAB.")

    trial = measure(engine, stop, lambda key, _: order.append(key), record, decode)
    assert order == ["progress", "fin", "closed", "decode"]
    assert trial.text == "Alfred, abre MATLAB." and trial.seconds == 2.4
    assert trial.total >= trial.inference >= 0


def test_distinguir_filtrado_de_omision_y_limite():
    record = Mock(return_value=Endpoint(None, 6, "sin actividad"))
    decode = Mock(side_effect=NoTranscript)
    trial = measure(object(), Event(), Mock(), record, decode)
    assert trial.inference is None and trial.text == ""
    decode.assert_not_called()
    record.return_value = Endpoint(np.ones(16000), 6, "límite")
    trial = measure(object(), Event(), Mock(), record, decode)
    assert trial.inference is not None and trial.text == "" and trial.reason == "límite"


@pytest.mark.parametrize("point", ["inicio", "captura", "cierre", "dictado"])
def test_cancelacion_en_cada_etapa(point):
    stop = Event()

    def record(*args):
        if point == "captura":
            stop.set()
        return Endpoint(np.ones(16000), 2, "pausa")

    def emit(key, value):
        if point == "cierre":
            stop.set()

    def late(*args, **kwargs):
        stop.set()
        return SimpleNamespace(text="tardío")

    if point == "inicio":
        stop.set()
    mic, decode = Mock(side_effect=record), Mock(side_effect=late)
    with pytest.raises(CaptureCancelled):
        measure(object(), stop, emit, mic, decode)
    assert mic.call_count == int(point != "inicio")
    assert decode.call_count == int(point == "dictado")


def test_resumen_excluye_texto_y_controles_de_las_medianas():
    history = [(Trial(p.phrase, "pausa", 2, 1, 3), "terminé") for p in PROMPTS if not p.control]
    history[1] = (Trial("Abre algo privado", "pausa", 4, 1, 5), "corte")
    history[5] = (Trial("No habrás", "pausa", 4, 1, 5), "duda")
    history.extend([(Trial("", "sin actividad", 6, None, 6), "terminé"),
                    (Trial("privado", "límite", 6, 2, 8), "terminé")])
    report = summary(history)
    assert "privado" not in report and "habrás" not in report
    assert "escucha 2.00 s" in report and "fijos 4.00 s" in report
    assert "última palabra no · «no» inicial no" in report
    assert "última palabra no · «no» inicial sí" in report
    assert "corte" in report and "duda" in report
    assert "Silencio · filtrada" in report and "Teclado · texto inesperado" in report
