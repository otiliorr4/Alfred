"""Ventana de la 16B con Tk oculto. Sin portapapeles, dispositivos, pesos ni red."""
from collections import Counter
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.agent import Totals
from alfred.interface import Notice, Question
from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.conversacion import Exchange
from alfred.voice.escucha import CloseError
from alfred.voice.sesion import Ticket
from practica16b import REJECTED, STAGES, Practica16B

DONE = Exchange("respondida", False, 2.5, 1., 1.2, 1.5, .8, 4.5)


@pytest.fixture
def window(monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(exc)
    monkeypatch.setattr(root, "clipboard_clear", Mock())
    monkeypatch.setattr(root, "clipboard_append", Mock())
    engine = SimpleNamespace(run=Mock(return_value="un minuto sin llamadas"), rejected=Counter(),
                             session=Mock(assistant=Mock(totals=Totals(requests=1, input=900, output=40))))
    app = Practica16B(root, loader=lambda cancel: engine)

    def wait(ready=lambda: not app.job):
        limit = monotonic() + 5
        while not ready():
            root.update()
            assert monotonic() < limit and not errors
            sleep(.01)

    try:
        wait()
        engine.run.assert_not_called()
        yield app, engine, wait
        assert not errors
    finally:
        if not app.closed:
            app.cancel()
            app.job = None
            app.destroy()


def shown(app):
    return app.log.get("1.0", "end")


def test_sesion_con_dialogo_en_pantalla_y_resumen_sin_texto(window):
    app, engine, wait = window

    def run(token, emit, ask_now):
        for key, value in [("stage", "nombre"), ("rejected", "Alfredo"), ("stage", "pregunta"),
                           ("question_text", "pregunta privada"), ("notice", Notice("estado", "Pensando")),
                           ("notice", Notice("accion", "Fecha y hora · lista")),
                           ("answer", "respuesta privada"), ("exchange", DONE)]:
            emit(key, value)
        return "un minuto sin llamadas"

    engine.run.side_effect = run
    engine.rejected["Alfredo"] = 1
    app.begin.invoke()
    app.start()  # Una segunda pulsación no abre otra sesión.
    wait()
    engine.run.assert_called_once()
    text = shown(app)
    assert all(t in text for t in ("pregunta privada", "respuesta privada", "Fecha y hora", "4.5 s"))
    assert "un minuto" in app.hint["text"] and REJECTED["Alfredo"] == app.status["text"]
    app.root.clipboard_append.assert_not_called()
    app.copy.invoke()
    copied = app.root.clipboard_append.call_args.args[0]
    assert "privada" not in copied and "IA 1.50" in copied and "Alfredo 1" in copied and "900" in copied


@pytest.mark.parametrize("allow", [True, False])
def test_permiso_en_pantalla_con_no_por_defecto(window, allow):
    app, engine, wait = window
    ticket, answers = Ticket(Question("¿Envío esto a OpenAI?")), []

    def run(token, emit, ask_now):
        emit("question", ticket)
        answers.append(ticket.wait(token))
        return "listo"

    engine.run.side_effect = run
    app.start()
    wait(lambda: app.ticket)
    assert "OpenAI" in app.question["text"] and app.consent.winfo_manager() == "pack"
    (app.allow if allow else app.deny).invoke()
    wait()
    assert answers == ["si" if allow else ""] and not app.consent.winfo_manager()


@pytest.mark.parametrize("action", ["esc", "minimize", "close"])
def test_cancelar_termina_la_sesion_y_niega_el_permiso(window, action):
    app, engine, wait = window
    ticket, answers = Ticket(Question("¿Envío?")), []

    def run(token, emit, ask_now):
        emit("question", ticket)
        answers.append(ticket.wait(token))
        assert token.wait(3)
        emit("answer", "respuesta tardía")
        raise CaptureCancelled

    engine.run.side_effect = run
    app.start()
    token = app.job
    wait(lambda: app.ticket)
    if action == "esc":
        app.root.bind("<<ProbarEsc>>", app.root.bind("<Escape>"))
        app.root.event_generate("<<ProbarEsc>>")
    elif action == "minimize":
        app.root.event_generate("<Unmap>")
    else:
        app.close()
    wait(lambda: app.closed if action == "close" else not app.job)
    assert token.is_set() and answers == [None]
    engine.session.cancel.assert_called_once()
    if action == "close":
        engine.session.close.assert_called_once()
    else:
        assert "tardía" not in shown(app) and "terminada" in app.prompt["text"]


def test_f9_solo_funciona_mientras_espera_el_nombre(window):
    app, engine, wait = window
    release = Event()

    def run(token, emit, ask_now):
        emit("stage", "nombre")
        assert ask_now.wait(3)
        ask_now.clear()
        emit("stage", "pensando")
        release.wait(3)
        return "listo"

    engine.run.side_effect = run
    app.ask_without_name()
    assert not app.ask_now.is_set() and str(app.manual["state"]) == "disabled"
    app.start()
    wait(lambda: app.waiting_name)
    app.manual.invoke()
    wait(lambda: app.prompt["text"] == STAGES["pensando"][0])
    app.ask_without_name()
    assert not app.ask_now.is_set()
    release.set()
    wait()


@pytest.mark.parametrize("failed", [True, False])
def test_cierre_sin_confirmar_bloquea_la_reapertura(window, failed):
    app, engine, wait = window
    release = Event()

    def stuck(token, emit, ask_now):
        emit("opening", None)
        assert token.wait(3)
        if failed:
            raise CloseError
        release.wait(3)

    engine.run.side_effect = stuck
    app.start()
    try:
        wait(lambda: app.mic_pending)
        app.close()
        if not failed:
            app.close_deadline = 0
        wait()
        assert app.blocked and not app.closed and "SIN CONFIRMAR" in app.mic["text"]
        app.start()
        engine.run.assert_called_once()
    finally:
        release.set()


@pytest.mark.parametrize(("error", "text"), [
    (CaptureError("Revisa el micrófono."), "Revisa el micrófono."),
    (RuntimeError("detalle privado"), "entrada y salida"),
])
def test_un_error_termina_sin_detalles_internos_y_permite_repetir(window, error, text):
    app, engine, wait = window
    engine.run.side_effect = error
    app.start()
    wait()
    assert text in shown(app) and "detalle privado" not in shown(app)
    engine.run.side_effect = None
    app.start()
    wait()
    assert engine.run.call_count == 2
