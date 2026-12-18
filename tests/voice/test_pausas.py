"""Práctica 10B con datos ficticios y sin dispositivos."""
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
from alfred.voice.capture import CaptureCancelled
from alfred.voice.final_frase import Endpoint
from alfred.voice.pausas import GLOSSARY, OPTIONS, PROMPTS, measure, summary
from alfred.voice.reconocer import NoTranscript


def samples():
    short, full = np.ones(16000), np.ones(35000)
    return {ms: Endpoint(short if ms <= 800 else full, min(1 + ms/1000, 6),
                         "pausa" if ms < 6000 else "límite", ms <= 800) for ms in OPTIONS}


def test_una_lectura_por_recorte_y_referencia_privada():
    stop, engine = Event(), object()
    record = Mock(return_value=samples())
    decode = Mock(side_effect=[SimpleNamespace(text="No habrás"),
                               SimpleNamespace(text="No abras algo privado todavía.")])
    result = measure(engine, stop, Mock(), record, decode)
    record.assert_called_once()
    assert decode.call_count == 2
    for call in decode.call_args_list:
        assert call.args[0] is engine and call.args[2] is stop
        assert call.kwargs == {"beam_size": 3, "hotwords": GLOSSARY}
    assert result[600].text == result[800].text
    assert result[1000].text == result[6000].text
    report = summary([(result, None)])
    assert "privado" not in report and "habrás" not in report
    assert report.count("actividad posterior [1]") == 2
    assert report.count("final distinto [1]") == 2
    assert report.count("variante con h [1]") == 2
    assert report.count("«no» inicial 1/1") == 5


def test_omision_sin_reintento_y_fondo_sin_inferencia():
    decode = Mock(side_effect=NoTranscript)
    result = measure(object(), Event(), Mock(), Mock(return_value=samples()), decode)
    assert decode.call_count == 2 and all(not r.text for r in result.values())
    quiet = {ms: Endpoint(None, 6, "sin actividad") for ms in OPTIONS}
    rows = measure(object(), Event(), Mock(), Mock(return_value=quiet), decode)
    assert decode.call_count == 2 and all(not r.text for r in rows.values())
    assert "sin actividad detectada [1]" in summary([(rows, None)])


@pytest.mark.parametrize("where", ["inicio", "cierre", "primero", "último"])
def test_cancelacion_descarta_y_detiene(where):
    stop = Event()
    if where == "inicio":
        stop.set()

    def emit(key, value):
        if key == "closed" and where == "cierre":
            stop.set()

    def late(*args, **kwargs):
        if where == "primero" or decode.call_count == 2:
            stop.set()
        return SimpleNamespace(text="tardío")

    decode, record = Mock(side_effect=late), Mock(return_value=samples())
    with pytest.raises(CaptureCancelled):
        measure(object(), stop, emit, record, decode)
    assert record.call_count == int(where != "inicio")
    assert decode.call_count == {"inicio": 0, "cierre": 0, "primero": 1, "último": 2}[where]


def test_ventana_compara_cinco_tomas(monkeypatch):
    tk = pytest.importorskip("tkinter")
    from practica10b import Practica10B
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(exc)
    copy = Mock()
    monkeypatch.setattr(root, "clipboard_clear", Mock())
    monkeypatch.setattr(root, "clipboard_append", copy)
    record = Mock(return_value=samples())
    decode = Mock(return_value=SimpleNamespace(text="privado"))
    app = Practica10B(root, loader=Mock(), measure=lambda *args: measure(*args, record, decode))

    def wait():
        end = monotonic() + 5
        while app.job:
            root.update()
            assert not errors and monotonic() < end
            sleep(.01)
    try:
        wait()
        record.assert_not_called()
        assert not app.cut.winfo_manager() and not app.unsure.winfo_manager()
        for _ in PROMPTS:
            app.start.invoke()
            wait()
            assert "Referencia" in app.output.get("1.0", "end")
            assert app.ok["text"] == "Continuar"
            app.ok.invoke()
        assert record.call_count == len(PROMPTS) and not errors
        app.copy.invoke()
        assert "privado" not in copy.call_args.args[0]
        assert "1000 ms" in copy.call_args.args[0]
    finally:
        app.close()
