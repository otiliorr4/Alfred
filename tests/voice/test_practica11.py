"""Recorrido de la ventana sin dispositivos, pesos ni portapapeles reales."""
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.voice.latencia import Trial
from practica11 import Practica11


def test_cinco_tomas_repeticion_y_resumen(monkeypatch, caplog):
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
    indices = []

    def measure(engine, cancel, emit, *, index):
        indices.append(index)
        emit("progress", (.5, "espera"))
        emit("closed", 3)
        emit("status", "Preparando")
        return Trial("texto reservado", 3, False, False, 1, 2, 0, .5, .1, 3.6)

    app = Practica11(root, loader=Mock(), lab=Mock(measure=measure))

    def wait():
        limit = monotonic() + 5
        while app.job:
            root.update()
            assert not errors and monotonic() < limit
            sleep(.01)

    try:
        wait()
        for button in (app.repeat, app.ok, app.cut, app.unsure, app.ok, app.cut):
            app.start.invoke()
            wait()
            assert app.current and "reservado" in app.output.get("1.0", "end")
            button.invoke()
        app.grabar()
        assert indices == [0, 0, 1, 2, 3, 4] and not app.job
        assert [v for _, v in app.history] == ["fluida", "aceptable", "lenta", "fluida", "aceptable"]
        copy.assert_not_called()
        app.copy.invoke()
        report = copy.call_args.args[0]
        assert "Práctica 11" in report and "reservado" not in report + caplog.text
        assert not errors
    finally:
        app.close()
