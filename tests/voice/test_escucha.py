"""Segmentación y cierre de la entrada sin dispositivos ni esperas reales."""
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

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
    assert rows[0].duration == 1.90  # Incluye la pausa interna, no los márgenes.
    assert len(rows[0].audio) == (10+25+45+25+15)*320


def test_largo_no_convierte_cola_en_llamada():
    rows, gate = split([0]*70 + [1]*680 + [0]*60 + [1]*20 + [0]*55)
    assert len(rows) == 1 and rows[0].start == 16.2 and not gate.active
    assert gate.long_count == 1 and gate.long_frames == 680 + lab.QUIET


def test_desborde_se_cuenta_una_sola_vez_desde_el_inicio():
    rows, gate = split([0]*70 + ([1]*310 + [0]*50)*2 + [1]*400)
    assert not rows and gate.active
    assert gate.long_count == 3 and gate.long_frames == 1120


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


@pytest.mark.parametrize("device", [None, 7])
def test_abre_el_microfono_elegido_o_el_predeterminado(device):
    """Sin elegir, la llamada es la de siempre."""
    sd, cancel = fake_device(), Event()
    sd.InputStream.side_effect = lambda **options: cancel.set() or Mock()
    with patch.dict(sys.modules, {"sounddevice": sd}), pytest.raises(CaptureCancelled):
        lab.listen(cancel, Mock(), device=device)
    assert sd.InputStream.call_args.kwargs.get("device", "ninguno") == ("ninguno" if device is None else 7)
    assert sd.query_devices.call_args == (call(kind="input") if device is None else call(7))


@pytest.mark.parametrize("delay", [1.2, 2.2])
def test_arranque_lento_se_rechaza_al_inicio(delay):
    sd = fake_device()
    stream = sd.InputStream.return_value
    now = Mock(return_value=0)
    stream.start.side_effect = lambda: setattr(now, "return_value", delay)
    with patch.dict(sys.modules, {"sounddevice": sd}), patch.object(lab, "monotonic", now):
        with pytest.raises(CaptureError, match="arrancar"):
            lab.listen(Event(), Mock())
    stream.close.assert_called_once()


def test_timeout_despues_de_recibir_audio():
    sd = fake_device()
    stream = sd.InputStream.return_value
    now = Mock(return_value=0)

    def start():
        sd.InputStream.call_args.kwargs["callback"](np.ones((882, 1)), 882, None, False)

    def consume(*args):
        now.return_value = 2.2

    stream.start.side_effect = start
    with patch.dict(sys.modules, {"sounddevice": sd}), patch.object(lab, "monotonic", now):
        with pytest.raises(CaptureError, match="dejó de responder"):
            lab.listen(Event(), consume)
    stream.close.assert_called_once()


def test_callback_solo_encola_sin_esperar(monkeypatch):
    sd = fake_device()
    stream = sd.InputStream.return_value
    queue = Mock(spec=lab.Queue)
    cancel = Event()
    monkeypatch.setattr(lab, "Queue", Mock(return_value=queue))

    def start():
        sd.InputStream.call_args.kwargs["callback"](np.ones((882, 1)), 882, None, False)
        cancel.set()

    stream.start.side_effect = start
    with patch.dict(sys.modules, {"sounddevice": sd}), pytest.raises(CaptureCancelled):
        lab.listen(cancel, Mock())
    queue.put_nowait.assert_called_once()
    queue.put.assert_not_called()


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


def test_modo_breve_cierra_al_terminar_la_frase():
    sd = fake_device()
    stream = sd.InputStream.return_value
    def start():
        sd.InputStream.call_args.kwargs["callback"](np.ones((882, 1)), 882, None, False)
    stream.start.side_effect = start
    with patch.dict(sys.modules, {"sounddevice": sd}):
        assert lab.listen(Event(), Mock(return_value=True), single=True) == .02
    stream.close.assert_called_once_with(ignore_errors=False)


def test_modo_breve_limita_a_ocho_segundos():
    sd = fake_device()
    stream = sd.InputStream.return_value
    now = Mock(return_value=0)

    def start():
        sd.InputStream.call_args.kwargs["callback"](np.ones((882, 1)), 882, None, False)

    def consume(*args):
        now.return_value = 8
        with pytest.raises(sd.CallbackAbort):
            start()

    stream.start.side_effect = start
    with patch.dict(sys.modules, {"sounddevice": sd}), patch.object(lab, "monotonic", now):
        with pytest.raises(CaptureError, match="incompleta"):
            lab.listen(Event(), consume, single=True)
    stream.close.assert_called_once()


def test_nombre_de_entrada_no_abre_el_microfono_ni_falla():
    device = fake_device()
    device.query_devices.return_value = {"name": "Micrófono  (USB)"}
    with patch.dict(sys.modules, sounddevice=device):
        assert lab.input_name() == "Micrófono (USB)"
        device.query_devices.side_effect = RuntimeError("sin entrada")
        assert lab.input_name() == ""
    device.InputStream.assert_not_called()


def test_el_analisis_de_la_calibracion_es_optativo():
    levels = [0]*5 + [1]*20 + [0]*80
    assert split(levels)[0] == []  # Práctica 15, sin cambios.
    gate = lab.Segmenter(early=True)
    rows = [e for i, b in enumerate(blocks(levels)) if (e := gate.feed(b, i/50)) is not None]
    assert [(e.start, e.onset, e.duration) for e in rows] == [(.1, .1, .4)]
    assert gate.frames == 105 and not gate.pending


def tones(levels, rate=16000):
    """Tramas con la suma de tonos (hercios, dBFS eficaces)."""
    t = np.arange(rate // 50) / rate
    for parts in levels:
        yield sum(np.sqrt(2) * 10**(db/20) * np.sin(2*np.pi*hz*t) for hz, db in parts).astype("float32")


def run(levels, **options):
    gate = lab.Segmenter(**options)
    rows = [e for i, b in enumerate(tones(levels)) if (e := gate.feed(b, i/50)) is not None]
    return [(e.start, e.duration) for e in rows], gate


@pytest.mark.parametrize("rate", [16000, 44100, 48000])
def test_nivel_en_la_banda_de_voz(rate):
    def level(*parts):
        return lab.band_db(next(tones([parts], rate)))
    assert level((400, -30)) == pytest.approx(-30, abs=.1)
    assert level((400, -30), (50, -20)) == pytest.approx(-30, abs=.5)
    assert level((50, -30)) < -60 and lab.band_db(np.zeros(rate // 50)) == -120


def test_retumbo_grave_no_abre_ni_impide_cerrar():
    rumble, noise, voice = (50, -45), (400, -64), (400, -34)
    irregular = [[(50, -45 + 8*(i % 40 < 20)), noise] for i in range(60)]
    rows, gate = run(irregular + [[rumble, noise, voice]]*25 + irregular, early=True)
    assert rows == [(1.2, .5)] and not gate.active
    assert run(irregular*3, early=True)[0] == []


@pytest.mark.parametrize(("rise", "closes"), [(9, True), (18, False)])
def test_cierra_aunque_el_ruido_suba_despues_de_medirlo(rise, closes):
    quiet, loud, voice = [(400, -66)], [(400, -66 + rise)], [(400, -34 if closes else -40)]
    rows, gate = run([quiet]*60 + [voice]*25 + [loud]*60, early=True)
    assert (rows == [(1.2, .5)]) == closes and gate.active != closes
    # La práctica 15 conserva su regla de cierre.
    assert run([quiet]*60 + [voice]*25 + [loud]*60)[0] == []


def test_un_clic_fuerte_no_recorta_la_voz_que_sigue():
    quiet, click, voice = [(400, -66)], [(400, -8)], [(400, -36)]
    for before in (4, 8):  # También justo al abrir.
        rows, _ = run([quiet]*60 + [voice]*before + [click]*2 + [voice]*60 + [quiet]*60, early=True)
        assert rows == [(1.2, (before + 62) / 50)]
    # Un golpe anterior más largo tampoco fija el nivel de la frase siguiente.
    rows, _ = run([quiet]*60 + [click]*8 + [quiet]*60 + [voice]*60 + [quiet]*60, early=True)
    assert rows == [(1.2, .16), (2.56, 1.2)]


def test_la_practica_15_mide_toda_la_senal():
    hum = [[(50, -30)]]
    assert run(hum)[1].level == pytest.approx(-30, abs=.1) and run(hum, early=True)[1].level < -60
