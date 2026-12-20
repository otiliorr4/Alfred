"""Pruebas de Tk oculto sin portapapeles, dispositivos ni pesos reales."""
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.voice.dialogo import Turn, CloseError
from practica16a import Practica16A

HOUR = Turn("Alfred solo", 2.8, "hora", 3.4)


@pytest.fixture
def window(monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(exc)
    copy, engine = Mock(), Mock()
    monkeypatch.setattr(root, "clipboard_clear", Mock())
    monkeypatch.setattr(root, "clipboard_append", copy)
    app = Practica16A(root, loader=lambda cancel: engine)

    def wait(ready=lambda: not app.job):
        limit = monotonic() + 5
        while not ready():
            root.update()
            assert monotonic() < limit and not errors
            sleep(.01)

    try:
        wait()
        engine.run.assert_not_called()
        yield app, engine.run, wait, copy
        assert not errors
    finally:
        if not app.closed:
            app.cancel()
            app.destroy()


def test_tres_intentos_inicio_manual_y_resumen(window):
    app, run, wait, copy = window
    run.side_effect = [HOUR, Turn("Alfredo"), Turn("Alfred solo", 3, "fecha", 4)]
    for i in range(3):
        app.begin.invoke()
        app.start()
        wait()
        assert run.call_count == i+1
    assert "Serie terminada" in app.guide["text"]
    copy.assert_not_called()
    app.copy.invoke()
    text = copy.call_args.args[0]
    assert "1 · Alfred solo" in text and "hora" in text and "fecha" in text and "2 · Alfredo" in text


def test_voz_suave_es_opcional_y_no_habilita_transcripciones(window):
    app, run, wait, copy = window
    assert not app.soft.get()
    app.sensitivity.invoke()
    run.return_value = Turn("sin actividad", name_gate="normal 20/80 ms · suave 40/120 ms")
    app.begin.invoke()
    assert str(app.sensitivity["state"]) == "disabled"
    wait()
    assert run.call_args.kwargs == {"soft": True}
    assert "Small no recibió" in app.hint["text"] and not app.preview["text"]
    app.copy.invoke()
    assert "suave 40/120 ms" in copy.call_args.args[0]
    app.sensitivity.invoke()
    app.begin.invoke()
    wait()
    assert not run.call_args.kwargs


@pytest.mark.parametrize("action", ["esc", "minimize", "close", "timeout"])
def test_cancela_sin_guardar_ni_reiniciar(window, action):
    app, run, wait, copy = window

    def slow(token, emit):
        emit("opening", None)
        emit("listening", ("Pregunta ahora", .1))
        assert token.wait(3)
        emit("closed", None)
        emit("speaking", "respuesta tardía")
        return HOUR

    run.side_effect = slow
    app.start()
    token = app.job
    wait(lambda: "ACTIVO" in app.mic["text"])
    if action == "esc":
        app.root.bind("<<ProbarEsc>>", app.root.bind("<Escape>"))
        app.root.event_generate("<<ProbarEsc>>")
    elif action == "minimize":
        app.root.event_generate("<Unmap>")
    elif action == "timeout":
        app.deadline = 0
    else:
        app.close()
    wait()
    assert token.is_set() and not app.history
    if action == "close":
        assert app.closed
    else:
        assert "cancelado" in app.prompt["text"] and "CERRADO" in app.mic["text"]
    run.assert_called_once()
    copy.assert_not_called()


@pytest.mark.parametrize("failed", [True, False])
def test_cierre_sin_confirmar_bloquea_reintentos(window, failed):
    app, run, wait, copy = window
    release = Event()

    def stuck(token, emit):
        emit("opening", None)
        assert token.wait(3)
        if failed:
            raise CloseError
        release.wait(3)
        return HOUR

    run.side_effect = stuck
    app.start()
    try:
        wait(lambda: app.mic_pending)
        app.close()
        if not failed:
            app.close_deadline = 0
        wait()
        assert app.blocked and not app.closed and "SIN CONFIRMAR" in app.mic["text"]
        app.start()
        run.assert_called_once()
        copy.assert_not_called()
    finally:
        release.set()


def test_el_error_no_revela_el_dispositivo_y_permite_reintento(window):
    app, run, wait, copy = window
    run.side_effect = [RuntimeError("detalle privado"), HOUR]
    app.start()
    wait()
    assert not app.history and "privado" not in app.prompt["text"]
    app.start()
    wait()
    assert list(app.history) == [HOUR]
    copy.assert_not_called()


def test_reintento_por_paso_no_confunde_intentos_con_aciertos(window):
    app, run, wait, copy = window
    run.side_effect = [Turn("otro texto"), Turn("Alfred solo", 2, "fuera de alcance", 4),
                       HOUR, Turn("otro texto"), Turn("Alfred solo", 3, "fecha", 4)]
    assert not app.inspect.get()
    for step in [0, 0, 1, 1]:
        app.begin.invoke()
        wait()
        assert app.step == step
        assert not run.call_args.kwargs
    app.skip.invoke()
    assert app.step == 2
    app.begin.invoke()
    wait()
    assert app.step == 3 and len(app.history) == 5
    assert "Serie terminada" in app.guide["text"]


@pytest.mark.parametrize("action", ["timer", "esc", "unmap", "toggle", "again"])
def test_vista_local_no_se_copia_ni_permanece(window, monkeypatch, action):
    app, run, wait, copy = window

    def missed(cancel, emit, *, preview):
        preview("ejemplo privado")
        return Turn("otro texto")

    if action == "timer":
        monkeypatch.setattr("practica16a.PREVIEW_MS", 100)
    app.opt_in.invoke()
    run.side_effect = missed
    app.start()
    wait()
    assert "ejemplo privado" in app.preview["text"]
    app.copy.invoke()
    assert "privado" not in copy.call_args.args[0] + repr(app.history) + app.output.get("1.0", "end")
    if action == "timer":
        wait(lambda: not app.preview["text"])
    elif action == "esc":
        app.cancel()
    elif action == "unmap":
        app.root.event_generate("<Unmap>")
    elif action == "toggle":
        app.opt_in.invoke()
    else:
        run.side_effect = [HOUR]
        app.start()
        wait()
    assert not app.preview["text"] and app.erase_timer is None


def test_cancelar_no_revela_una_vista_tardia(window):
    app, run, wait, copy = window
    entered = Event()

    def slow(token, emit, *, preview):
        preview("detalle reservado")
        entered.set()
        assert token.wait(3)
        return Turn("otro texto")

    app.opt_in.invoke()
    run.side_effect = slow
    app.start()
    assert entered.wait(2)
    app.cancel()
    wait()
    assert not app.preview["text"] and not app.history
