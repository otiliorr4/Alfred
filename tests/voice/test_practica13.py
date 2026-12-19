"""Prueba la ventana sin abrir audio, pantalla visible ni portapapeles real."""
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.voice.interrupcion import SCRIPT, Trial
from practica13 import Practica13


@pytest.fixture
def window(monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(exc)
    copy, run = Mock(), Mock()
    monkeypatch.setattr(root, "clipboard_clear", Mock())
    monkeypatch.setattr(root, "clipboard_append", copy)
    app = Practica13(root, loader=Mock(), run=run)

    def wait(until=lambda: app.job is None):
        limit = monotonic() + 4
        while not until():
            root.update()
            assert not errors and monotonic() < limit
            sleep(.01)

    wait()
    run.assert_not_called()
    try:
        yield app, run, wait, copy
    finally:
        if root.children:
            app.close()


def test_cinco_tomas_con_repeticion_y_sin_reapertura(window):
    app, run, wait, copy = window
    control = Trial(-50, -38, -35, None)
    voice = Trial(-50, -26, -35, 2.2)
    run.side_effect = [control, control, control, voice, control, voice]
    app.listen.invoke()
    wait()
    app.repeat.invoke()
    for i in range(5):
        app.copy.invoke()
        copy.assert_not_called()
        app.listen.invoke()
        assert "EN USO" in app.mic["text"]
        wait()
        assert "CERRADO" in app.mic["text"]
        assert len(app.history) == i + 1
    app.start()
    assert [c.args[1] for c in run.call_args_list] == [None, None, -38, -38, -38, -38]
    app.copy.invoke()
    text = copy.call_args.args[0]
    assert text.count("corte") == 2 and SCRIPT not in text


@pytest.mark.parametrize("close", [False, True])
def test_esc_o_cierre_descartan_toma_y_resultado_tardio(window, close):
    app, run, wait, _ = window
    finished = Event()

    def delayed(clip, reference, token, notify):
        notify("cue")
        if token.wait(3):
            finished.set()
        return Trial(-50, -38, -35, None)

    app.history = [Trial(-50, -38, -35, None)] * 2
    run.side_effect = delayed
    app.start()
    wait(lambda: "AHORA" in app.state["text"])
    app.start()
    if close:
        app.close()
    else:
        app.stop.invoke()
        wait()
    assert finished.wait(1) and len(app.history) == 2
    run.assert_called_once()


def test_error_de_dispositivo_no_expone_detalles(window):
    app, run, wait, _ = window
    run.side_effect = RuntimeError("nombre privado")
    app.start()
    wait()
    assert not app.history and "privado" not in app.state["text"]
    assert app.listen["state"] == "normal"
