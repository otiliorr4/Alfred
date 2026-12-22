"""La ventana de la 18A.3 sin abrir audio, pantalla visible ni portapapeles real."""
import gc
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.voice import eco, intervencion as lab
import practica18a3
from .test_intervencion import made
from .test_practica18a import OUT, PORTS, USB

CLIPS = lab.Voice({n: np.zeros(8000) for n in lab.PHRASES}, 1000, None, {n: .5 for n in lab.PHRASES})
FIRST = lab.Fitted(eco.Calibration(eco.Model(np.zeros(1), 2000, 0.), -70., -50., 15.), 48000)
SECOND = lab.Reference(-46., -62., 15.)


def result(step, at=5.5):
    return (FIRST, SECOND)[step] if step < 2 else made(lab.STEPS[step], at if lab.STEPS[step] in lab.SPOKEN else None)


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
    app = bench.app = practica18a3.Practica18A3(root, bench.load, Mock(return_value=PORTS), bench.run)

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


def test_explica_la_serie_antes_de_abrir_el_microfono(bench):
    app = bench.app
    bench.run.assert_not_called()
    assert app.chosen == (USB, OUT) and app.listen["state"] == "normal" and app.copy["state"] == "disabled"
    assert "17 tomas" in shown(app) and "CERRADO" in app.mic["text"] and "Toma 1 de 17" in app.count["text"]
    assert "se borra" in app.PRIVACY and "18A.3" in app.root.title()


def test_la_consigna_se_lee_antes_de_cada_toma_y_los_resultados_al_final(bench):
    app = bench.app
    for step, name in enumerate(lab.STEPS):
        assert name in app.count["text"] and app.guide["text"] == practica18a3.GUIDES[name]
        if step > 2:
            assert "Tomas registradas" in shown(app) and "acierto" not in shown(app) and "corte" not in shown(app)
        bench.takes(1)
    assert "CANDIDATO" in shown(app) and app.count["text"] == "Diecisiete de diecisiete"
    assert app.listen["state"] == "disabled"
    app.start()
    assert bench.run.call_count == 17
    app.copy.invoke()
    text = bench.copy.call_args.args[0]
    assert "El candidato cumple" in text and not any(p.name in text for p in (USB, OUT))


def test_cada_toma_recibe_solo_la_preparacion_y_sus_propias_senales(bench):
    bench.takes(4)
    calls = [c.args for c in bench.run.call_args_list]
    assert [c[1] for c in calls] == [0, 1, 2, 3] and all(c[2] == (USB, OUT) for c in calls)
    assert [c[3] for c in calls] == [(), (FIRST,), (FIRST, SECOND), (FIRST, SECOND)]
    assert len({id(c[4]) for c in calls}) == 4


@pytest.mark.parametrize("step", [lab.STEPS.index(s) for s in (lab.VOICE, lab.SOFT, lab.KEYS, lab.MIXED)])
def test_pinta_la_senal_y_despues_la_anota(bench, step, monkeypatch):
    app, go, painted = bench.app, Event(), []
    bench.takes(step)
    name = lab.STEPS[step]

    def slow(voice, i, chosen, prepared, marks, token, notify):
        notify("background")
        marks.frame = 7
        notify("playing")
        go.wait(3)
        go.clear()
        for cue in lab.CUES[name]:
            notify(cue)
            go.wait(3)
            go.clear()
        notify("analysis")
        return result(i)

    bench.run.side_effect = slow
    app.start()
    marks = app.marks
    show, paint = marks.show, app.root.update_idletasks
    monkeypatch.setattr(app.root, "update_idletasks", lambda: painted.append("pintada") or paint())
    marks.show = lambda cue: painted.append(cue) or show(cue)
    bench.wait(lambda: "Espera la señal" in app.state["text"])
    assert "Quedan" in app.count["text"] and not marks.seen
    for cue in lab.CUES[name]:
        painted.clear()
        go.set()
        bench.wait(lambda: cue in marks.seen)
        assert app.state["text"] == practica18a3.SHOWN[name, cue] and painted[-2:] == ["pintada", cue]
        assert marks.seen[cue] == 7 and "EN USO" in app.mic["text"]
    go.set()
    bench.wait()
    assert "CERRADO" in app.mic["text"]


def test_en_silencio_no_anuncia_ninguna_senal(bench):
    app, go = bench.app, Event()

    def slow(voice, i, chosen, prepared, marks, token, notify):
        notify("playing")
        go.wait(3)
        return result(i)

    bench.run.side_effect = slow
    app.start()
    bench.wait(lambda: "Quedan" in app.count["text"])
    assert "en silencio" in app.state["text"] and "señal" not in app.state["text"]
    go.set()
    bench.wait()


def test_cancelar_o_minimizar_descarta_y_no_anota_senales_tardias(bench):
    app = bench.app
    bench.takes(3)
    for stop in (app.cancel, lambda: app.unmap(Mock(widget=app.root))):
        started = Event()

        def slow(voice, i, chosen, prepared, marks, token, notify):
            started.set()
            token.wait(3)
            notify(lab.SPEAK)
            return result(i)

        bench.run.side_effect = slow
        app.start()
        marks = app.marks
        assert started.wait(3)
        stop()
        bench.wait()
        assert not marks.seen and len(app.history) == 3 and "Cancelado" in app.state["text"]
    assert app.discarded["canceladas"] == 2


def test_repetir_deja_constancia_de_lo_que_dio_el_candidato(bench):
    app = bench.app
    bench.takes(1)
    app.repeat.invoke()  # La preparación se puede repetir y no tiene resultado.
    assert not app.redone and not app.history
    bench.run.side_effect = lambda voice, step, *_: result(step, None)
    bench.takes(4)
    app.repeat.invoke()
    app.repeat.invoke()
    assert app.redone == [(3, lab.MISSED), (2, lab.CLEAN)]
    assert len(app.history) == 2 and "omisión" not in shown(app)
    assert "Repetida la 4, voz normal\n" in app.summary() and "omisión" not in app.summary()
    bench.run.side_effect = lambda voice, step, *_: result(step)
    bench.takes(15)
    assert "Repetida la 4, voz normal: el candidato dio «omisión»" in app.summary()
    app.again.invoke()
    assert app.redone and app.history
    app.again.invoke()
    assert not app.redone and not app.history and app.discarded["repetidas"] == 0


def test_la_copia_parcial_sirve_de_diagnostico_sin_adelantar_resultados(bench):
    app = bench.app
    bench.run.side_effect = [FIRST, SECOND, result(2), lab.TrialError("Se perdió la señal."), result(3, None),
                             made(lab.KEYS, rest=False), *(result(i) for i in range(5, 17))]
    bench.takes(6)
    app.copy.invoke()
    text = bench.copy.call_args.args[0]
    for part in ("5 de 17 tomas", "No evaluable la 5, teclado: sin alineación", "Fallida la 4: Se perdió la señal.",
                 "1 fallidas"):
        assert part in text and "resultados aparecen al" in text, part
    assert not any(word in text for word in ("omisión", "acierto", "CANDIDATO", "6/8", "sin corte"))
    bench.takes(12)
    app.copy.invoke()
    assert "CANDIDATO" in bench.copy.call_args.args[0] and "omisión" in bench.copy.call_args.args[0]


def test_un_fallo_de_captura_no_avanza_y_consta(bench):
    app = bench.app
    bench.takes(2)
    bench.run.side_effect = lab.TrialError("Se perdió audio.")
    bench.takes(1)
    assert len(app.history) == 2 and app.state["text"] == "Se perdió audio." and app.listen["state"] == "normal"
    assert "Fallida la 3: Se perdió audio." in app.summary()


def test_avisa_si_las_tomas_no_se_pueden_evaluar_sin_revelar_resultados(bench):
    bench.run.side_effect = lambda voice, step, *_: result(step) if step < 2 else made(lab.STEPS[step], rest=False)
    bench.takes(4)
    assert "No se pudieron evaluar del todo: 2" in shown(bench.app) and "alineación" not in shown(bench.app)


def test_los_equipos_no_se_cambian_a_mitad_y_un_volumen_bajo_se_avisa(bench):
    app = bench.app
    quiet = lab.Fitted(eco.Calibration(FIRST.model, -58., -50., 6.), 48000)
    bench.run.side_effect = lambda voice, step, *_: quiet if step == 0 else result(step)
    bench.takes(1)
    assert "se oye poco" in app.guide["text"]
    assert all(str(box["state"]) == "disabled" for box in (app.source, app.dest)) and app.update["state"] == "disabled"


def test_sin_silero_no_deja_empezar(bench):
    app = bench.app
    app.clip = None
    bench.load.side_effect = lab.TrialError("Falta el detector local de voz, Silero.")
    app.refresh()
    app.start()
    bench.wait()
    assert "Silero" in app.state["text"] and "Cargar" in app.listen["text"]
    bench.run.assert_not_called()


def test_teclear_asdf_no_activa_nada(bench):
    app = bench.app
    for key in "asdf":
        app.root.event_generate(f"<Key-{key}>")
        app.root.event_generate(f"<KeyRelease-{key}>")
    app.root.update()
    bench.run.assert_not_called()
    assert app.job is None
    assert not [b for b in app.root.bind() if b not in ("<KeyRelease-F8>", "<Key-Escape>", "<Unmap>")]
