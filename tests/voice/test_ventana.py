"""Regresión con reloj simulado y ventana oculta, sin dispositivos ni API."""
import pytest

tk = pytest.importorskip("tkinter")
pytest.importorskip("numpy")
from time import monotonic, sleep
from threading import Event
from unittest.mock import patch, Mock
from alfred.voice.ventana import Conversacion
from alfred.voice.lectura import DEMO
from alfred.voice.sesion import Ticket
from alfred.interface import Question
from alfred.voice.sesion import Sesion
from alfred.voice.reconocer import Result
from .test_sesion import FakeModel


def test_plazos_y_permisos():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    errores = []
    root.report_callback_exception = lambda *args: errores.append(args)
    carga, lectura = Event(), Event()
    voz = Mock()
    voz.hablar.side_effect = lambda *args: lectura.wait(4)
    modelo = object()
    app = Conversacion(root, voz=voz, loader=lambda _: carga.wait(4) and modelo)

    def esperar(cond):
        fin = monotonic() + 3
        while not cond():
            root.update()
            assert not errores and monotonic() < fin, errores
            sleep(.01)

    app.deadline = 0
    esperar(lambda: app.token is None)
    assert app.draft["state"] == "normal" and app.rec["state"] == "disabled"
    app.escuchar()
    token = app.token
    assert 119 < app.deadline - monotonic() <= 120
    app.deadline -= 47
    carga.set()
    esperar(lambda: app.engine is modelo)
    assert app.token is token and not token.is_set() and app.rec["state"] == "disabled"
    lectura.set()
    esperar(lambda: app.token is None)
    assert app.rec["state"] == "normal"
    lectura.clear()
    app.escuchar()
    stop = app.token
    with patch.object(app, "begin") as begin:
        app.listen()
        begin.assert_not_called()
    app.stop.invoke()
    assert stop.is_set()
    lectura.set()
    esperar(lambda: app.token is None)
    assert app.state["text"] == "Lectura detenida"
    with patch.object(tk.Toplevel, "deiconify", lambda w: None), patch.object(tk.Toplevel, "grab_set", lambda w: None):
        a, b = Ticket(Question("Uno")), Ticket(Question("Dos"))
        app.ask(a)
        viejo = app.prompt
        with patch("alfred.voice.sesion.ANSWER_SECONDS", 0):
            assert a.wait(Event()) is None
        app.ask(b)
        assert not viejo.winfo_exists() and app.ticket is b
        with patch("alfred.voice.sesion.ANSWER_SECONDS", 0):
            assert b.wait(Event()) is None
        esperar(lambda: app.prompt is None)
    app.close()
    app.session.close()


def test_borrador_lectura_local_y_chat_con_permiso(caplog):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    errores = []
    root.report_callback_exception = lambda *args: errores.append(args)
    model, voz = FakeModel(), Mock()
    app = Conversacion(root, session=Sesion(model), voz=voz, loader=lambda _: object(),
                       record=lambda *args, **kwargs: Result("¿Qué hora es?", 2, .25))

    def esperar(cond=lambda: app.token is None):
        fin = monotonic() + 5
        while not cond():
            root.update()
            assert not errores and monotonic() < fin, errores
            sleep(.01)

    esperar()
    assert not app.auto.get()
    app.set_draft("Hora")
    app.local.invoke()
    esperar()
    assert app.ultimo and app.ultimo != (DEMO,)
    voz.hablar.assert_not_called()
    app.opcion.invoke()
    app.rec.invoke()
    esperar()
    assert app.text() == "¿Qué hora es?" and not model.requests
    voz.hablar.assert_not_called()
    app.local.invoke()
    esperar()
    voz.hablar.assert_called_once()
    assert not model.requests
    with patch.object(tk.Toplevel, "deiconify"), patch.object(tk.Toplevel, "grab_set"):
        app.set_draft("Explica la inercia")
        app.chat.invoke()
        esperar(lambda: app.ticket is not None)
        assert not model.requests
        app.resolve(True)
        esperar()
    voz.hablar.assert_called_once()
    app.leer.invoke()
    esperar()
    assert voz.hablar.call_count == 2 and len(model.requests) == 1
    anterior = app.session
    assert app.ultimo == ("Respuesta simulada",)
    app.restart()
    assert app.session is not anterior and app.ultimo == (DEMO,)
    assert not app.auto.get() and "inercia" not in app.log.get("1.0", "end")
    app.set_draft("Recuerda que prefiero pruebas breves")
    assert app.chat["state"] == "disabled" and app.local["state"] == "normal"
    with patch.object(tk.Toplevel, "deiconify"), patch.object(tk.Toplevel, "grab_set"):
        app.local.invoke()
        esperar(lambda: app.ticket is not None)
        app.resolve(False)
        esperar()
    assert not app.ultimo and app.session.assistant.privacy().private == 1
    app.record = Mock(side_effect=OSError("dato privado de prueba"))
    app.rec.invoke()
    esperar()
    assert "OSError" in caplog.text and "dato privado de prueba" not in caplog.text
    assert "prefiero pruebas breves" not in caplog.text
    app.close()
    app.session.close()
