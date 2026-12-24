"""La ventana de la 18B.2 sin abrir audio, pantalla visible ni portapapeles real."""
import gc
import sys
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
pytest.importorskip("av")
from alfred.voice import frase, intervencion as lab, observacion as obs
from alfred.voice.frase import CUT, DOUBT, END, FIRST, GOOD, LEAK, SENSE
from alfred.voice.intervencion import KEYS, SPEAK
import practica18b2
from .test_frase import SECRET, Device, acting, clips, made, perfect, prepared, said, seen, voices  # noqa: F401
from .test_parada import history
from .test_practica18a import OUT, PORTS, USB

CLIPS = frase.Voice({n: np.zeros(8000) for n in lab.PHRASES}, 1000, None, {n: .5 for n in lab.PHRASES}, object())
READY = history([])
RESULTS = "corte útil", "falso corte", "omisión", "umple", "Principal", "Valoraste"


def result(step):
    take = (*READY, *perfect()[0])[step]
    return take, SECRET if step >= 2 and take.phrase else None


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
    app = bench.app = practica18b2.Practica18B2(root, bench.load, Mock(return_value=PORTS), bench.run)

    def wait(until=lambda: app.job is None):
        limit = monotonic() + 6
        while not until():
            root.update()
            assert not bench.errors and monotonic() < limit
            sleep(.002)

    def rate():
        if app.pending:
            app.good.invoke() if str(app.good["state"]) == "normal" else app.options[CUT, frase.WHOLE].invoke()

    def takes(n, rated=True):
        for _ in range(n):
            app.start()
            wait()
            if rated:
                rate()

    def copied():
        app.copy.invoke()
        return bench.copy.call_args.args[0]

    bench.wait, bench.takes, bench.rate, bench.copied = wait, takes, rate, copied
    wait()
    yield bench
    app.destroy()
    assert not bench.errors
    bench.reset_mock(return_value=True, side_effect=True)
    del bench, app, root, wait, takes, rate, copied
    gc.collect()


def shown(app):
    return app.detail.get("1.0", "end")


def on(app):
    return {q for (q, _), b in app.options.items() if str(b["state"]) == "normal"}


def everywhere(widget):
    """Todo el texto de la ventana."""
    texts = [str(widget["text"])] if "text" in widget.keys() else [widget.get("1.0", "end")] if isinstance(widget, tk.Text) else []
    return " ".join(texts + [everywhere(w) for w in widget.winfo_children()])


def test_antes_de_abrir_explica_que_seguira_escuchando(bench):
    app = bench.app
    bench.run.assert_not_called()
    text = shown(app)
    assert app.chosen == (USB, OUT) and "Toma 1 de 10" in app.count["text"] and "18B.2" in app.root.title()
    assert "sigue abierto" in text and "pausa de un segundo" in text and "seis" in text and "no obedece" in text
    assert "sigue abierto" in app.NOTE and not on(app) and "CERRADO" in app.mic["text"] and str(app.good["state"]) == "disabled"
    assert "no se transcribe" not in everywhere(app.root)


def test_cada_toma_tiene_su_consigna_sin_llamar_a_alfred(bench):
    app = bench.app
    for step, name in enumerate(frase.STEPS):
        assert app.guide["text"] == app.GUIDES[name] and name in app.count["text"]
        assert all((name, cue) in app.SHOWN for cue in frase.signals(name))
        if name in practica18b2.SAY:
            assert practica18b2.SAY[name] in app.GUIDES[name] and practica18b2.SAY[name] in app.SHOWN[name, SPEAK]
            assert "Alfred" not in app.GUIDES[name] + app.SHOWN[name, SPEAK]
        bench.takes(1)
    assert app.state["text"] == "Prueba terminada" and set(app.felt) == set(range(2, 10))
    calls = [c.args for c in bench.run.call_args_list]
    assert [c[1] for c in calls] == list(range(10)) and all(list(c[3]) == READY[:i] for i, c in enumerate(calls))
    # Nada de lo que se pide decir llega a la toma.
    assert not any(t in repr(c[1:]) for c in calls for t in practica18b2.SAY.values() if len(t) > 3)


def test_el_texto_vive_hasta_terminar_de_valorarlo(bench):
    app = bench.app
    bench.takes(3)
    bench.takes(1, rated=False)
    assert app.pending and SECRET in shown(app) and on(app) == set(frase.ASKED) and "Valora" in app.state["text"]
    assert "CERRADO" in app.mic["text"] and str(app.listen["state"]) == "disabled"
    calls = bench.run.call_count
    app.start(), app.root.event_generate("<KeyRelease-F8>"), app.root.update()
    assert bench.run.call_count == calls and SECRET not in bench.copied()
    for question, text in ((CUT, "Tardío"), (FIRST, "Sí"), (SENSE, DOUBT), (END, "No"), (FIRST, "No")):
        app.options[question, text].invoke()
        assert SECRET in shown(app) and app.options[question, text]["bg"] == practica18b2.GREEN
    app.options[LEAK, "No"].invoke()
    assert app.felt[3] == {CUT: "Tardío", FIRST: "No", SENSE: DOUBT, END: "No", LEAK: "No"} and not app.pending
    assert app.text is None and SECRET not in everywhere(app.root) and not on(app)
    assert app.guide["text"] == app.GUIDES[KEYS] and bench.run.call_count == calls


def test_con_un_clic_basta_si_todo_fue_bien(bench):
    app = bench.app
    bench.takes(3)
    bench.takes(1, rated=False)
    app.good.invoke()
    assert app.felt[3] == GOOD and app.felt[3] is not GOOD and not app.pending


@pytest.mark.parametrize("refusal", [None, *practica18b2.REFUSED])
def test_sin_texto_solo_se_pregunta_el_corte_y_se_dice_por_que(bench, refusal):
    app = bench.app
    phrase = said(refusal, frase.LIMIT if refusal == frase.LIMIT else frase.PAUSED) if refusal else None
    take = made(2, 5.6 if refusal else None, phrase=phrase)
    bench.takes(2)
    bench.run.side_effect = lambda *_: (take, None)
    bench.takes(1, rated=False)
    assert app.pending and on(app) == {CUT} and str(app.good["state"]) == "disabled" and "No hay ningún texto" in shown(app)
    assert (practica18b2.REFUSED[refusal] if refusal else "Serena no se calló") in shown(app)
    app.all_good()
    assert app.pending and not app.felt
    app.options[CUT, "Limpio"].invoke()
    assert not app.pending and app.felt[2] == {CUT: "Limpio"}


def test_teclear_no_responde_por_la_persona(bench):
    app = bench.app
    bench.takes(3)
    bench.takes(1, rated=False)
    for key in ("a", "s", "d", "f", "space", "Return"):
        app.root.event_generate(f"<Key-{key}>"), app.root.event_generate(f"<KeyRelease-{key}>")
    app.root.update()
    assert app.pending and 3 not in app.felt and all(not int(b["takefocus"]) for b in (*app.options.values(), app.good))


def test_el_balance_espera_a_la_ultima_respuesta_y_nunca_lleva_el_texto(bench):
    app = bench.app
    bench.takes(9)
    bench.takes(1, rated=False)
    for question in (FIRST, SENSE, END, LEAK):
        assert not any(w in shown(app) + bench.copied() for w in RESULTS) and "falta valorar" in bench.copied()
        app.options[question, GOOD[question]].invoke()
    assert app.pending
    app.options[CUT, "Limpio"].invoke()
    final = bench.copied()
    assert not app.pending and final.strip() == shown(app).strip() and "Cumple el objetivo" in final
    assert not any(w in final for w in (SECRET, USB.name, OUT.name, *practica18b2.SAY.values()) if len(w) > 3)


def test_repetir_o_reiniciar_borra_texto_y_respuestas(bench):
    app = bench.app
    bench.takes(3)
    bench.takes(1, rated=False)
    app.options[FIRST, "No"].invoke()
    app.repeat.invoke()
    assert app.text is None and SECRET not in everywhere(app.root) and 3 not in app.felt and len(app.history) == 3
    assert SECRET not in repr(app.redone) and "primera palabra: no" in app.redone[0][1]
    bench.takes(1, rated=False)
    app.again.invoke(), app.again.invoke()
    assert app.text is None and not app.felt and not app.history and SECRET not in everywhere(app.root)


# Durante la toma

def held(bench, *phases):
    """Una toma que se queda en la última fase hasta que se libera."""
    free, reached = Event(), Event()

    def slow(voice, i, chosen, before, marks, token, notify):
        for p in phases:
            notify(p)
        reached.set()
        free.wait(5)
        return result(i)
    bench.run.side_effect = slow
    bench.app.start()
    bench.wait(reached.is_set)
    for _ in range(20):
        bench.app.root.update()
        sleep(.005)
    return free


HEARD = "route", frase.DETECTOR, obs.DETECTED


def test_tras_el_corte_se_ve_que_el_microfono_sigue_abierto(bench):
    app = bench.app
    bench.takes(3)
    free = held(bench, "background", "playing", SPEAK, HEARD, SPEAK)
    assert "MICRÓFONO ABIERTO" in app.mic["text"] and "Te escucho" in app.state["text"] and "pausa" in app.count["text"]
    free.set()
    bench.wait()
    assert "CERRADO" in app.mic["text"]


def test_una_senal_que_llega_tras_el_corte_no_se_pinta(bench):
    app = bench.app
    bench.takes(3)
    free = held(bench, "background", "playing", HEARD, SPEAK)
    assert "HABLA" not in app.state["text"] and SPEAK not in app.marks.seen
    free.set()
    bench.wait()


@pytest.mark.parametrize("how", ["escape", "minimizar"])
def test_cancelar_al_transcribir_no_ensena_nada_ni_habla_de_un_cierre_pendiente(bench, how):
    app = bench.app
    bench.takes(3)
    free = held(bench, "background", "playing", HEARD, "analysis", "transcribing")
    assert "Transcribiendo" in app.state["text"] and "CERRADO" in app.mic["text"]
    app.cancel() if how == "escape" else app.unmap(Mock(widget=app.root))
    with patch("practica18a.monotonic", lambda: monotonic() + 60):
        for _ in range(20):
            app.root.update()
            sleep(.005)
    assert "SIN CONFIRMAR" not in app.mic["text"] and "ya está cerrado" in app.state["text"] and app.job
    free.set()
    bench.wait()
    assert app.text is None and SECRET not in everywhere(app.root) and len(app.history) == 3 and app.discarded["canceladas"] == 1


def test_la_toma_siguiente_no_hereda_el_corte_ni_el_cierre(bench):
    """Tras una toma con corte y cierre, la siguiente vuelve a pintar señales y a vigilar su propio cierre."""
    app = bench.app
    bench.takes(5)
    held(bench, "background", "playing", HEARD, "analysis", "transcribing").set()
    bench.wait()
    bench.rate()
    free = held(bench, "background", "playing", SPEAK)
    assert "HABLA" in app.state["text"]
    app.cancel()
    with patch("practica18a.monotonic", lambda: monotonic() + 60):
        for _ in range(20):
            app.root.update()
            sleep(.005)
    assert "SIN CONFIRMAR" in app.mic["text"]
    free.set()
    bench.wait()


def test_un_cierre_confirmado_tras_cancelar_tampoco_alarma(bench):
    """El aviso de cierre llega cuando Esc ya estaba pulsado."""
    app = bench.app
    bench.takes(3)
    free = held(bench, "background", "playing", HEARD)
    app.cancel()
    app.events.put((app.job, "phase", "analysis"))
    with patch("practica18a.monotonic", lambda: monotonic() + 60):
        for _ in range(20):
            app.root.update()
            sleep(.005)
    assert "CERRADO" in app.mic["text"]
    free.set()
    bench.wait()


def test_cancelar_mientras_escucha_si_vigila_el_cierre(bench):
    app = bench.app
    bench.takes(3)
    free = held(bench, "background", "playing", HEARD)
    app.cancel()
    with patch("practica18a.monotonic", lambda: monotonic() + 60):
        for _ in range(20):
            app.root.update()
            sleep(.005)
    assert "SIN CONFIRMAR" in app.mic["text"]
    app.events.put((app.job, "phase", "closing"))  # Un aviso atrasado no tapa el que importa.
    app.root.update(), sleep(.06), app.root.update()
    assert "SIN CONFIRMAR" in app.mic["text"]
    free.set()
    bench.wait()


def later(app, seconds=60):
    """La ventana, vista como si hubieran pasado esos segundos."""
    with patch("practica18a.monotonic", lambda: monotonic() + seconds):
        app.deadline += seconds  # Aquí no interesa el plazo general de la toma.
        for _ in range(20):
            app.root.update()
            sleep(.005)
        app.deadline -= seconds


def test_empezar_a_cerrar_no_se_presenta_como_cerrado(bench):
    app = bench.app
    bench.takes(3)
    free = held(bench, "background", "playing", HEARD, "closing")
    assert "CERRANDO" in app.mic["text"] and "Cerrando" in app.state["text"] and "CERRADO" not in app.mic["text"]
    # El sistema no contesta. Se avisa sin que nadie pulse Esc, y no se puede iniciar otra.
    later(app)
    assert "SIN CONFIRMAR" in app.mic["text"] and "no lo confirma" in app.guide["text"] and app.job and not app.job.is_set()
    calls = bench.run.call_count
    app.start()
    assert bench.run.call_count == calls and str(app.listen["state"]) == "disabled"
    # Si al final contesta, el aviso desaparece.
    app.events.put((app.job, "phase", "analysis"))
    later(app)
    assert "CERRADO" in app.mic["text"] and "no lo confirma" not in app.guide["text"]
    free.set()
    bench.wait()
    assert app.text == SECRET and not app.unclosed


def test_un_cierre_confirmado_a_tiempo_no_alarma(bench):
    app = bench.app
    bench.takes(3)
    free = held(bench, "background", "playing", HEARD, "closing", "analysis", "transcribing")
    later(app)
    assert "CERRADO" in app.mic["text"] and "Transcribiendo" in app.state["text"]
    free.set()
    bench.wait()
    bench.rate()
    free = held(bench, "background", "playing")  # La espera anterior no pasa a la toma siguiente.
    later(app)
    assert "SIN CONFIRMAR" not in app.mic["text"]
    free.set()
    bench.wait()


@pytest.mark.parametrize("cancelled", [False, True])
def test_un_detector_atascado_bloquea_otra_toma_y_deja_copiar(bench, cancelled):
    app = bench.app
    bench.takes(3)

    def jammed(voice, i, chosen, before, marks, token, notify):
        notify(HEARD), notify("closing"), notify("analysis")
        if cancelled:
            token.set()
        notify("hung")
        raise InterruptedError if cancelled else lab.TrialError(frase.HUNG)
    bench.run.side_effect = jammed
    bench.takes(1, rated=False)
    calls = bench.run.call_count
    app.start(), app.listen.invoke(), app.repeat.invoke(), app.again.invoke(), app.again.invoke()
    assert app.job is None and bench.run.call_count == calls and len(app.history) == 3 and "CERRADO" in app.mic["text"]
    assert "el detector no terminó" in app.guide["text"] and not app.pending and app.text is None
    text = bench.copied()
    assert "El detector no terminó en la última toma" in text and "no confirmó el cierre" not in text and "Sin decisión" in text
    assert (frase.HUNG in text) != cancelled and "Resumen copiado" in app.state["text"]
    app.close()
    assert app.closed


def test_sin_confirmar_el_cierre_ese_aviso_va_primero(bench):
    app = bench.app
    bench.takes(3)

    def both(voice, i, chosen, before, marks, token, notify):
        notify("closing"), notify("unclosed"), notify("hung")
        raise lab.TrialError(frase.HUNG)
    bench.run.side_effect = both
    bench.takes(1, rated=False)
    assert "SIN CONFIRMAR" in app.mic["text"] and "no confirmó que el micrófono se cerrara" in app.guide["text"]
    assert "está cerrado" not in app.guide["text"]
    text = bench.copied()
    assert "no confirmó el cierre" in text and "El detector no terminó en la última toma" in text


def test_cerrar_la_ventana_borra_el_texto(bench):
    app = bench.app
    bench.takes(3)
    bench.takes(1, rated=False)
    assert app.text == SECRET
    app.close()
    assert app.closed and app.text is None and not app.history


def test_un_cierre_sin_confirmar_bloquea_y_conserva_el_diagnostico(bench):
    app = bench.app
    bench.takes(9)

    def stubborn(voice, i, chosen, before, marks, token, notify):
        notify(HEARD), notify("unclosed")
        return made(i, 5.6, fault=obs.UNCLOSED, phrase=said(obs.UNCLOSED)), None
    bench.run.side_effect = stubborn
    bench.takes(1, rated=False)
    calls = bench.run.call_count
    app.start()
    assert app.job is None and bench.run.call_count == calls and not app.pending and "SIN CONFIRMAR" in app.mic["text"]
    text = bench.copied()
    assert "no confirmó el cierre" in text and "Captura: no vale, cierre sin confirmar" in text and "corte: pendiente" in text


def test_sin_small_no_se_puede_iniciar(bench):
    app = bench.app
    app.clip = None
    bench.load.side_effect = lab.TrialError("Falta Small.")
    app.start()
    bench.wait()
    assert app.state["text"] == "Falta Small." and not bench.run.called and app.clip is None


def test_cabe_en_la_pantalla_en_todas_las_tomas(bench):
    app = bench.app
    tall = []
    for _ in frase.STEPS:
        app.root.update_idletasks()
        tall.append(app.root.winfo_reqheight())
        bench.takes(1, rated=False)
        app.root.update_idletasks()
        tall.append(app.root.winfo_reqheight())
        bench.rate()
    assert max(tall) <= 900 and app.root.winfo_reqwidth() <= 1000, (tall, app.root.winfo_reqwidth())


def test_una_toma_entera_con_la_ventana_congelada(bench, voices, prepared, seen):
    """El corte y el final de la frase no pasan por la ventana."""
    app = bench.app
    app.history = [*prepared(48000), *perfect()[0][:1]]
    app.felt = {2: {CUT: frase.WHOLE}}
    app.clip, app.run = voices, frase.measure
    d = Device(seen, 48000)
    real = app.MARKS

    def marks():
        made_ = real()
        d.extra = acting(voices, 3, made_, 48000)
        return made_
    app.MARKS = marks
    from .test_cortes import CHOSEN
    with patch.dict(sys.modules, {"sounddevice": d.sd}), patch.object(type(app), "chosen", CHOSEN):
        app.start()
        limit = monotonic() + 20
        while not voices.small.heard and monotonic() < limit:
            sleep(.01)  # La ventana no atiende nada hasta que la frase ya está transcrita.
        assert d.sd.Stream.return_value.close.called and not d.out[-48000:].any()
        bench.wait()
    assert app.pending and SECRET in shown(app) and app.history[3].phrase.ended == frase.PAUSED
