"""Ventana de la 17 con Tk oculto. Sin portapapeles, dispositivos, pesos ni red."""
from collections import Counter
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.agent import Totals
from alfred.interface import Question
from alfred.voice.continua import ENDS, FOLLOW, Block
from alfred.voice.conversacion import Exchange
from alfred.voice.sesion import Ticket
from practica17 import Practica17

DONE = Exchange("respondida", False, 2.5, 1., 1.2, 1.5, .8, 4.5)


@pytest.fixture(params=[False, True], ids=["real", "simulado"])
def window(request, monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(exc)
    monkeypatch.setattr(root, "clipboard_clear", Mock())
    monkeypatch.setattr(root, "clipboard_append", Mock())
    seen = []
    engine = SimpleNamespace(rejected=Counter(), follow=False,
                             session=Mock(assistant=Mock(totals=Totals(requests=2, input=900, output=40))))
    engine.run = Mock(side_effect=lambda token, emit, ask_now: seen.append(engine.follow) or "listo")
    app = Practica17(root, loader=lambda cancel: engine, simulated=request.param)

    def wait(ready=lambda: not app.job):
        limit = monotonic() + 5
        while not ready():
            root.update()
            assert monotonic() < limit and not errors
            sleep(.01)

    try:
        wait()
        engine.run.assert_not_called()
        yield app, engine, wait, seen
        assert not errors
    finally:
        if not app.closed:
            app.cancel()
            app.job = None
            app.destroy()


@pytest.mark.parametrize("follow", [False, True])
def test_f8_pregunta_por_el_seguimiento_antes_de_abrir_el_microfono(window, follow):
    app, engine, wait, seen = window
    app.start()
    assert app.choosing and app.choice.winfo_manager() == "pack" and not engine.run.called
    assert str(app.begin["state"]) == "disabled"
    app.start()  # Otra pulsación no abre nada.
    (app.with_follow if follow else app.only_name).invoke()
    wait()
    assert seen == [follow] and not app.choice.winfo_manager()
    assert engine.follow is False and app.follow is False  # Otra sesión vuelve a preguntar.
    app.start()
    assert app.choosing
    app.cancel()  # Esc cierra la elección sin empezar.
    assert not app.choosing and engine.run.call_count == 1 and not app.job


def test_minimizar_durante_la_eleccion_no_empieza(window):
    app, engine, wait, _ = window
    app.start()
    app.root.event_generate("<Unmap>")
    assert not app.choosing and not engine.run.called


def test_el_permiso_dice_que_cubre_las_preguntas_siguientes(window):
    app, engine, wait, _ = window
    ticket, answers = Ticket(Question("¿Envío esto?")), []

    def run(token, emit, ask_now):
        emit("question", ticket)
        answers.append(ticket.wait(token))
        return "listo"

    engine.run.side_effect = run
    app.start()
    app.with_follow.invoke()
    wait(lambda: app.ticket)
    assert "las siguientes de esta ventana, también las que hagas sin decir «Alfred»" in app.question["text"]
    app.deny.invoke()
    wait()
    assert answers == [""]


def test_el_seguimiento_muestra_el_tiempo_y_vuelve_a_esperar_el_nombre(window):
    app, engine, wait, _ = window
    follow = Exchange("respondida", False, None, 1., 1.1, 1.4, .7, 3.5, follow=True, begin=2.)

    def run(token, emit, ask_now):
        emit("stage", "seguimiento")
        emit("window", 4.2)
        hints.append(app.events.qsize())
        emit("exchange", DONE)
        emit("exchange", follow)
        emit("block", Block("Alfred", True, 2, "sin continuación"))
        return "despedida"

    hints = []
    engine.run.side_effect = run
    app.start()
    app.with_follow.invoke()
    wait()
    text = app.log.get("1.0", "end")
    assert "Continuación · respuesta en 3.5 s" in text and "Vuelvo a esperar «Alfred» · sin continuación" in text
    assert "despedida" in app.hint["text"]
    app.copy.invoke()
    copied = app.root.clipboard_append.call_args.args[0]
    assert "Práctica 17" in copied and "en continuación 1" in copied and "seguimiento activado" in copied
    assert ("SIMULACIÓN" in copied) == app.simulated and ("SIMULACIÓN" in app.header) == app.simulated


def test_la_cuenta_atras_solo_cambia_el_seguimiento(window):
    app, _, _, _ = window
    app.progress("stage", "seguimiento")
    app.progress("window", 3.4)
    assert app.hint["text"].startswith("Empieza en 3 s")
    app.progress("stage", "nombre")
    app.progress("window", 2.)
    assert "abierto" in app.hint["text"] and app.waiting_name
    assert str(FOLLOW) in app.stages["seguimiento"][1] and "despedida" in ENDS
