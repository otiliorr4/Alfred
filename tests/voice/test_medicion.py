"""Pruebas de la práctica 08 con dictado y dispositivos simulados."""
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
from alfred.voice.capture import CaptureCancelled
from alfred.voice.medicion import BLOCKS, compare, errors, summary, words
from alfred.voice.reconocer import NoTranscript


def test_normalizacion_y_distancia():
    assert words("¿QUÉ hora? A las 9.") == words("que hora a las nueve")
    assert words("año") != words("ano")
    assert errors(words("Alfred qué hora es"), words("al flow hora es")) == 2
    assert errors([], words("dos palabras")) == 2
    assert errors(words("qué hora es"), []) == 3


def test_misma_toma_omisiones_y_resumen_sin_textos():
    clips = [object() for _ in range(5)]
    seen = []
    def decode(model, clip, stop):
        seen.append(clip)
        if clip is clips[2]:
            raise NoTranscript
        return SimpleNamespace(text="texto privado")
    result = compare(0, clips, Event(), Mock(), Mock(), decode)
    assert seen == clips + clips
    assert result["Small"].edits[2] == len(words(BLOCKS[0][1][2]))
    report = summary({0: result})
    assert "privado" not in report and "Small" in report and "Base" in report
    assert "0/5" in report


def test_cancelacion_no_inicia_el_segundo_modelo():
    stop = Event()
    loader = Mock()
    def decode(*args):
        stop.set()
        return SimpleNamespace(text="")
    with pytest.raises(CaptureCancelled):
        compare(1, [object()] * 5, stop, Mock(), loader, decode)
    loader.assert_called_once()
    assert loader.call_args.args[0].name == "whisper-small"


def test_ventana_practica(monkeypatch):
    tk = pytest.importorskip("tkinter")
    from practica08 import Practica
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    exceptions = []
    root.report_callback_exception = lambda *a: exceptions.append(a)
    def fake_decode(*args):
        return SimpleNamespace(text="privado")
    def evaluate(*args):
        return compare(*args, loader=Mock(), decode=fake_decode)
    rec = Mock(return_value=np.zeros(16000, np.float32))
    app = Practica(root, record=rec, evaluate=evaluate)
    def wait():
        limit = monotonic() + 5
        while app.job:
            root.update()
            assert not exceptions and monotonic() < limit
            sleep(.01)
    try:
        rec.assert_not_called()
        app.start.invoke()
        app.cancel()
        wait()
        assert not app.clips
        app.grabar()
        wait()
        app.undo.invoke()
        assert not app.clips
        for _ in range(5):
            app.start.invoke()
            wait()
        assert len(app.clips) == 5
        app.grabar()
        assert not app.job
        app.run.invoke()
        wait()
        assert not app.clips and len(app.history) == 1
        assert "privado" in app.output.get("1.0", "end")
        clipboard = Mock()
        monkeypatch.setattr(root, "clipboard_clear", Mock())
        monkeypatch.setattr(root, "clipboard_append", clipboard)
        app.copy.invoke()
        assert "privado" not in clipboard.call_args.args[0]
        app.next.invoke()
        assert app.block == 1 and not exceptions
    finally:
        app.close()
