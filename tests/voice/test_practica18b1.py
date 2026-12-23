"""La ventana de la 18B.1 sin abrir audio, pantalla visible ni portapapeles real."""
import gc
import sys
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
pytest.importorskip("av")
from alfred.voice import intervencion as lab, observacion as obs, parada
from alfred.voice.intervencion import KEYS, MIXED, SPEAK, TYPE, VOICE
import practica18b1
from .test_parada import Device, acting, history, made, perfect, prepared, seen, voices  # noqa: F401
from .test_practica18a import OUT, PORTS, USB

CLIPS = parada.Voice({n: np.zeros(8000) for n in lab.PHRASES}, 1000, None, {n: .5 for n in lab.PHRASES})
READY = history([])
RESULTS = "corte útil", "falso corte", "omisión", "cumple", "ambiguo", "Oíste"


def result(step):
    return (*READY, *perfect())[step]


@pytest.fixture
def bench(monkeypatch):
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
    app = bench.app = practica18b1.Practica18B1(root, bench.load, Mock(return_value=PORTS), bench.run)

    def wait(until=lambda: app.job is None):
        limit = monotonic() + 6
        while not until():
            root.update()
            assert not bench.errors and monotonic() < limit
            sleep(.002)

    def takes(n, felt=parada.SMOOTH):
        for _ in range(n):
            app.start()
            wait()
            if felt and app.pending:
                app.options[parada.FELT.index(felt)].invoke()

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


def states(app):
    return {str(b["state"]) for b in app.options}


def test_explica_que_aqui_si_se_detiene(bench):
    app = bench.app
    bench.run.assert_not_called()
    assert app.chosen == (USB, OUT) and app.listen["state"] == "normal" and "Toma 1 de 10" in app.count["text"]
    assert "sí se detiene" in app.NOTE and "10 tomas" in shown(app) and "18B.1" in app.root.title()
    assert "nunca se detiene" not in shown(app) and states(app) == {"disabled"} and "CERRADO" in app.mic["text"]
    assert list(app.lights) == [parada.DETECTOR]


def test_cada_toma_tiene_consigna_y_senales_y_luego_se_pregunta(bench):
    app = bench.app
    for step, name in enumerate(parada.STEPS):
        assert app.guide["text"] == app.GUIDES[name] and f"Toma {step + 1} de 10" in app.count["text"] and name in app.count["text"]
        assert all((name, cue) in app.SHOWN for cue in obs.signals(name))
        app.start()
        bench.wait()
        if step >= 2:
            assert app.pending and "¿Cómo sonó" in app.state["text"] and states(app) == {"normal"}
            assert f"Toma {step + 1} de 10 terminada" in app.count["text"] and app.listen["state"] == "disabled"
            app.options[0].invoke()
        assert not app.pending and states(app) == {"disabled"}
    assert "deja de teclear" in app.GUIDES[KEYS] and "ya no hables" in app.GUIDES[MIXED]
    assert app.state["text"] == "Prueba terminada" and app.felt == dict.fromkeys(range(2, 10), parada.SMOOTH)
    calls = [c.args for c in bench.run.call_args_list]
    assert [c[1] for c in calls] == list(range(10)) and all(list(c[3]) == READY[:i] for i, c in enumerate(calls))
    assert len({id(c[4]) for c in calls}) == 10


def test_responder_no_abre_el_audio_y_f8_espera_la_respuesta(bench):
    app = bench.app
    bench.takes(4, felt=parada.WHOLE)
    app.start()
    bench.wait()
    calls = bench.run.call_count
    app.start()
    app.root.event_generate("<KeyRelease-F8>")
    app.root.update()
    assert app.job is None and bench.run.call_count == calls and len(app.history) == 5
    app.options[parada.FELT.index(parada.CLICK)].invoke()
    app.answer(parada.SLOW)  # Ya respondida.
    assert app.job is None and bench.run.call_count == calls and app.felt[4] == parada.CLICK
    assert app.guide["text"] == app.GUIDES[parada.STEPS[5]] and app.listen["state"] == "normal"


def test_teclear_no_responde_por_la_persona(bench):
    app = bench.app
    bench.takes(2)
    app.start()
    bench.wait()
    for key in ("a", "s", "d", "f", "space", "Return"):
        app.root.event_generate(f"<Key-{key}>")
        app.root.event_generate(f"<KeyRelease-{key}>")
    app.root.update()
    assert app.pending and not app.felt and all(not int(b["takefocus"]) for b in app.options)


def test_no_se_pregunta_tras_un_fallo_o_una_cancelacion(bench):
    app = bench.app
    bench.takes(3)
    bench.run.side_effect = lab.TrialError("Se perdió audio.")
    bench.takes(1)
    assert not app.pending and app.state["text"] == "Se perdió audio." and app.listen["state"] == "normal"
    started = Event()

    def slow(voice, i, chosen, before, marks, token, notify):
        started.set()
        token.wait(3)
        notify(("route", parada.DETECTOR, obs.DETECTED))
        return result(i)

    for stop in (app.cancel, lambda: app.unmap(Mock(widget=app.root))):
        started.clear()
        bench.run.side_effect = slow
        app.start()
        assert started.wait(3)
        stop()
        bench.wait()
        assert not app.pending and "Cancelado" in app.state["text"] and len(app.history) == 3
    assert app.discarded == {"repetidas": 0, "canceladas": 2, "fallidas": 1}


def test_repetir_y_reiniciar_borran_lo_oido(bench):
    app = bench.app
    bench.takes(4, parada.TRAIL)
    app.repeat.invoke()
    assert list(app.felt) == [2] and not app.pending and "voz normal: había dado" not in app.summary()
    app.start()
    bench.wait()
    assert app.pending
    app.repeat.invoke()  # También sin responder.
    assert len(app.history) == 3 and not app.pending
    bench.takes(7)
    text = app.summary()
    assert "Repetida la 4, voz normal: había dado corte útil" in text and "Oíste: con restos de voz" in text
    assert "Oíste: sin respuesta" in text.lower().replace("oíste", "Oíste")
    app.again.invoke(), app.again.invoke()
    assert not app.history and not app.felt and not app.redone and not app.pending


def test_la_copia_parcial_no_adelanta_y_la_final_lo_incluye_todo(bench):
    app = bench.app
    bench.takes(5, parada.CLICK)
    assert "No se pudieron evaluar" not in shown(app)
    app.history[-1] = made(4, problem="sin alineación")
    app.refresh()
    assert "No se pudieron evaluar del todo: 1" in shown(app)
    app.history[-1] = result(4)
    app.refresh()
    app.copy.invoke()
    partial = bench.copy.call_args.args[0]
    assert "5 de 10 tomas" in partial and not any(w in partial + shown(app) for w in RESULTS)
    bench.takes(5, parada.CLICK)
    app.copy.invoke()
    text = bench.copy.call_args.args[0]
    assert "Cumple el objetivo" in text and "Oíste: con chasquido" in text and text.strip() == shown(app).strip()
    assert not any(p.name in text for p in (USB, OUT))


def test_el_balance_espera_a_la_ultima_respuesta(bench):
    app = bench.app
    bench.takes(9, parada.DOUBT)
    bench.takes(1, felt=None)

    def copied():
        app.copy.invoke()
        return bench.copy.call_args.args[0]

    assert app.pending and len(app.history) == 10 and app.copy["state"] == "normal"
    for text in (shown(app), copied(), shown(app)):
        assert not any(w in text for w in (*RESULTS, "umple", "sin respuesta")) and "falta decir" in text
    assert states(app) == {"normal"} and "¿Cómo sonó" not in app.count["text"]
    app.options[parada.FELT.index(parada.CLICK)].invoke()
    final = copied()
    assert not app.pending and final.strip() == shown(app).strip() and "Cumple el objetivo" in final
    assert "Oíste: con chasquido" in final and "sin respuesta" not in final and "falta decir" not in final
    assert bench.run.call_count == 10
    app.repeat.invoke()  # Repetir la última vuelve a ocultarlo.
    assert not any(w in shown(app) + copied() for w in RESULTS)


def test_un_cierre_sin_confirmar_en_la_ultima_conserva_todo_el_diagnostico(bench):
    """Ya no se puede responder ni repetir. Ocultar el balance lo perdería."""
    app = bench.app
    bench.takes(9)

    def stubborn(voice, i, chosen, before, marks, token, notify):
        notify("unclosed")
        return made(i, 2.4, fault=obs.UNCLOSED)

    bench.run.side_effect = stubborn
    bench.takes(1, felt=None)
    app.copy.invoke()
    text = bench.copy.call_args.args[0]
    assert not app.pending and "SIN CONFIRMAR" in app.mic["text"] and text.strip() == shown(app).strip()
    assert "no confirmó el cierre del micrófono" in text and "Toma 10, voz a los 0.7 s, con un fallo: cierre sin confirmar" in text
    assert "10 · Voz a los 0.7 s · corte con un fallo" in text and "Oíste: sin respuesta" in text and "objetivo" in text


def test_un_cierre_sin_confirmar_tras_un_corte_bloquea_y_no_pregunta(bench):
    app = bench.app
    bench.takes(3)

    def stubborn(voice, i, chosen, before, marks, token, notify):
        notify(("route", parada.DETECTOR, obs.DETECTED))
        notify("unclosed")
        return made(i, 5.6, fault=obs.UNCLOSED)

    bench.run.side_effect = stubborn
    bench.takes(1, felt=None)
    calls = bench.run.call_count
    app.start()
    assert app.job is None and bench.run.call_count == calls and not app.pending and states(app) == {"disabled"}
    assert "SIN CONFIRMAR" in app.mic["text"] and "cierra la práctica" in app.guide["text"]
    app.copy.invoke()
    assert "no confirmó el cierre del micrófono" in bench.copy.call_args.args[0]


def test_serena_se_calla_aunque_la_ventana_no_responda(bench, voices, prepared, seen):
    """Con la medición real y la ventana congelada desde HABLA. El corte y el cierre no la esperan."""
    app, step = bench.app, parada.STEPS.index(VOICE)
    bench.takes(step)
    app.history[:2] = prepared(16000)
    app.clip = voices
    marks = obs.Marks()
    app.MARKS = lambda: marks
    d = Device(seen, 16000, extra=acting(voices, step, marks))
    bench.run.side_effect = parada.measure
    with patch.dict(sys.modules, {"sounddevice": d.sd}):
        app.start()
        limit = monotonic() + 8
        while not (seen.cuts and seen.cuts[-1].closed) and monotonic() < limit:
            sleep(.002)  # Sin root.update(): la ventana no atiende nada.
        assert seen.cuts[-1].closed and "EN USO" in app.mic["text"]
        bench.wait()
    assert app.history[-1].cut and parada.outcome(step, app.history[-1]) == parada.HIT and app.pending
    assert "CERRADO" in app.mic["text"]


def test_la_luz_y_las_senales_siguen_a_la_toma(bench):
    app = bench.app
    bench.takes(parada.STEPS.index(MIXED))
    go = Event()

    def slow(voice, i, chosen, before, marks, token, notify):
        for phase in ("background", "playing", ("route", parada.DETECTOR, obs.LISTENING), TYPE, SPEAK,
                      ("route", parada.DETECTOR, obs.DETECTED), "analysis"):
            notify(phase)
            go.wait(3), go.clear()
        return result(i)

    bench.run.side_effect = slow
    app.start()
    light = app.lights[parada.DETECTOR]
    for expected in (lambda: "silencio" in app.state["text"], lambda: "Espera la señal" in app.state["text"],
                     lambda: "Escuchando" in light["text"], lambda: "TECLEA" in app.state["text"],
                     lambda: "HABLA" in app.state["text"], lambda: "Primera detección" in light["text"],
                     lambda: "CERRADO" in app.mic["text"]):
        bench.wait(expected)
        go.set()
    bench.wait()
    assert app.pending


def test_la_ventana_cabe_entera_en_todas_las_tomas(bench):
    """En una pantalla de 960 puntos quedan unos 880 sin la barra de tareas ni el título."""
    app = bench.app
    app.root.deiconify()
    app.root.geometry("+4000+0")
    app.root.update()
    limit = 880 * app.root.winfo_fpixels("1i") / 96
    assert app.detail.count("1.0", "end", "displaylines")[0] <= app.detail["height"]  # La explicación se ve completa.
    width = app.root.winfo_reqwidth()
    for _ in parada.STEPS:
        assert app.root.winfo_reqwidth() == width and app.root.winfo_reqheight() <= limit, app.guide["text"]
        bench.takes(1)
        app.root.update()
    assert all(option.winfo_reqwidth() * 3 < width for option in app.options)
