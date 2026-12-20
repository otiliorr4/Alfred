"""Sesión con entrada controlada, sin abrir el micrófono ni usar pesos."""
from threading import Event, current_thread
from time import monotonic
from unittest.mock import Mock

import pytest

pytest.importorskip("numpy")
from alfred.voice import manos_libres as lab
from alfred.voice.capture import CaptureCancelled, CaptureError
from .test_escucha import blocks
from .test_reconocer import segment


def feed(consume, levels):
    for block in blocks(levels):
        consume(block, monotonic(), 16000)


def test_una_llamada_durante_el_calculo_y_saturacion_explicita():
    entered, release = Event(), Event()
    calls, emitted = [], []

    def decode(model, samples, token):
        calls.append(len(samples))
        entered.set()
        assert release.wait(3)
        return lab.Decision.CALL

    def source(cancel, consume):
        try:
            feed(consume, [0]*75 + [1]*20 + [0]*50)
            assert entered.wait(2)
            feed(consume, ([1]*20 + [0]*50)*2)
            assert len(calls) == 1
            return 6
        finally:
            release.set()

    report = lab.run(None, Event(), lambda k,v: emitted.append(k), source=source, decode=decode)
    assert report.busy == 1 and len(report.events) == len(calls) == 2
    assert not report.events[0].overlap and report.events[1].overlap
    assert "durante cálculo anterior" in lab.summary(report)
    assert emitted.index("closed") < emitted.index("result")
    assert report.ram_mib > 0 and report.cpu_seconds >= 0


def test_esc_durante_inferencia_descarta_tambien_la_cola():
    entered, emit, calls = Event(), Mock(), []

    def decode(model, samples, token):
        calls.append(1)
        entered.set()
        assert token.wait(3)
        return lab.Decision.CALL

    def source(cancel, consume):
        feed(consume, [0]*75 + [1]*20 + [0]*50)
        assert entered.wait(2)
        feed(consume, [1]*20 + [0]*50)
        cancel.set()
        return 5

    with pytest.raises(CaptureCancelled):
        lab.run(None, Event(), emit, source=source, decode=decode)
    assert len(calls) == 1
    assert not any(c.args[0] == "result" for c in emit.call_args_list)


def test_recortes_omitidos_y_privacidad(caplog):
    def source(cancel, consume):
        feed(consume, [0]*70+[1]*20+[0]*50+[1]*400+[0]*55+[1]*25)
        return 12.4

    engine = Mock()
    engine.transcribe.return_value = [segment("dato confidencial")], None
    emit = Mock()
    report = lab.run(engine, Event(), emit, source=source)
    assert report.long == 1 and report.partial and len(report.events) == 1
    assert report.events[0].decision is lab.Decision.OTHER
    assert "confidencial" not in lab.summary(report) + repr(emit.call_args_list) + caplog.text
    engine.transcribe.assert_called_once()


@pytest.mark.parametrize("fails", [False, True])
def test_avisa_del_cierre_antes_de_esperar_a_small(fails):
    entered, notified, late = Event(), Event(), Event()
    events = []

    def decode(model, samples, token):
        entered.set()
        if not notified.wait(2):
            late.set()
        return lab.Decision.CALL

    def source(cancel, consume):
        feed(consume, [0]*75 + [1]*20 + [0]*50)
        assert entered.wait(2)
        cancel.set()
        if fails:
            raise lab.CloseError
        raise CaptureCancelled

    def emit(key, value):
        if key != "progress":
            events.append(key)
            notified.set()

    with pytest.raises(lab.CloseError if fails else CaptureCancelled):
        lab.run(None, Event(), emit, source=source, decode=decode)
    assert events == ["unconfirmed" if fails else "closed"]
    assert not late.is_set()


def test_senal_nula_no_se_cuenta_como_control_correcto():
    def source(cancel, consume):
        for block in blocks([0]*80):
            consume(block*0, monotonic(), 16000)
        return 1.6

    with pytest.raises(CaptureError, match="señal"):
        lab.run(None, Event(), Mock(), source=source)


def test_puntuacion_usa_inicio_sin_duplicar_y_cuenta_extras():
    events = tuple(lab.Observation(t, lab.Decision.CALL, 3, 2, False)
                   for t in (4.5, 6.0, 12, 34, 35.7, 54))
    report = lab.Report(60, events, 0, 0, False, 9, 1.5, 310, -50, -40, 0)
    text = lab.summary(report)
    assert "llamadas 4/4" in text and "activaciones extra 2" in text
    assert "3.00 s" in text
    assert lab.instruction(35) == "Guarda silencio"
    assert "Segunda" in lab.instruction(35.5)
    assert "ASDF" in lab.instruction(25)


def test_ruido_hasta_el_final_no_se_confunde_con_un_parcial():
    def source(cancel, consume):
        feed(consume, [0]*500 + [1]*2500)
        return 60

    decode = Mock()
    report = lab.run(None, Event(), Mock(), source=source, decode=decode)
    decode.assert_not_called()
    assert report.long == 1 and not report.partial
    assert "tramos largos · 50.00 s" in lab.summary(report)


def test_voz_en_calibracion_deja_evidencia_del_umbral():
    def source(cancel, consume):
        feed(consume, [0]*5 + [1]*35 + [0]*60 + ([1]*30+[0]*50)*4)
        return 8.4

    report = lab.run(None, Event(), Mock(), source=source, decode=Mock())
    assert not report.events and report.threshold == pytest.approx(report.background + 10)
    assert "Fondo -24.9 dBFS · umbral -14.9 dBFS" in lab.summary(report)
    assert "Ningún recorte" in lab.summary(report)


def test_espera_desde_ultima_actividad_y_cpu_del_equipo(monkeypatch):
    def source(cancel, consume):
        for i, block in enumerate(blocks([0]*80 + [1]*20 + [0]*50)):
            consume(block, (i+1)/50, 16000)
        return 3

    # Separa los relojes de captura e inferencia sin depender del planificador.
    owner = current_thread()
    times = iter([0, 3])
    calculation = iter([3.2, 4.8])
    monkeypatch.setattr(lab, "monotonic", lambda: next(times if current_thread() is owner else calculation))
    monkeypatch.setattr(lab, "process_time", Mock(side_effect=[10, 13]))
    monkeypatch.setattr(lab.psutil, "cpu_count", lambda: 8)
    report = lab.run(None, Event(), Mock(), source=source, decode=Mock(return_value=lab.Decision.CALL))
    assert report.cpu_percent == pytest.approx(12.5)
    assert report.events[0].latency == pytest.approx(2.8)
    assert report.events[0].calculation == pytest.approx(1.6)
