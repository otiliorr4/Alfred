"""Segmentación y cierre de la entrada sin dispositivos ni esperas reales."""
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import escucha as lab
from alfred.voice.capture import CaptureCancelled, CaptureError


def blocks(levels, rate=16000):
    tone = np.sin(2*np.pi*400*np.arange(rate//50)/rate).astype("float32")
    for high in levels:
        yield tone * (.08 if high else .001)


def split(levels):
    gate = lab.Segmenter()
    items = [gate.feed(block, i / 50) for i, block in enumerate(blocks(levels))]
    return [e for e in items if e is not None], gate


def test_pausa_breve_no_separa_mencion_y_no_repite():
    rows, gate = split([0]*100 + [1]*25 + [0]*45 + [1]*25 + [0]*100)
    assert len(rows) == 1 and not gate.active
    assert rows[0].start == rows[0].onset == 2
    assert rows[0].last_active == 3.88
    assert len(rows[0].audio) == (10+25+45+25+15)*320


def test_largo_no_convierte_cola_en_llamada():
    rows, gate = split([0]*70 + [1]*680 + [0]*60 + [1]*20 + [0]*55)
    assert len(rows) == 2 and rows[0].audio is None
    assert rows[1].audio is not None and not gate.active


def test_sin_apertura_por_golpes_y_no_se_completa_al_final():
    rows, gate = split([0]*60 + [0, 0, 1, 1, 1]*40 + [0]*55 + [1]*20)
    assert not rows and gate.active


def test_rechaza_muestras_invalidas():
    with pytest.raises(CaptureError):
        lab.Segmenter().feed(np.full(320, np.nan), 0)


def fake_device():
    return SimpleNamespace(query_devices=Mock(return_value={"default_samplerate": 44100}),
                           InputStream=Mock(), CallbackStop=type("Stop", (Exception,), {}),
                           CallbackAbort=type("Abort", (Exception,), {}))


@pytest.mark.parametrize("action", ["cancel", "status", "wrong_size", "overflow", "timeout", "consumer"])
def test_cierra_en_cancelacion_y_fallos(action):
    sd, cancel = fake_device(), Event()
    stream = sd.InputStream.return_value
    now = Mock(return_value=0)

    def start():
        callback = sd.InputStream.call_args.kwargs["callback"]
        if action == "timeout":
            now.return_value = 3
            return
        try:
            for _ in range(51 if action == "overflow" else 1):
                callback(np.ones((882, 1)), 12 if action == "wrong_size" else 882, None, action == "status")
            if action == "cancel":
                cancel.set()
        except sd.CallbackAbort:
            pass

    stream.start.side_effect = start
    consume = Mock(side_effect=CaptureError)
    with patch.dict(sys.modules, {"sounddevice": sd}), patch.object(lab, "monotonic", now):
        with pytest.raises(CaptureCancelled if action == "cancel" else CaptureError):
            lab.listen(cancel, consume)
    stream.close.assert_called_once()
    assert consume.call_count == int(action == "consumer")


def test_no_abre_si_se_cancela_antes():
    sd, cancel = fake_device(), Event()
    cancel.set()
    with patch.dict(sys.modules, {"sounddevice": sd}), pytest.raises(CaptureCancelled):
        lab.listen(cancel, Mock())
    sd.InputStream.assert_not_called()


def test_cierre_sin_confirmar_incluso_al_cancelar():
    sd, cancel = fake_device(), Event()
    stream = sd.InputStream.return_value
    stream.start.side_effect = cancel.set
    stream.close.side_effect = RuntimeError("detalle privado")
    with patch.dict(sys.modules, {"sounddevice": sd}), pytest.raises(lab.CloseError) as caught:
        lab.listen(cancel, Mock())
    assert "privado" not in str(caught.value)
    stream.close.assert_called_once_with(ignore_errors=False)


def test_control_independiente_del_reloj_y_limite_de_audio():
    sd = fake_device()
    stream = sd.InputStream.return_value
    now = Mock(return_value=0)

    def start():
        now.return_value = 60
        callback = sd.InputStream.call_args.kwargs["callback"]
        with pytest.raises(sd.CallbackAbort):
            callback(np.ones((882, 1)), 882, None, False)

    stream.start.side_effect = start
    with patch.dict(sys.modules, {"sounddevice": sd}), patch.object(lab, "monotonic", now):
        with pytest.raises(CaptureError, match="incompleta"):
            lab.listen(Event(), Mock())
    stream.close.assert_called_once()


def test_una_entrada_hasta_el_tope_aunque_el_reloj_no_avance():
    sd = fake_device()
    stream = sd.InputStream.return_value
    block = np.ones((882, 1), dtype="float32")
    output = []

    def push():
        sd.InputStream.call_args.kwargs["callback"](block, len(block), None, False)

    def consume(samples, received, rate):
        output.append(rate)
        if len(output) == lab.FRAMES-1:
            with pytest.raises(sd.CallbackStop):
                push()
        elif len(output) < lab.FRAMES:
            push()

    stream.start.side_effect = push
    with patch.dict(sys.modules, {"sounddevice": sd}), patch.object(lab, "monotonic", return_value=1):
        assert lab.listen(Event(), consume) == 60
    assert output == [44100] * 3000
    sd.InputStream.assert_called_once()
    stream.close.assert_called_once()
