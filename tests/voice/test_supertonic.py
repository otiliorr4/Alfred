"""Pruebas deterministas del motor sin cargar pesos ni acceder a la red."""
from threading import Event
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("onnxruntime")
from alfred.voice import supertonic as tts


@pytest.fixture
def motor(monkeypatch):
    style = {"data": [1.0], "dims": [1]}
    config = {"ae": {"sample_rate": 100, "base_chunk_size": 4},
              "ttl": {"chunk_compress_factor": 2, "latent_dim": 3}}
    files = {"onnx/tts.json": config, "onnx/unicode_indexer.json": list(range(1024)),
             "voice_styles/M5.json": {"style_dp": style, "style_ttl": style}}
    monkeypatch.setattr(tts, "verify", lambda *a: True)
    monkeypatch.setattr(tts, "_read", files.__getitem__)
    monkeypatch.setattr(tts.ort, "InferenceSession", lambda *a, **kw: Mock())
    engine = tts.Spanish()
    engine.pipeline["duration_predictor"].run.return_value = [np.array([1.0])]
    engine.pipeline["text_encoder"].run.return_value = [np.ones(2)]
    engine.pipeline["vector_estimator"].run.side_effect = lambda _, data: [data["noisy_latent"]]
    engine.pipeline["vocoder"].run.return_value = [np.ones(104)]
    return engine


def test_integridad_antes_de_abrir_onnx(monkeypatch):
    monkeypatch.setattr(tts, "verify", lambda *a: False)
    monkeypatch.setattr(tts.ort, "InferenceSession", Mock(side_effect=AssertionError))
    with pytest.raises(ValueError):
        tts.Spanish()


def test_duracion_y_bloques(motor):
    y = motor.render("¿Qué tal?", np.random.default_rng(1), cancel=Event(), speed=1)
    assert y.shape == (100,)
    vector = motor.pipeline["vector_estimator"].run
    assert vector.call_count == 10
    assert vector.call_args.args[1]["noisy_latent"].shape == (1, 6, 13)


def test_cancelacion_entre_pasos_no_llama_al_vocoder(motor):
    stop = Event()
    def cancelar(_, data):
        stop.set()
        return [data["noisy_latent"]]
    motor.pipeline["vector_estimator"].run.side_effect = cancelar
    with pytest.raises(InterruptedError):
        motor.render("Hola", np.random.default_rng(1), cancel=stop)
    motor.pipeline["vocoder"].run.assert_not_called()


def test_rechaza_duracion_excesiva_y_muestras_no_finitas(motor):
    with pytest.raises(ValueError):
        motor.render("Hola", np.random.default_rng(1), cancel=Event(), speed=.01)
    motor.pipeline["vocoder"].run.return_value = [np.array([np.nan])]
    with pytest.raises(ValueError):
        motor.render("Hola", np.random.default_rng(1), cancel=Event())
