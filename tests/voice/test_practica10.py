"""Práctica 10 con Tk oculto, sin micrófono, pesos ni portapapeles reales."""
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.voice.ensayo import PROMPTS, Trial
from practica10 import Practica10


@pytest.fixture
def ventana(monkeypatch):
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
    loader, measure = Mock(), Mock()
    app = Practica10(root, loader=loader, measure=measure)

    def wait():
        limit = monotonic() + 5
        while app.job is not None:
            root.update()
            assert not errors and monotonic() < limit, errors
            sleep(.01)

    try:
        wait()
        loader.assert_called_once_with()
        measure.assert_not_called()
        yield app, measure, copy, wait
        assert not errors
    finally:
        app.close()


def test_repetir_valorar_y_copiar_solo_metricas(ventana, caplog):
    app, measure, copy, wait = ventana
    voice = Trial("texto reservado", "pausa", 2.5, 1.1, 3.7)
    silence = Trial("", "sin actividad", 6, None, 6.1)
    measure.side_effect = [voice] * 7 + [silence, Trial("ruido reservado", "límite", 6, 1, 7.1)]
    app.start.invoke()
    wait()
    app.repeat.invoke()
    assert app.current is None and not app.history and measure.call_count == 1
    choices = [app.ok, app.cut, app.unsure, app.ok, app.ok, app.ok, app.ok, app.ok]
    assert len(choices) == len(PROMPTS)
    for index, button in enumerate(choices):
        app.start.invoke()
        wait()
        assert app.current is not None and len(app.history) == index
        button.invoke()
        assert app.current is None and len(app.history) == index + 1
    app.grabar()
    assert measure.call_count == 9 and app.job is None
    copy.assert_not_called()
    app.copy.invoke()
    copy.assert_called_once()
    assert copy.call_args.args[0] and "reservado" not in copy.call_args.args[0] + caplog.text


def test_cancelar_descarta_resultado_tardio_y_permite_reintentar(ventana, caplog):
    app, measure, copy, wait = ventana
    entered, release = Event(), Event()

    def late(engine, token, emit):
        entered.set()
        release.wait(3)
        return Trial("dato tardío", "pausa", 2, 1, 3)

    measure.side_effect = late
    app.grabar()
    try:
        assert entered.wait(2)
        app.grabar()
        measure.assert_called_once()
        app.stop.invoke()
        assert measure.call_args.args[1].is_set()
    finally:
        release.set()
    wait()
    assert app.current is None and not app.history
    assert "dato tardío" not in caplog.text
    copy.assert_not_called()
    measure.side_effect = None
    measure.return_value = Trial("Hora", "pausa", 2, 1, 3)
    app.grabar()
    wait()
    assert app.current == measure.return_value and not app.history
