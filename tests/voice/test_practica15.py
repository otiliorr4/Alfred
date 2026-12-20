"""Interfaz oculta. Sin entrada física, portapapeles, red ni pesos."""
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.voice.escucha import CloseError
from alfred.voice.llamada import Decision
from alfred.voice.manos_libres import Observation, Report
from practica15 import Practica15

CALL = Observation(4.2, Decision.CALL, 2.7, 1.7, False)
REPORT = Report(60, (CALL,), 0, 0, False, 20, 2, 300, -50, -40, 0)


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
    app = Practica15(root, loader=Mock(), session=run)

    def wait(ready=lambda: not app.job):
        limit = monotonic() + 5
        while not ready():
            root.update()
            assert monotonic() < limit and not errors
            sleep(.01)

    try:
        wait()
        run.assert_not_called()
        assert "CERRADO" in app.mic["text"]
        yield app, run, wait, copy
        assert not errors
    finally:
        app.close()


def test_inicio_unico_indicador_y_ultimo_resultado_tras_cierre(window):
    app, run, wait, copy = window
    finish = Event()

    def session(engine, token, emit):
        emit("progress", (4.2, False))
        assert finish.wait(3)
        emit("closed", None)
        emit("result", CALL)
        return REPORT

    run.side_effect = session
    app.listen.invoke()
    app.start()
    try:
        wait(lambda: "AHORA" in app.prompt["text"])
        assert "ACTIVO" in app.mic["text"]
        app.copy.invoke()
        copy.assert_not_called()
    finally:
        finish.set()
    wait()
    run.assert_called_once()
    assert app.detected == 1 and "CERRADO" in app.mic["text"]
    app.copy.invoke()
    assert "llamadas 1/4" in copy.call_args.args[0]


@pytest.mark.parametrize("action", ["cancel", "unmap", "timeout", "close"])
def test_descarta_respuesta_posterior_a_cancelacion(window, action):
    app, run, wait, copy = window
    entered = Event()

    def late(engine, token, emit):
        entered.set()
        token.wait(3)
        emit("result", CALL)
        return REPORT

    run.side_effect = late
    app.start()
    assert entered.wait(2)
    token = app.job
    if action == "timeout":
        app.deadline = 0
    elif action == "unmap":
        app.root.event_generate("<Unmap>")
    elif action == "close":
        app.close()
        wait(lambda: app.closed)
    else:
        app.stop.invoke()
    if not app.closed:
        wait()
        assert "cancelada" in app.prompt["text"]
        app.copy.invoke()
    assert token.is_set() and app.report is None and app.detected == 0
    copy.assert_not_called()
    run.assert_called_once()


def test_cierre_no_confirmado_impide_reapertura(window):
    app, run, wait, copy = window

    def failed(engine, token, emit):
        token.set()
        raise CloseError

    run.side_effect = failed
    app.start()
    wait()
    assert "SIN CONFIRMAR" in app.mic["text"]
    app.listen.invoke()
    app.start()
    run.assert_called_once()
    copy.assert_not_called()


def test_error_sin_detalles_del_equipo_y_reintento_manual(window):
    app, run, wait, copy = window
    run.side_effect = [RuntimeError("detalle sensible"), REPORT]
    app.start()
    wait()
    run.assert_called_once()
    assert "sensible" not in app.prompt["text"] and app.report is None
    app.start()
    wait()
    assert app.report == REPORT
    copy.assert_not_called()


@pytest.mark.parametrize("outcome", ["closed", "failed", "stuck"])
def test_cerrar_espera_confirmacion_y_avisa_si_falta(window, outcome):
    app, run, wait, copy = window
    finish = Event()

    def slow(engine, token, emit):
        assert finish.wait(3)
        if outcome == "failed":
            raise CloseError
        emit("closed", None)
        return REPORT

    run.side_effect = slow
    app.start()
    try:
        app.close()
        assert not app.closed and "CERRANDO" in app.mic["text"]
        if outcome == "stuck":
            app.close_deadline = 0
        else:
            finish.set()
        wait(lambda: app.closed or app.blocked)
        if outcome == "closed":
            assert app.closed and not app.blocked
        else:
            assert not app.closed and "SIN CONFIRMAR" in app.mic["text"]
            app.start()
            run.assert_called_once()
    finally:
        finish.set()
    copy.assert_not_called()


def test_esc_actualiza_el_indicador_aunque_el_calculo_siga(window):
    app, run, wait, copy = window
    finish = Event()

    def slow(engine, token, emit):
        assert token.wait(3)
        emit("closed", None)
        assert finish.wait(3)
        return REPORT

    run.side_effect = slow
    app.start()
    try:
        # Una ventana oculta no recibe teclas. Usa el enlace Tcl real de Esc
        # en un evento virtual sin quitarle el foco a otra aplicación.
        app.root.bind("<<ProbarEsc>>", app.root.bind("<Escape>"))
        app.root.event_generate("<<ProbarEsc>>")
        assert app.job.is_set()
        wait(lambda: "CERRADO" in app.mic["text"])
        assert app.job is not None
        app.start()
        run.assert_called_once()
    finally:
        finish.set()
    wait()
    assert app.report is None
    copy.assert_not_called()
