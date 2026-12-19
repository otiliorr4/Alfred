"""Ventana oculta con salida y portapapeles simulados."""
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.voice.continuidad import Trial
from practica12 import Practica12


def test_esc_error_repeticion_y_cuatro_escuchas(monkeypatch, caplog):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    errors, modes = [], []
    root.report_callback_exception = lambda *exc: errors.append(exc)
    copy = Mock()
    monkeypatch.setattr(root, "clipboard_clear", Mock())
    monkeypatch.setattr(root, "clipboard_append", copy)
    entered = Event()

    def session(model, split, cancel):
        modes.append(split)
        if len(modes) == 1:
            entered.set()
            cancel.wait(3)
        if len(modes) == 2:
            raise RuntimeError("dato reservado")
        return Trial(split, 1 if split else 2, .05 if split else None, 7)

    app = Practica12(root, loader=Mock(), run=session)

    def wait():
        limit = monotonic() + 5
        while app.job:
            root.update()
            assert not errors and monotonic() < limit
            sleep(.01)

    try:
        wait()
        assert not modes
        app.listen.invoke()
        assert entered.wait(2)
        app.start()
        app.stop.invoke()
        wait()
        assert not app.result and not app.history and len(modes) == 1
        app.listen.invoke()
        wait()
        assert not app.result and "dato reservado" not in caplog.text + app.state["text"]
        for i in range(4):
            app.listen.invoke()
            wait()
            app.start()
            assert app.result and "mediana" not in app.detail.get("1.0", "end")
            app.copy.invoke()
            copy.assert_not_called()
            app.ratings[i % 3].invoke()
        app.start()
        assert modes[:3] == [modes[0]] * 3 and modes[2:] == list(app.order)
        assert modes[2] == modes[5] != modes[3] == modes[4]
        app.copy.invoke()
        report = copy.call_args.args[0]
        assert report.count("mediana") == report.count("hueco estimado") == 2
        assert "Pausa rara" in report and "Corte" in report
        assert not errors
    finally:
        app.close()
