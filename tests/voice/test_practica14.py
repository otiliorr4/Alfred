"""La detección termina en pantalla. Pruebas con Tk oculto y entrada simulada."""
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.voice.llamada import Decision, Trial
from practica14 import Practica14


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
    app = Practica14(root, loader=Mock(), measure=run)

    def wait():
        limit = monotonic() + 5
        while app.job:
            root.update()
            assert monotonic() < limit and not errors
            sleep(.01)

    try:
        wait()
        run.assert_not_called()
        yield app, run, wait, copy
        assert not errors
    finally:
        app.close()


def test_ocho_tomas_y_un_solo_resultado_por_f8(window):
    app, run, wait, copy = window
    cases = (Decision.CALL, Decision.SIMILAR, Decision.MENTION, Decision.CALL,
             Decision.OTHER, Decision.CALL, Decision.QUIET, Decision.QUIET)
    for i, decision in enumerate(cases):
        run.return_value = Trial(decision, 2, 1)
        app.start.invoke()
        app.grabar()
        wait()
        assert "Micrófono cerrado" in app.state["text"]
        assert ("Nombre detectado" in app.phrase["text"]) == (i in (0, 3, 5))
        app.grabar()
        assert run.call_count == i+1
        app.ok.invoke()
    app.grabar()
    assert run.call_count == 8 and not app.job
    copy.assert_not_called()
    app.copy.invoke()
    report = copy.call_args.args[0]
    assert "detectadas 3/3" in report and "falsas activaciones 0/5" in report


def test_cancelar_omite_deteccion_tardia(window):
    app, run, wait, copy = window
    started = Event()

    def late(engine, cancel, emit):
        started.set()
        cancel.wait(3)
        return Trial(Decision.CALL, 2.4, 1.2)

    run.side_effect = late
    app.grabar()
    assert started.wait(2)
    app.stop.invoke()
    wait()
    assert app.current is None and not app.history and "Cancelado" in app.state["text"]
    copy.assert_not_called()
    run.assert_called_once()
