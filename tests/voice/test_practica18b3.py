"""La ventana de la 18B.3 con el núcleo real y la captura, la voz y el proveedor simulados. Sin audio, red ni portapapeles."""
import gc
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
pytest.importorskip("av")
from alfred.model import ModelError
from alfred.voice import frase, intervencion as base, observacion as obs, redireccion as lab
from alfred.voice.capture import CaptureCancelled
from alfred.voice.cortes import TrialError
import practica18b3
from .test_practica18a import OUT, PORTS, USB
from .test_practica18b2 import everywhere
from .test_redireccion import FIRST, HEARD, QUESTION, READY, SECOND, Provider, trial

VOICE = np.sin(np.arange(4200) * .7).astype("float32") * .3  # 4.2 segundos a 1000 Hz.


def result(end):
    """Lo que devuelve la captura de un ensayo que acabaría así."""
    take = trial(end).take
    return take, HEARD if take.phrase and not take.phrase.refusal else None


@pytest.fixture
def make(monkeypatch):
    made = []

    def build(*replies, real=False):
        try:
            root = tk.Tk()
        except tk.TclError:
            pytest.skip("Tk sin pantalla disponible")
        root.withdraw()
        bench = SimpleNamespace(errors=[], copy=Mock(), stop={}, plan=[], mics=[], spoke=[], root=root)
        made.append(bench)
        root.report_callback_exception = lambda *exc: bench.errors.append(exc)
        monkeypatch.setattr(root, "clipboard_clear", Mock())
        monkeypatch.setattr(root, "clipboard_append", bench.copy)

        def pause(phase, cancel):
            """Detiene el hilo de audio en una fase hasta que la prueba lo suelte o se cancele."""
            if phase in bench.stop:
                bench.stop[phase][0].set()
                while not bench.stop[phase][1].wait(.01):
                    if cancel.is_set():
                        break

        def listen(voice, script, cues, chosen, prepared, marks, cancel, notify):
            assert not cues and chosen == (USB, OUT) and list(prepared) == READY
            bench.mics.append(len(script) / voice.hz)
            for phase in ("background", "playing", ("route", frase.DETECTOR, obs.LISTENING)):
                notify(phase)
            pause("listening", cancel)
            take, text = bench.plan.pop(0) if bench.plan else result(lab.ANSWERED)
            if isinstance(take, Exception):
                raise take
            if take.phrase:
                notify(("route", frase.DETECTOR, obs.DETECTED))
                pause("talking", cancel)
            notify("closing")
            notify("unclosed" if take.fault == obs.UNCLOSED else "analysis")
            if cancel.is_set():
                raise InterruptedError
            if text:
                notify("transcribing")
                pause("transcribing", cancel)
            if cancel.is_set():
                raise InterruptedError
            return take, text

        def play(samples, hz, cancel, ready):
            bench.spoke.append(len(samples))
            ready()
            pause("speaking", cancel)
            if cancel.is_set():
                raise CaptureCancelled

        monkeypatch.setattr(lab.frase, "measure", lambda voice, step, *_: (READY[step], None))
        monkeypatch.setattr(lab.frase, "listen", listen)
        monkeypatch.setattr(lab, "speaker", lambda chosen: play)
        replies = [lambda r=r: (bench.waits("thinking"), r)[1] for r in replies or (FIRST, SECOND, FIRST, FIRST)]
        bench.waits = lambda phase: pause(phase, bench.app.job or Event())
        bench.provider = Provider(*replies)
        session = lab.SesionDirigida(bench.provider, lab.SENDS if real else 40)
        clips = {n: np.zeros(8000) for n in base.PHRASES}
        voice = frase.Voice(clips, 1000, None, {n: .5 for n in clips}, object())
        reader = lab.Reader(SimpleNamespace(hz=1000, render=lambda *_, **__: VOICE.copy()))
        monkeypatch.setattr(reader, "_prepare", lambda part, final, cancel: SimpleNamespace(
            samples=VOICE.copy(), first=0., last=4., ready=0.))
        bench.engine = lab.Engine(voice, reader, session, not real)
        app = bench.app = practica18b3.Practica18B3(root, Mock(return_value=(bench.engine, PORTS)), Mock(return_value=PORTS), real=real)

        def wait(until=lambda: app.job is None):
            limit = monotonic() + 6
            while not until():
                root.update()
                assert not bench.errors and monotonic() < limit, app.state["text"]
                sleep(.002)

        def hold(phase):
            bench.stop[phase] = Event(), Event()

        def reach(phase):
            wait(bench.stop[phase][0].is_set)
            for _ in range(20):
                root.update(), sleep(.002)

        def release(phase):
            bench.stop.pop(phase)[1].set()

        def review():
            wait(lambda: app.review is not None)

        def ready(question=QUESTION):
            wait()
            for _ in range(2):
                app.start(), wait()
            write(app.entry, question)

        bench.wait, bench.hold, bench.reach, bench.release, bench.review, bench.ready = wait, hold, reach, release, review, ready
        wait()
        return bench

    yield build
    for bench in made:
        for _, free in bench.stop.values():
            free.set()
        bench.app.destroy()
        assert not bench.errors
        bench.__dict__.clear()
    made.clear()
    gc.collect()


def write(widget, text):
    widget.delete("1.0", "end")
    widget.insert("1.0", text)


def shown(app):
    return app.detail.get("1.0", "end")


def on(app):
    return [str(b["state"]) == "normal" for b in (app.drop, app.alone, app.send)]


def copied(bench):
    bench.app.copy.invoke()
    return bench.copy.call_args.args[0]


# Antes de empezar

def test_abre_en_simulacion_y_no_hace_nada_por_su_cuenta(make):
    bench = make()
    app, text = bench.app, everywhere(bench.root)
    assert "SIMULACIÓN" in bench.root.title() and "SIMULACIÓN   ·   Respuestas de prueba" in text and "OpenAI" not in text
    assert "no entienden lo que dices" in shown(app) and "el micrófono está abierto y puedes interrumpirla" in shown(app)
    assert app.entry.get("1.0", "end-1c") == lab.QUESTION and "PID" in lab.QUESTION and str(app.entry["state"]) == "normal"
    assert "CERRADO" in app.mic["text"] and on(app) == [False] * 3 and not bench.mics and not bench.provider.requests
    assert [str(b["takefocus"]) for b in (app.drop, app.alone, app.send)] == ["0"] * 3


def test_el_modo_real_se_distingue_y_avisa_del_coste(make):
    bench = make(real=True)
    app, text = bench.app, everywhere(bench.root)
    assert "MODO REAL" in bench.root.title() and "puede generar costes" in text and "SIMULACIÓN" not in text
    assert "Son dos como máximo" in shown(app) and app.STEPS == lab.REAL_STEPS and not bench.provider.requests
    bench.ready()
    app.start(), bench.review()
    assert "Enviar esta pregunta a OpenAI" == app.send["text"] and "Puede generar costes" in app.hint["text"]
    assert on(app) == [True, False, True] and app.edit.get("1.0", "end-1c") == QUESTION and not bench.provider.requests
    assert "CERRADO" in app.mic["text"] and not bench.mics


# Una sesión

def test_la_serie_corta_completa(make):
    bench = make()
    app, silent = bench.app, result(lab.SILENT)
    bench.ready()
    app.start(), bench.review()
    assert app.edit.get("1.0", "end-1c") == HEARD and on(app) == [True] * 3 and "CERRADO" in app.mic["text"]
    assert f"Tú: {QUESTION}" in shown(app) and FIRST in shown(app) and SECOND not in shown(app)
    assert len(bench.provider.requests) == 1
    app.send.invoke(), bench.wait()
    assert SECOND in shown(app) and "confirmada y respondida" in shown(app) and len(bench.provider.requests) == 2
    assert on(app) == [False] * 3 and app.edit.get("1.0", "end-1c") == ""
    app.start(), bench.review()
    assert SECOND not in shown(app) and HEARD not in shown(app)  # La conversación anterior ya no está.
    app.drop.invoke(), bench.wait()
    bench.plan.append(silent)
    app.start(), bench.wait()
    text = copied(bench)
    assert app.state["text"] == "Resumen copiado" and "3 de 3 ensayos salieron como pedía la consigna" in text
    assert "cortes 2 · detecciones sin corte 0" in text and "Textos mostrados 2 · confirmados 1 · descartados 1" in text
    assert "Peticiones al proveedor simulado 4, respondidas 4" in text and len(bench.provider.requests) == 4
    for secret in ("noria", "freno", USB.name, OUT.name):
        assert secret not in text


def test_el_estado_del_microfono_en_cada_fase(make):
    bench = make()
    app = bench.app
    bench.ready()
    for phase in ("thinking", "listening", "talking", "transcribing", "speaking"):
        bench.hold(phase)
    app.start()
    bench.reach("thinking")
    assert "CERRADO" in app.mic["text"] and "prueba" in app.state["text"] and str(app.entry["state"]) == "disabled"
    bench.release("thinking"), bench.reach("listening")
    assert "EN USO" in app.mic["text"] and app.state["text"] == "Ya puedes interrumpir" and on(app) == [False] * 3
    bench.release("listening"), bench.reach("talking")
    assert "ABIERTO" in app.mic["text"] and "Termina la frase" in app.state["text"]
    bench.release("talking"), bench.reach("transcribing")
    assert "CERRADO" in app.mic["text"] and "Transcribiendo" in app.state["text"]
    bench.release("transcribing"), bench.review()
    app.send.invoke(), bench.reach("speaking")
    assert "CERRADO" in app.mic["text"] and app.state["text"] == "Serena responde" and SECOND in shown(app)
    bench.release("speaking"), bench.wait()


def test_en_el_control_no_invita_a_hablar(make):
    bench = make()
    app = bench.app
    bench.ready()
    for button in (app.send, app.drop):
        app.start(), bench.review(), button.invoke(), bench.wait()
    bench.hold("listening")
    bench.plan.append(result(lab.SILENT))
    app.start(), bench.reach("listening")
    assert app.state["text"] == "Escucha a Serena…" and "No hables" in app.guide["text"]
    bench.release("listening"), bench.wait()


# Confirmar

def test_doble_clic_envia_una_vez(make):
    bench = make()
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    action = app.send["command"]
    app.send.invoke()
    assert on(app) == [False] * 3 and app.edit.get("1.0", "end-1c") == ""  # Sin esperar a nada.
    for _ in range(3):
        app.send.invoke(), bench.root.tk.call(action)
    app.drop.invoke(), app.alone.invoke()
    bench.wait()
    assert len(bench.provider.requests) == 2 and app.history[-1].end == lab.ANSWERED


def test_ninguna_tecla_decide(make):
    bench = make()
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    app.edit.focus_force()
    for widget in (app.edit, bench.root, app.send):
        for key in ("<Return>", "<space>", "<KeyRelease-F8>", "<Tab>", "s"):
            widget.event_generate(key), bench.root.update()
    assert app.review is not None and len(bench.provider.requests) == 1 and bench.root.focus_get() is not app.send
    assert all(w.bind(key) for w in (app.entry, app.edit) for key in ("<Return>", "<Tab>"))
    assert "\n" not in app.edit.get("1.0", "end-1c") and app.entry.get("1.0", "end-1c") == QUESTION


def test_corregir_y_textos_no_validos(make):
    bench = make()
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    for bad, why in (("", "Revisa"), ("recuerda que la noria es azul", "no guardo recuerdos")):
        write(app.edit, bad), app.send.invoke()
        assert why in app.hint["text"] and app.review is not None and len(bench.provider.requests) == 1
    write(app.edit, "¿Qué es la palanca?"), app.send.invoke(), bench.wait()
    assert bench.provider.requests[1].items[-1].text == "¿Qué es la palanca?" and app.history[-1].edited
    assert "Tú: ¿Qué es la palanca?" in shown(app) and HEARD not in shown(app)


def test_sin_decidir_caduca_y_se_nota(make, monkeypatch):
    bench = make()
    app = bench.app
    bench.ready()
    monkeypatch.setattr(lab, "DECIDE", .4)
    app.start(), bench.review()
    bench.root.update(), sleep(.05), bench.root.update()
    assert "no se envía" in app.count["text"]
    bench.wait()
    assert on(app) == [False] * 3 and app.review is None
    app.send.invoke()
    assert app.history[-1].end == lab.EXPIRED and len(bench.provider.requests) == 1
    assert "caducó" in shown(app) and app.edit.get("1.0", "end-1c") == ""


def test_yo_no_hable_durante_la_revision_o_sin_texto(make):
    bench = make(FIRST, FIRST, FIRST, FIRST)
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.alone.invoke(), bench.wait()
    assert app.history[-1].alone and on(app) == [False] * 3 and "Resultado: falso corte · " in shown(app)
    assert "no habías hablado" in shown(app)
    take, _ = result(lab.ANSWERED)
    bench.plan += [(frase.replace(take, phrase=frase.replace(take.phrase, refusal=r)), None) for r in (frase.LIMIT, frase.DOUBTFUL)]
    app.start(), bench.wait()
    assert "más corta" in app.hint["text"] and "límite de seis segundos" in shown(app)
    app.repeat.invoke(), app.start(), bench.wait()
    assert "más corta" not in app.hint["text"]
    assert on(app) == [False, True, False] and not app.history[-1].alone and "Si no habías hablado" in app.hint["text"]
    app.alone.invoke(), app.alone.invoke()
    assert app.history[-1].alone and bench.engine.tally[lab.ALONE] == 2 and on(app) == [False] * 3
    late = frase.replace(take, stop=frase.replace(take.stop, given=11.), phrase=frase.replace(take.phrase, refusal=frase.DOUBTFUL))
    bench.plan.append((late, None))
    app.repeat.invoke(), app.start(), bench.wait()  # Tampoco una detección sin corte es siempre de la persona.
    assert on(app) == [False, True, False] and "Resultado: detección al final" in shown(app)
    app.alone.invoke()
    assert app.history[-1].alone and "Resultado: falsa detección al final" in shown(app)
    text = copied(bench)
    assert "En el 3, a" in text and "En el 4, a" in text and "no explican la causa" in text and "noria" not in text


@pytest.mark.parametrize("real", [False, True])
@pytest.mark.parametrize("given, cut", [(10.98, True), (11., False), (11.06, False)])
def test_la_pantalla_dice_si_se_detecto_al_final(make, real, given, cut):
    """Lo que se confirma tiene que describir el aviso que se va a enviar."""
    bench = make(real=real)
    app = bench.app
    bench.ready()
    take, text = result(lab.ANSWERED)
    bench.plan.append((frase.replace(take, stop=frase.replace(take.stop, given=given)), text))
    app.start()
    if real:
        bench.review()
        assert "al final" not in app.guide["text"] + app.hint["text"]
        app.send.invoke()
        bench.wait(lambda: app.review is not None and not app.review.question)
    bench.review()
    assert ("no consta que la lectura se acortara" in app.guide["text"]) == (not cut) and on(app) == [True] * 3
    assert "CERRADO" in app.mic["text"]
    if real:
        assert ("que la cortaste" in app.hint["text"], "que hablaste al final" in app.hint["text"]) == (cut, not cut)
    app.send.invoke(), bench.wait()
    note = bench.provider.requests[1].items[1].text
    assert (lab.INTERRUPTED in note) == cut and len(bench.provider.requests) == 2
    assert ("no consta que se acortara la lectura · confirmada y respondida" in shown(app)) == (not cut)


# Cancelar

@pytest.mark.parametrize("phase, sent", [("thinking", 1), ("listening", 1), ("talking", 1), ("transcribing", 1), ("review", 1),
                                         ("speaking", 2)])
@pytest.mark.parametrize("how", ["esc", "minimizar"])
def test_cancelar_detiene_todo_y_descarta_lo_tardio(make, phase, sent, how):
    bench = make()
    app = bench.app
    bench.ready()
    if phase != "review":
        bench.hold(phase)
    app.start()
    if phase in ("review", "speaking"):
        bench.review()
    if phase == "speaking":
        app.send.invoke()
    if phase != "review":
        bench.reach(phase)
    late = app.review
    if how == "esc":
        app.cancel()
    else:
        app.unmap(SimpleNamespace(widget=bench.root))
    assert app.review is None and on(app) == [False] * 3 and "ancelando" in app.state["text"]
    assert ("ya está cerrado" in app.state["text"]) == (phase not in ("listening", "talking"))
    app.send.invoke(), app.confirm(), app.not_me()
    bench.wait()
    assert len(app.history) == 2 and app.discarded["canceladas"] == 1 and len(bench.provider.requests) == sent
    assert "Cancelado" in app.state["text"] and "ya había recibido" in app.guide["text"] and "CERRADO" in app.mic["text"]
    assert app.edit.get("1.0", "end-1c") == "" and not (late and late.confirm(HEARD))
    assert (SECOND in shown(app)) == (phase == "speaking")


def test_cancelar_antes_de_enviar_no_dice_que_se_envio(make):
    bench = make(real=True)
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.drop.invoke(), bench.wait()
    assert not bench.provider.requests and "Cancelado" in app.state["text"] and "salido" not in app.guide["text"]
    assert len(app.history) == 2 and not bench.mics


def test_cerrar_la_ventana_durante_la_decision(make):
    bench = make()
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    late = app.review
    app.close()
    limit = monotonic() + 5
    while not app.closed and monotonic() < limit:
        bench.root.update(), sleep(.002)
    while not bench.provider.closed and monotonic() < limit:
        sleep(.002)
    assert app.closed and bench.provider.closed and len(bench.provider.requests) == 1 and not app.talk and app.review is None
    assert not late.confirm(HEARD)


def test_una_decision_que_llega_tarde_no_se_muestra(make):
    bench = make()
    app = bench.app
    bench.ready()
    bench.hold("listening")
    app.start(), bench.reach("listening"), app.cancel()
    app.phase(lab.Review(HEARD), monotonic()), app.phase(lab.Said("Alfred", SECOND), monotonic())
    app.phase("speaking", monotonic())
    assert app.review is None and HEARD not in everywhere(bench.root) and SECOND not in everywhere(bench.root)
    bench.wait()


# Fallos

def test_un_fallo_de_la_ia_se_cuenta_sin_repetir(make):
    bench = make(FIRST, ModelError("Sin saldo."))
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.send.invoke(), bench.wait()
    assert app.state["text"] == "Sin saldo." and "ya había recibido" in app.guide["text"] and len(bench.provider.requests) == 2
    assert len(app.history) == 2 and "Falló el 3: Sin saldo." in copied(bench) and not bench.spoke


def test_un_cierre_sin_confirmar_impide_otro_ensayo(make):
    bench = make()
    app = bench.app
    bench.ready()
    take, _ = result(lab.ANSWERED)
    bench.plan.append((frase.replace(take, fault=obs.UNCLOSED, phrase=frase.replace(take.phrase, refusal=obs.UNCLOSED)), None))
    app.start(), bench.wait()
    assert app.unclosed and "SIN CONFIRMAR" in app.mic["text"] and str(app.listen["state"]) == "disabled"
    app.start()
    assert app.job is None and len(bench.mics) == 1 and "no confirmó el cierre" in copied(bench)


def test_un_fallo_de_captura_no_envia_nada(make):
    bench = make()
    app = bench.app
    bench.ready()
    bench.plan.append((TrialError("El audio falló."), None))
    app.start(), bench.wait()
    assert app.state["text"] == "El audio falló." and len(bench.provider.requests) == 1 and on(app) == [False] * 3


def test_una_pregunta_no_valida_no_empieza(make):
    bench = make()
    app = bench.app
    bench.ready("recuerda que la noria es azul")
    app.start()
    assert app.job is None and "Revisa" in app.state["text"] and "recuerdos" in app.guide["text"] and not bench.provider.requests


# Modo real

def test_en_modo_real_nunca_hay_una_tercera_consulta(make):
    bench = make(FIRST, SECOND, SECOND, real=True)
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.send.invoke(), bench.wait(lambda: app.review is not None and not app.review.question)
    assert app.send["text"] == "Enviar a OpenAI texto y contexto" and "la respuesta anterior" in app.hint["text"]
    app.drop.invoke(), bench.wait()
    assert len(bench.provider.requests) == 1 and app.history[-1].end == lab.DISCARDED
    # Repetir con la misma pregunta no gasta nada. Con otra haría falta una consulta más de las que quedan.
    app.repeat.invoke()
    write(app.entry, "Otra pregunta"), app.start()
    assert app.job is None and app.guide["text"] == lab.CHANGED
    write(app.entry, QUESTION), app.start(), bench.review()
    assert not app.review.question and len(bench.provider.requests) == 1
    app.send.invoke(), bench.wait()
    assert len(bench.provider.requests) == 2 and "Peticiones a OpenAI 2" in copied(bench) and "Modo: REAL" in copied(bench)
    app.repeat.invoke(), app.start()
    assert app.job is None and app.guide["text"] == lab.SPENT and len(bench.provider.requests) == 2


def test_cancelar_en_modo_real_dice_que_no_se_deshace(make):
    bench = make(real=True)
    app = bench.app
    bench.ready()
    bench.hold("listening")
    app.start(), bench.review(), app.send.invoke(), bench.reach("listening"), app.cancel(), bench.wait()
    assert "no se puede deshacer" in app.guide["text"] and "OpenAI" in app.guide["text"]
    assert "no la envía otra vez" in app.guide["text"] and len(bench.provider.requests) == 1
    bench.stop.clear()
    bench.hold("speaking")
    app.start(), bench.review(), app.send.invoke(), bench.reach("speaking"), app.cancel(), bench.wait()
    assert "no se puede deshacer" in app.guide["text"] and "otra vez" not in app.guide["text"]  # Ya no quedan consultas.


def test_reiniciar_borra_la_conversacion(make):
    bench = make()
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.send.invoke(), bench.wait()
    app.again.invoke(), app.again.invoke()
    assert not app.history and not app.talk and QUESTION not in shown(app) and "Escribes una pregunta" in shown(app)


def test_se_elige_el_modo_real_solo_con_su_opcion():
    source = open(practica18b3.__file__, encoding="utf-8").read()
    assert 'real="--real" in sys.argv[1:]' in source
    with patch.object(lab, "load") as load, patch.object(practica18b3.Practica18B2, "__init__", side_effect=RuntimeError) as base_init:
        for real in (False, True):
            with pytest.raises(RuntimeError):
                practica18b3.Practica18B3(None, real=real)
            base_init.call_args.args[1](Event())
            assert load.call_args.kwargs == {"simulated": not real}
