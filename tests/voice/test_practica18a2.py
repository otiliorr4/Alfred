"""La ventana de la 18A.2 sin abrir audio, pantalla visible ni portapapeles real."""
import gc
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.voice import eco
import practica18a2
from .test_practica18a import OUT, PORTS, USB

VOICE = eco.Voice({"A": np.zeros(5500), "B": np.zeros(6000)}, 1000)
MODEL = eco.Model(np.zeros(eco.TAPS), 2000, 0.)
FIRST = eco.Calibration(MODEL, -65., -50., 14.)
GOOD = eco.Take(-65., -50., -48., -63., 1.3, 1.3, 0.)


@pytest.fixture
def bench(monkeypatch):
    """La ventana con dobles. Tk se libera en este hilo, no en el de audio."""
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    bench = Mock(errors=[], copy=Mock(), run=Mock(side_effect=[FIRST] + [GOOD] * 9))
    root.report_callback_exception = lambda *exc: bench.errors.append(exc)
    monkeypatch.setattr(root, "clipboard_clear", Mock())
    monkeypatch.setattr(root, "clipboard_append", bench.copy)
    app = bench.app = practica18a2.Practica18A2(root, Mock(return_value=(VOICE, PORTS)), Mock(return_value=PORTS), bench.run)

    def wait(until=lambda: app.job is None):
        limit = monotonic() + 4
        while not until():
            root.update()
            assert not bench.errors and monotonic() < limit
            sleep(.005)

    def takes(n):
        for _ in range(n):
            app.start()
            wait()

    bench.wait, bench.takes = wait, takes
    wait()
    yield bench
    app.destroy()
    assert not bench.errors
    bench.reset_mock(return_value=True, side_effect=True)
    del bench, app, root, wait, takes
    gc.collect()


def shown(app):
    return app.detail.get("1.0", "end")


def test_explica_la_prueba_y_el_uso_del_microfono_antes_de_abrirlo(bench):
    app = bench.app
    bench.run.assert_not_called()
    assert app.chosen == (USB, OUT) and app.listen["state"] == "normal" and app.copy["state"] == "disabled"
    assert "Tres tomas" in app.NOTE and "memoria" in app.PRIVACY and "se borra" in app.PRIVACY
    assert "guardas silencio" in shown(app) and "no teclees" in app.guide["text"] and "CERRADO" in app.mic["text"]
    assert "18A.2" in app.root.title()


def test_solo_la_calibracion_aporta_el_modelo_y_se_copia_el_resumen(bench):
    app = bench.app
    for i in range(3):
        app.listen.invoke()
        assert "EN USO" in app.mic["text"] and str(app.source["state"]) == "disabled"
        app.start()  # Una segunda pulsación no abre otra toma.
        bench.wait()
    app.start()
    calls = [c.args for c in bench.run.call_args_list]
    assert [(c[1], c[3]) for c in calls] == [(0, None), (1, MODEL), (2, MODEL)]
    assert all(c[0] is VOICE and c[2] == (USB, OUT) for c in calls)
    assert app.count["text"] == "Tres de tres" and app.listen["state"] == "disabled"
    app.copy.invoke()
    text = bench.copy.call_args.args[0]
    assert "Mejora repetida" in text and not any(name in text for name in ("Mic", "Bocinas", "MME"))


def test_muestra_cuando_se_cierra_el_microfono_y_cuando_analiza(bench):
    app, step, go = bench.app, Event(), Event()

    def slow(voice, i, chosen, model, token, notify):
        for phase in ("background", "playing", "cue"):
            notify(phase)
        step.wait(3)
        notify("analysis")
        go.wait(3)
        return FIRST

    bench.run.side_effect = slow
    app.start()
    bench.wait(lambda: "Quedan" in app.count["text"])
    assert "EN USO" in app.mic["text"] and "Escucha a Serena" in app.state["text"]
    assert "Quedan 7 s" in app.count["text"]  # 5.5 s de frase y 1.4 s de silencio.
    step.set()
    bench.wait(lambda: "Analizando" in app.state["text"])
    assert "CERRADO" in app.mic["text"] and "Quedan" not in app.count["text"] and app.listen["state"] == "disabled"
    go.set()
    bench.wait()
    assert app.listen["state"] == "normal" and "Toma 2 de 3" in app.count["text"]


@pytest.mark.parametrize("how", ["esc", "minimizar"])
def test_cancelar_descarta_un_resultado_tardio(bench, how):
    app, go = bench.app, Event()
    bench.takes(1)
    bench.run.side_effect = lambda *args: go.wait(3) and GOOD
    app.start()
    if how == "esc":
        app.cancel()
    else:
        app.unmap(Mock(widget=app.root))
    assert app.job.is_set() and "Cancelando" in app.state["text"]
    go.set()
    bench.wait()
    assert app.history == [FIRST] and app.discarded["canceladas"] == 1 and not app.failures


def test_un_fallo_no_abre_la_toma_siguiente_y_se_puede_copiar(bench):
    app = bench.app
    bench.run.side_effect = [eco.TrialError("Serena casi no llega al micrófono."), RuntimeError("controlador X"), FIRST]
    bench.takes(1)
    assert bench.run.call_count == 1 and not app.history and app.copy["state"] == "normal"
    assert "Toma 1 de 3" in app.count["text"] and "casi no llega" in app.state["text"]
    bench.takes(1)
    app.copy.invoke()
    text = bench.copy.call_args.args[0]
    assert "Fallo en la toma 1: Serena casi no llega" in text and "2 fallidas" in text and "controlador X" not in text
    bench.takes(1)
    assert app.history == [FIRST] and "Fallo en la toma 1" in shown(app)


def test_repetir_y_reiniciar(bench):
    app = bench.app
    bench.takes(2)
    app.repeat.invoke()
    assert app.history == [FIRST] and app.discarded["repetidas"] == 1
    bench.run.side_effect = [eco.TrialError("Se perdió audio.")]
    bench.takes(1)
    app.again.invoke()
    assert app.history == [FIRST] and app.failures  # La primera pulsación solo pregunta.
    app.again.invoke()
    assert not app.history and not app.failures and not any(app.discarded.values())
    assert app.copy["state"] == "disabled" and "guardas silencio" in shown(app)


def test_avisa_si_serena_apenas_supera_el_fondo(bench):
    app = bench.app
    bench.takes(1)
    assert "se oye poco" not in app.guide["text"]
    app.repeat.invoke()
    bench.run.side_effect = [eco.Calibration(MODEL, -60., -52., 7.)]
    bench.takes(1)
    assert "se oye poco" in app.guide["text"] and app.listen["state"] == "normal"


def test_cerrar_durante_una_toma_espera_al_audio(bench):
    app, go = bench.app, Event()
    bench.run.side_effect = lambda *args: go.wait(3) and GOOD
    app.start()
    app.close()
    assert not app.closed and app.job.is_set()
    go.set()
    limit = monotonic() + 4
    while not app.closed and monotonic() < limit:
        app.root.update()
        sleep(.005)
    assert app.closed and not app.history
