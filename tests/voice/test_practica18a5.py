"""La ventana de la 18A.5 sin abrir audio, pantalla visible ni portapapeles real."""
import gc
import sys
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
pytest.importorskip("av")
from alfred.voice import intervencion as lab, observacion as obs
from alfred.voice.intervencion import SPEAK, TYPE
import practica18a5
from .test_eco import fake
from .test_observacion import heard, made, refusing, voices  # noqa: F401
from .test_practica18a import OUT, PORTS, USB
from .test_practica18a3 import FIRST, SECOND

CLIPS = obs.Voice({n: np.zeros(8000) for n in lab.PHRASES}, 1000, None, {n: .5 for n in lab.PHRASES})
FAST, REAL = obs.ROUTES
RESULTS = "acierto", "omisión", "corte ", "cumple", "ambigua", "prematura", "candidato"


def result(step, at=5.5):
    return (FIRST, SECOND)[step] if step < 2 else made(step, *[None if obs.STEPS[step] in obs.CONTROLS else at] * 2)


@pytest.fixture
def bench(monkeypatch):
    """La ventana con dobles. Tk se libera en este hilo, no en el de audio."""
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    bench = Mock(errors=[], copy=Mock(), run=Mock(side_effect=lambda voice, step, *_: result(step)),
                 load=Mock(return_value=(CLIPS, PORTS)))
    root.report_callback_exception = lambda *exc: bench.errors.append(exc)
    monkeypatch.setattr(root, "clipboard_clear", Mock())
    monkeypatch.setattr(root, "clipboard_append", bench.copy)
    app = bench.app = practica18a5.Practica18A5(root, bench.load, Mock(return_value=PORTS), bench.run)

    def wait(until=lambda: app.job is None):
        limit = monotonic() + 4
        while not until():
            root.update()
            assert not bench.errors and monotonic() < limit
            sleep(.002)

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


def lights(app):
    return [app.lights[n]["text"] for n in (FAST, REAL)]


def script(bench, *events):
    """Una toma que emite cada aviso cuando la prueba lo pide. Devuelve la función que da paso al siguiente."""
    go, sent = Event(), []

    def slow(voice, i, chosen, prepared, marks, token, notify):
        for event in events:
            go.wait(3)
            go.clear()
            notify(event)
            sent.append(event)
        go.wait(3)
        return result(i)

    bench.run.side_effect = slow

    def step():
        count = len(sent)
        go.set()
        bench.wait(lambda: len(sent) > count or bench.app.job is None)
        bench.app.root.update()
        sleep(.03)
        bench.app.root.update()
    return step


def test_explica_la_serie_antes_de_abrir_el_microfono(bench):
    app = bench.app
    bench.run.assert_not_called()
    assert app.chosen == (USB, OUT) and app.listen["state"] == "normal" and app.copy["state"] == "disabled"
    assert "14 tomas" in shown(app) and "nunca se detiene" in shown(app) and "Toma 1 de 14" in app.count["text"]
    assert "CERRADO" in app.mic["text"] and "18A.5" in app.root.title() and "se borra" in app.PRIVACY
    assert all(n in t and "No participa" in t for n, t in zip((FAST, REAL), lights(app)))


def test_cada_toma_tiene_su_consigna_y_sus_senales(bench):
    app = bench.app
    for step, name in enumerate(obs.STEPS):
        assert app.guide["text"] == app.GUIDES[name] and name in app.count["text"]
        assert all((name, cue) in app.SHOWN for cue in obs.cues(step))
        bench.takes(1)
    assert "nada más empezar" in app.GUIDES[obs.START] and app.state["text"] == "Prueba terminada"
    calls = [c.args for c in bench.run.call_args_list]
    assert [c[1] for c in calls] == list(range(14)) and all(c[3] == (FIRST, SECOND)[:i] for i, c in enumerate(calls))
    assert all(isinstance(c[4], obs.Marks) for c in calls) and len({id(c[4]) for c in calls}) == 14


def test_las_detecciones_se_ven_sin_tapar_la_senal(bench):
    app = bench.app
    bench.takes(obs.STEPS.index(lab.MIXED))
    step = script(bench, "background", "playing", ("route", FAST, obs.ALIGNING), ("route", FAST, obs.LISTENING), TYPE, SPEAK,
                  ("route", FAST, obs.DETECTED), ("route", REAL, "Sin alineación"), "analysis")
    app.start()
    assert all("En espera" in t for t in lights(app))
    for _ in range(4):
        step()
    assert "Escuchando" in lights(app)[0] and "En espera" in lights(app)[1] and "Espera la señal" in app.state["text"]
    step(), step()
    signal = app.state["text"]
    assert "HABLA" in signal and app.marks.lit == {}
    step(), step()
    assert "◆" in lights(app)[0] and "Primera detección" in lights(app)[0] and "▲" in lights(app)[1]
    assert "Sin alineación" in lights(app)[1] and app.state["text"] == signal and list(app.marks.lit) == [FAST]
    assert "EN USO" in app.mic["text"]
    step()
    assert "CERRADO" in app.mic["text"]
    step()
    bench.wait()
    assert all("En espera" in t for t in lights(app)) and not any(w in shown(app) for w in RESULTS)


def test_la_deteccion_se_anota_cuando_ya_esta_pintada(bench, monkeypatch):
    app, order = bench.app, []
    bench.takes(3)
    step = script(bench, ("route", FAST, obs.DETECTED))
    app.start()
    paint, light = app.root.update_idletasks, app.marks.light
    monkeypatch.setattr(app.root, "update_idletasks", lambda: order.append(lights(app)[0]) or paint())
    app.marks.light = lambda name: order.append(name) or light(name)
    step()
    assert "Primera detección" in order[-2] and order[-1] == FAST
    step()
    bench.wait()


def test_los_estados_se_distinguen_por_su_texto():
    states = [practica18a5.UNUSED, obs.WAITING, obs.ALIGNING, obs.LISTENING, obs.DETECTED, obs.FINISHED]
    assert len(set(states)) == 6 and set(states) == set(practica18a5.LOOKS)


def test_cancelar_o_minimizar_ignora_los_avisos_tardios(bench):
    app = bench.app
    bench.takes(3)
    for stop in (app.cancel, lambda: app.unmap(Mock(widget=app.root))):
        started = Event()

        def slow(voice, i, chosen, prepared, marks, token, notify):
            started.set()
            token.wait(3)
            notify(("route", FAST, obs.DETECTED))
            notify(SPEAK)
            return result(i)

        bench.run.side_effect = slow
        app.start()
        marks = app.marks
        assert started.wait(3)
        stop()
        bench.wait()
        assert not marks.seen and not marks.lit and len(app.history) == 3 and "Cancelado" in app.state["text"]
    assert app.discarded["canceladas"] == 2


def blocked(bench, step):
    """La ventana tras un cierre sin confirmar: el aviso sigue, no se abre nada más y el diagnóstico se puede copiar."""
    app, calls = bench.app, bench.run.call_count
    app.start()
    app.root.event_generate("<KeyRelease-F8>")
    app.root.update()
    assert app.job is None and bench.run.call_count == calls and len(app.history) == step
    assert "SIN CONFIRMAR" in app.mic["text"] and "cierra la práctica" in app.guide["text"].lower()
    assert "F8" not in app.state["text"]
    for widget in (app.listen, app.stop, app.repeat, app.again, app.update, app.source, app.dest):
        assert str(widget["state"]) == "disabled"
    app.copy.invoke()
    assert "no confirmó el cierre del micrófono" in bench.copy.call_args.args[0]
    assert "SIN CONFIRMAR" in app.mic["text"]


@pytest.mark.parametrize("step", [0, 1, 2, 13])
@pytest.mark.parametrize("how", ["fallo", "error", "Esc", "minimizar"])
def test_un_cierre_sin_confirmar_se_mantiene_y_no_abre_otra_toma(bench, step, how):
    app = bench.app
    bench.takes(step)
    started = Event()

    def stubborn(voice, i, chosen, prepared, marks, token, notify):
        started.set()
        if how in ("Esc", "minimizar"):
            token.wait(3)
        notify("unclosed")
        raise {"fallo": lab.TrialError("El equipo no confirmó el cierre."), "error": TimeoutError}.get(how, InterruptedError)

    bench.run.side_effect = stubborn
    app.start()
    assert started.wait(3)
    if how == "Esc":
        app.cancel()
    elif how == "minimizar":
        app.unmap(Mock(widget=app.root))
    bench.wait()
    assert app.discarded["canceladas" if how in ("Esc", "minimizar") else "fallidas"] == 1
    blocked(bench, step)


def test_una_deteccion_con_cierre_fallido_se_conserva_y_detiene_la_serie(bench):
    app = bench.app
    bench.takes(3)

    def stubborn(voice, i, chosen, prepared, marks, token, notify):
        notify("unclosed")
        return made(i, 5.5, 5.5, obs.UNCLOSED)

    bench.run.side_effect = stubborn
    bench.takes(1)
    blocked(bench, 4)
    assert "Toma 4, voz normal: cierre sin confirmar" in app.summary()


def test_el_cierre_fallido_de_la_calibracion_llega_a_la_ventana(bench, voices):
    """Con la medición real y el flujo simulado. Después desaparece el micrófono y F8 no finge un cierre."""
    app, (sd, _) = bench.app, fake([130, 130], 48000, gain=.2)
    refusing(sd)
    app.clip = voices
    bench.run.side_effect = obs.measure
    with patch.dict(sys.modules, {"sounddevice": sd}):
        app.start()
        bench.wait()
        assert sd.Stream.call_count == 1
        sd.query_devices.return_value = []
        blocked(bench, 0)
        assert sd.Stream.call_count == 1


def test_la_copia_parcial_no_adelanta_resultados(bench):
    app = bench.app
    bench.run.side_effect = lambda voice, step, *_: made(3, heard(None, "sin alineación"), 5.5) if step == 3 else result(step)
    bench.takes(5)
    app.repeat.invoke()
    bench.takes(1)
    app.copy.invoke()
    text = bench.copy.call_args.args[0]
    assert "5 de 14 tomas" in text and "Toma 4, voz normal: 300 ms, sin alineación" in text and "Repetida la 5" in text
    assert not any(word in text + shown(app) for word in RESULTS)
    assert "No se pudieron evaluar del todo: 1" in shown(app)
    bench.takes(9)
    app.copy.invoke()
    text = bench.copy.call_args.args[0]
    assert "no cumple" in text and "300 ms (candidato)" in text and "Repetida la 5, teclado: había dado 300 ms, sin corte" in text
    assert text.strip() == shown(app).strip() and not any(p.name in text for p in (USB, OUT))


def test_un_fallo_de_captura_no_avanza_y_consta(bench):
    app = bench.app
    bench.takes(2)
    bench.run.side_effect = lab.TrialError("Se perdió audio.")
    bench.takes(1)
    assert len(app.history) == 2 and app.state["text"] == "Se perdió audio." and app.listen["state"] == "normal"
    assert "Fallida la 3: Se perdió audio." in app.summary()


def test_los_avisos_caben_y_no_cambian_el_tamano(bench):
    app = bench.app
    app.root.update()

    def size():
        return app.root.winfo_reqwidth(), app.root.winfo_reqheight(), app.lights[FAST].winfo_reqwidth()

    before = size()
    for state in (*practica18a5.LOOKS, *(p.capitalize() for p in obs.CAPTURE), "Silero no respondió", "Error del detector"):
        for name in obs.ROUTES:
            app.light(name, state)
        app.root.update()
        assert size() == before, state


def test_teclear_asdf_no_activa_nada(bench):
    app = bench.app
    for key in "asdf":
        app.root.event_generate(f"<Key-{key}>")
        app.root.event_generate(f"<KeyRelease-{key}>")
    app.root.update()
    bench.run.assert_not_called()
    assert app.job is None and not [b for b in app.root.bind() if b not in ("<KeyRelease-F8>", "<Key-Escape>", "<Unmap>")]
