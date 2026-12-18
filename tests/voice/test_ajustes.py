"""Práctica 09 con modelo y micrófono simulados."""
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
from alfred.voice.ajustes import BLOCKS, CONTROL, GLOSSARY, PROFILES, compare, summary, tokens
from alfred.voice.capture import CaptureCancelled, CaptureError, NoActivity, trim
from alfred.voice.reconocer import NoTranscript


def test_recortes_compartidos_y_orden_rotatorio():
    loader = Mock()
    decode = Mock(return_value=SimpleNamespace(text="texto privado"))
    clips = [object() for _ in range(5)]
    results = compare(0, clips, Event(), Mock(), loader, decode)
    loader.assert_called_once()
    assert len(decode.call_args_list) == 15
    for i, clip in enumerate(clips):
        calls = decode.call_args_list[i*3:i*3+3]
        assert all(c.args[0] is loader.return_value and c.args[1] is clip for c in calls)
        options = [(c.kwargs["beam_size"], c.kwargs["hotwords"]) for c in calls]
        assert set(options) == {(3, None), (3, GLOSSARY), (1, GLOSSARY)}
        assert options[0] == list(PROFILES.values())[i % 3]
    assert "privado" not in summary({0: results})


def test_metricas_omisiones_y_terminos_extra():
    assert tokens("STM-32 ESP 32 5") == tokens("STM32 ESP32 cinco")
    assert tokens("字幕") and tokens("Alfredo") != tokens("Alfred")
    def decode(model, ref, stop, **options):
        if options["beam_size"] == 1:
            raise NoTranscript
        return SimpleNamespace(text=ref + (" MATLAB" if options["hotwords"] else ""))
    results = {i: compare(i, refs, Event(), Mock(), Mock(), decode)
               for i, (_, refs) in enumerate(BLOCKS[:2])}
    report = summary(results)
    assert report.count("Normal · WER 0.0%") == 2
    assert report.count("Rápido · WER 100.0%") == 2
    assert "términos 7/7" in report and "términos extra 5" in report
    assert "MATLAB" not in report


def test_control_separa_filtro_de_transcripcion_y_microfono_sin_senal():
    with pytest.raises(NoActivity):
        trim(np.tile([.001, -.001], 48000), 16000)
    with pytest.raises(CaptureError) as err:
        trim(np.zeros(96000), 16000)
    assert not isinstance(err.value, NoActivity)
    loader = Mock()
    with pytest.raises(ValueError):
        compare(0, [None]*5, Event(), Mock(), loader)
    with pytest.raises(ValueError):
        compare(CONTROL, [None], Event(), Mock(), loader)
    compare(CONTROL, [None, None], Event(), Mock(), loader)
    loader.assert_not_called()
    decode = Mock(side_effect=[NoTranscript, SimpleNamespace(text="secreto"), NoTranscript])
    result = compare(CONTROL, [None, object()], Event(), Mock(), loader, decode)
    report = summary({CONTROL: result})
    assert "secreto" not in report and "WER" not in report
    assert report.count("silencio filtrada") == 3
    assert report.count("teclado texto") == 1 and report.count("teclado sin texto") == 2


@pytest.mark.parametrize("at", [1, 15])
def test_cancelacion_entre_ajustes_y_al_final(at):
    stop = Event()
    def decode(*args, **kwargs):
        if mock.call_count == at:
            stop.set()
        return SimpleNamespace(text="tardío")
    mock = Mock(side_effect=decode)
    with pytest.raises(CaptureCancelled):
        compare(0, [object()]*5, stop, Mock(), Mock(), mock)
    assert mock.call_count == at


def test_cancelar_antes_de_cargar():
    stop, loader = Event(), Mock()
    with pytest.raises(CaptureCancelled):
        compare(0, [object()]*5, stop, lambda message: stop.set(), loader)
    loader.assert_not_called()


def test_ventana_tres_bloques(monkeypatch):
    tk = pytest.importorskip("tkinter")
    from practica09 import Practica09
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    faults = []
    root.report_callback_exception = lambda *exc: faults.append(exc)
    rec = Mock(side_effect=[NoActivity("Repite")] + [object()]*10 + [NoActivity(), object()])
    decode = Mock(return_value=SimpleNamespace(text="reservado"))
    def evaluate(*args):
        return compare(*args, loader=Mock(), decode=decode)
    app = Practica09(root, record=rec, evaluate=evaluate)
    def click(button):
        button.invoke()
        limit = monotonic()+5
        while app.job:
            root.update()
            assert monotonic() < limit
            sleep(.01)
        assert not faults
    try:
        rec.assert_not_called()
        click(app.start)
        assert not app.clips
        for block, (_, refs) in enumerate(BLOCKS):
            assert app.block == block
            for _ in refs:
                click(app.start)
            click(app.run)
            assert not app.clips and block in app.history
            if block != CONTROL:
                click(app.next)
        assert "Filtrada" in app.output.get("1.0", "end")
        clipboard = Mock()
        monkeypatch.setattr(root, "clipboard_clear", Mock())
        monkeypatch.setattr(root, "clipboard_append", clipboard)
        click(app.copy)
        report = clipboard.call_args.args[0]
        assert "reservado" not in report and report.count("Bloque ") == 3
    finally:
        app.close()
