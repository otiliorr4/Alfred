"""La ventana de la 18B.4 con el motor real y las escuchas, la voz y el proveedor con guion. Sin audio, red ni portapapeles."""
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
from alfred.voice import charla as lab, frase, observacion as obs, redireccion as before
from alfred.voice.charla import CALLED, CUT_IN, FOLLOWED, Cue
from alfred.voice.cortes import TrialError
from alfred.voice.escucha import CloseError
import practica18b4
from .test_charla import A1, A2, A3, ONE, THREE, TWO, Scene, cut_take, refused, talked
from .test_conversacion import QUIET, heard
from .test_practica18a import OUT, PORTS, USB
from .test_practica18b2 import everywhere
from .test_practica18b3 import copied, on, shown, write
from .test_redireccion import READY


@pytest.fixture
def make(monkeypatch):
    made = []

    def build(texts=("Alfred", ONE, THREE), readings=(TWO,), replies=(A1, A2, A3), *, real=False, **options):
        try:
            root = tk.Tk()
        except tk.TclError:
            pytest.skip("Tk sin pantalla disponible")
        root.withdraw()
        bench = SimpleNamespace(errors=[], copy=Mock(), stop={}, root=root)
        made.append(bench)
        root.report_callback_exception = lambda *exc: bench.errors.append(exc)
        monkeypatch.setattr(root, "clipboard_clear", Mock())
        monkeypatch.setattr(root, "clipboard_append", bench.copy)

        def pause(phase):
            """Detiene el hilo de audio en una fase hasta que la prueba lo suelte o se cancele."""
            if phase in bench.stop:
                bench.stop[phase][0].set()
                while not bench.stop[phase][1].wait(.01):
                    if bench.app.job is None or bench.app.job.is_set():
                        break

        scene = bench.scene = Scene(monkeypatch, texts, readings, [lambda r=r: (pause("thinking"), r)[1] for r in replies],
                                    simulated=not real, **options)
        scene.chosen, scene.wait = (USB, OUT), pause
        said = scene.small.transcribe.side_effect
        scene.small.transcribe.side_effect = lambda *_, **__: (pause("transcribing"), next(said))[1]
        monkeypatch.setattr(lab.frase, "measure", lambda voice, step, *_: (READY[step], None))
        bench.requests, bench.engine = scene.provider.requests, scene.engine
        app = bench.app = practica18b4.Practica18B4(root, Mock(return_value=(bench.engine, PORTS)), Mock(return_value=PORTS), real=real)

        def wait(until=lambda: app.job is None):
            limit = monotonic() + 6
            while not until():
                root.update()
                assert not bench.errors and monotonic() < limit, app.state["text"]
                sleep(.002)

        def hold(*phases):
            for phase in phases:
                bench.stop[phase] = Event(), Event()

        def reach(phase):
            wait(bench.stop[phase][0].is_set)
            for _ in range(20):
                root.update(), sleep(.002)

        def release(phase):
            bench.stop.pop(phase)[1].set()

        def review():
            wait(lambda: app.review is not None)

        def ready():
            wait()
            for _ in range(2):
                app.start(), wait()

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


def f9(app):
    return str(app.by_hand["state"]) == "normal"


# Antes de empezar

def test_abre_en_simulacion_y_no_hace_nada_por_su_cuenta(make):
    bench = make()
    app, text = bench.app, everywhere(bench.root)
    assert "SIMULACIÓN" in bench.root.title() and "SIMULACIÓN   ·   Respuestas de prueba" in text and "OpenAI" not in text
    assert "no entienden lo que dices" in shown(app) and app.STEPS == lab.STEPS
    assert "CERRADO" in app.mic["text"] and on(app) == [False] * 3 and not bench.scene.kinds and not bench.requests and not f9(app)
    assert [str(b["takefocus"]) for b in (app.drop, app.alone, app.send, app.entry, app.by_hand)] == ["0"] * 5


def test_explica_cuando_escucha_antes_de_abrir_el_microfono(make):
    bench = make()
    bench.ready()
    text = shown(bench.app)
    for moment in ("Para oír «Alfred»", "tras el saludo", "Mientras Serena lee", "6 segundos para que sigas", "micrófono cerrado"):
        assert moment in text
    assert not bench.scene.kinds and "Pulsa F8" in bench.app.state["text"] and "CERRADO" in bench.app.mic["text"]


def test_el_modo_real_se_distingue_y_avisa_del_coste(make):
    bench = make(real=True)
    text = everywhere(bench.root)
    assert "MODO REAL" in bench.root.title() and "puede generar costes" in text and "SIMULACIÓN" not in text
    assert "tres consultas como máximo" in shown(bench.app) and "aunque fallen" in shown(bench.app)
    assert bench.app.STEPS == lab.REAL_STEPS and not bench.requests


# La conversación

def test_la_guia_completa_en_simulacion(make):
    bench = make(("Alfred", ONE, THREE, "Alfred", ONE), (TWO, None, None), (A1, A2, A3, A1), records=[*[heard()] * 5, QUIET])
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    # Las preguntas de la simulación no se confirman. La interrupción, siempre.
    assert app.edit.get("1.0", "end-1c") == TWO and on(app) == [True] * 3 and "CERRADO" in app.mic["text"] and len(bench.requests) == 1
    assert "¿Esto querías decir?" == app.state["text"] and "simulación" in app.send["text"]
    app.send.invoke(), bench.wait()
    assert [(s.origin, s.end) for s in app.history[2].steps] == [(o, lab.ANSWERED) for o in (CALLED, CUT_IN, FOLLOWED)]
    assert "3 turnos" in everywhere(bench.root) or lab.SPENT in app.state["text"]
    for text in (ONE, A1, TWO, A2, THREE, A3):
        assert text in shown(app)
    assert "Toma 4 de 4" in app.count["text"] and on(app) == [False] * 3
    app.start(), bench.wait()
    assert TWO not in shown(app) and app.history[3].end == lab.SILENCE and lab.met(lab.CONTROL, app.history[3])
    text = copied(bench)
    for secret in ("noria", "pintura", USB.name, OUT.name):
        assert secret not in text
    assert "Modo: simulación" in text or "simul" in text.lower()


def test_el_estado_visible_en_cada_fase(make):
    bench = make()
    app = bench.app
    bench.ready()
    bench.hold("nombre", "salida", "pregunta", "transcribing", "thinking", "lectura")
    app.start(), bench.reach("nombre")
    assert app.state["text"] == "Di «Alfred»" and "ABIERTO" in app.mic["text"] and f9(app) and str(app.entry["state"]) == "disabled"
    bench.release("nombre"), bench.reach("transcribing")
    assert "CERRADO" in app.mic["text"] and not f9(app)
    bench.release("transcribing"), bench.reach("salida")
    assert app.state["text"] == "Serena te saluda" and "CERRADO" in app.mic["text"]
    bench.release("salida"), bench.reach("pregunta")
    assert app.state["text"] == "Haz tu pregunta" and "ABIERTO" in app.mic["text"] and not f9(app)
    bench.release("pregunta"), bench.reach("thinking")
    assert "proveedor de prueba" in app.state["text"] and "CERRADO" in app.mic["text"]
    bench.release("thinking"), bench.reach("lectura")
    assert app.state["text"] == "Ya puedes interrumpir" and "EN USO" in app.mic["text"] and "se calla y te escucha" in app.guide["text"]
    bench.release("lectura"), bench.review()
    bench.hold("seguimiento", "salida")
    app.send.invoke(), bench.reach("seguimiento")
    assert app.state["text"] == "Puedes seguir" and "sin decir «Alfred»" in app.guide["text"] and "ABIERTO" in app.mic["text"]
    app.phase(Cue("window", 4.2), monotonic()), app.phase(Cue("level", (-30., False)), monotonic())
    assert "antes de 5 s" in app.count["text"] and "▮" in app.count["text"]
    app.phase(Cue("level", (-30., True)), monotonic()), app.phase(Cue("level", (-30., True)), monotonic())
    assert "antes de" not in app.count["text"]  # Ya habla: la cuenta sobra.
    bench.release("seguimiento"), bench.reach("salida")
    assert app.state["text"] == "Serena responde" and "CERRADO" in app.mic["text"]  # La última respuesta no se puede interrumpir.
    bench.release("salida"), bench.wait()


def test_dos_interrupciones_seguidas(make):
    bench = make(("Alfred", ONE), (TWO, THREE))
    app = bench.app
    bench.ready()
    app.start(), bench.review(), bench.hold("lectura"), app.send.invoke(), bench.reach("lectura")
    assert "Quedan" in app.count["text"] and not app.talking  # Como la primera vez.
    # Aconseja esperar, sin impedir otra interrupción ni ocultar que escucha.
    assert app.state["text"] == "Deja que Serena termine" and "espera a «Puedes seguir»" in app.guide["text"]
    assert "Si le hablas, también se calla y te escucha" in app.guide["text"] and "EN USO" in app.mic["text"]
    bench.release("lectura")
    bench.wait(lambda: app.review is not None and app.edit.get("1.0", "end-1c") == THREE)
    assert app.review.before == 2 and len(bench.requests) == 2
    app.send.invoke(), bench.wait()
    assert [t for r, t in talked(bench.requests[2]) if r != "app"] == [ONE, A1, TWO, A2, THREE] and app.history[-1].end == lab.SPENT
    assert "Se completaron los tres turnos. Quedó sin probar el seguimiento" in shown(app) and "Toma 4 de 4" in app.count["text"]


def test_el_consejo_de_esperar_solo_sale_tras_interrumpir(make):
    bench = make(("Alfred", ONE, TWO) + ("Alfred", ONE) * 3, (None, None, TWO, None, None, None), (A1, A2, A1, A2, A1, A1),
                 records=[heard(), heard(), heard(), QUIET, *[heard() for _ in range(4)], QUIET, heard(), heard(), QUIET])
    app, found = bench.app, []
    bench.ready()
    inner = app.phase

    def phase(value, now):
        inner(value, now)
        if isinstance(value, tuple) and value[2] == obs.LISTENING:
            found.append(app.state["text"])
    app.phase = phase
    app.start(), bench.wait()
    assert found == ["Ya puedes interrumpir"] * 2  # Siguió primero. En la segunda lectura aún toca interrumpir.
    app.repeat.invoke(), app.entry.invoke(), app.start(), bench.review(), app.send.invoke(), bench.wait()
    assert found[2:] == ["Ya puedes interrumpir"] * 2  # Sin seguimiento no hay ningún «Puedes seguir» que esperar.
    app.repeat.invoke(), app.entry.invoke(), app.start(), bench.wait()
    assert app.follow and found[4:] == ["Ya puedes interrumpir"]  # No se arrastra de la conversación anterior.
    app.start(), bench.wait()
    assert found[5:] == ["Escucha a Serena en silencio…"]


def test_f9_pregunta_sin_llamar_y_solo_mientras_espera_el_nombre(make):
    bench = make((ONE,), (None,), records=[frase.replace(QUIET, threshold=-48.), heard(), QUIET])
    app = bench.app
    bench.ready()
    app.ask(), bench.root.event_generate("<KeyRelease-F9>")
    assert app.job is None and not bench.scene.kinds
    bench.hold("nombre", "pregunta")
    app.start(), bench.reach("nombre"), app.by_hand.invoke()
    assert app.ask_now.is_set() and not f9(app)
    bench.release("nombre"), bench.reach("pregunta")
    app.ask_now.clear(), app.ask()
    assert not app.ask_now.is_set()  # Fuera de la espera no hace nada.
    bench.release("pregunta"), bench.wait()
    assert app.history[-1].steps[0].origin == lab.BUTTON and len(bench.requests) == 1


def test_oir_alfredo_no_empieza(make):
    bench = make(("Alfredo", "Alfred", ONE), (None,), records=[heard(), heard(), heard(), QUIET])
    app = bench.app
    bench.ready()
    app.start(), bench.wait()
    assert bench.scene.kinds[:3] == ["nombre", "nombre", "salida"] and len(bench.requests) == 1
    app.job = Event()
    app.phase(Cue("rejected", "Alfredo"), monotonic())
    assert "Alfredo" in app.guide["text"]
    app.job = None


def test_sin_seguimiento_termina_tras_la_respuesta(make):
    bench = make(("Alfred", ONE), (None,))
    app = bench.app
    bench.ready()
    assert "Activado" in app.entry["text"]
    app.entry.invoke()
    assert "Desactivado" in app.entry["text"] and not app.follow
    app.start()
    assert str(app.entry["state"]) == "disabled"
    app.entry.invoke(), bench.wait()
    assert not app.follow and app.history[-1].end == lab.UNFOLLOWED and bench.scene.mics == ["nombre", "pregunta", "lectura"]


def test_en_el_control_no_invita_a_hablar(make):
    bench = make(("Alfred", ONE, THREE, "Alfred", ONE), (TWO, None, None), (A1, A2, A3, A1), records=[*[heard()] * 5, QUIET])
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.send.invoke(), bench.wait()
    bench.hold("lectura", "seguimiento")
    app.start(), bench.reach("lectura")
    assert app.state["text"] == "Escucha a Serena en silencio…" and "No hables ni teclees" in app.guide["text"]
    bench.release("lectura"), bench.reach("seguimiento")
    app.phase(Cue("window", 3.4), monotonic()), app.phase(Cue("level", (-60., False)), monotonic())
    assert app.state["text"] == "Sigue en silencio" and "Se cierra en 4 s" in app.count["text"]
    bench.release("seguimiento"), bench.wait()


# Confirmar

def test_doble_clic_envia_una_vez(make):
    bench = make(("Alfred", ONE), (TWO, None), records=[heard(), heard(), QUIET])
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    action = app.send["command"]
    app.send.invoke()
    assert on(app) == [False] * 3 and app.edit.get("1.0", "end-1c") == ""
    for _ in range(3):
        app.send.invoke(), bench.root.tk.call(action)
    app.drop.invoke(), app.alone.invoke()
    bench.wait()
    assert len(bench.requests) == 2 and app.history[-1].steps[1].end == lab.ANSWERED


def test_ninguna_tecla_decide(make):
    bench = make()
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    app.edit.focus_force()
    for widget in (app.edit, bench.root, app.send):
        for key in ("<Return>", "<space>", "<KeyRelease-F8>", "<KeyRelease-F9>", "<Tab>", "s"):
            widget.event_generate(key), bench.root.update()
    assert app.review is not None and len(bench.requests) == 1 and bench.root.focus_get() is not app.send
    assert "\n" not in app.edit.get("1.0", "end-1c") and not app.ask_now.is_set()


def test_se_corrige_y_lo_local_no_se_envia(make):
    bench = make(("Alfred", ONE), (TWO, None), records=[heard(), heard(), QUIET])
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    for bad, why in (("", "Revisa"), ("recuerda que la noria es azul", "no guardo recuerdos"), ("eso es todo", lab.LOCAL)):
        write(app.edit, bad), app.send.invoke()
        assert why in app.hint["text"] and app.review is not None and len(bench.requests) == 1
    write(app.edit, "¿Y si fuera roja?"), app.send.invoke(), bench.wait()
    assert bench.requests[1].items[-1].text == "¿Y si fuera roja?" and app.history[-1].steps[1].edited and TWO not in shown(app)


def test_descartar_termina_sin_volver_a_escuchar(make):
    bench = make()
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.drop.invoke(), bench.wait()
    assert app.history[-1].end == lab.DISCARDED and bench.scene.mics == ["nombre", "pregunta", "lectura"] and len(bench.requests) == 1
    assert TWO not in everywhere(bench.root) and "CERRADO" in app.mic["text"]


def test_sin_decidir_caduca(make, monkeypatch):
    bench = make()
    app = bench.app
    bench.ready()
    monkeypatch.setattr(before, "DECIDE", .4)
    app.start(), bench.review()
    bench.root.update(), sleep(.05), bench.root.update()
    assert "no se envía" in app.count["text"]
    bench.wait(), app.send.invoke()
    assert app.history[-1].end == lab.EXPIRED and len(bench.requests) == 1 and app.edit.get("1.0", "end-1c") == ""


def test_yo_no_hable_durante_la_revision_o_sin_texto(make):
    bench = make(("Alfred", ONE) * 2, (TWO, refused(frase.LIMIT)), (A1, A1))
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.alone.invoke(), bench.wait()
    assert app.history[-1].steps[-1].alone and on(app) == [False] * 3 and len(bench.requests) == 1
    app.repeat.invoke(), app.start(), bench.wait()
    assert app.history[-1].end == lab.REFUSED and on(app) == [False, True, False] and "más corta" in app.hint["text"]
    app.alone.invoke(), app.alone.invoke()
    assert app.history[-1].steps[-1].alone and bench.engine.tally[lab.ALONE] == 2 and on(app) == [False] * 3
    text = copied(bench)
    assert "no explican la causa" in text and "noria" not in text


def test_una_deteccion_tardia_no_se_presenta_como_corte(make):
    take = cut_take()
    late = frase.replace(take, stop=frase.replace(take.stop, given=11.))
    bench = make(("Alfred", ONE), ((late, TWO), None), records=[heard(), heard(), QUIET])
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    assert "no consta que la lectura se acortara" in app.guide["text"] and not app.review.cut
    app.send.invoke(), bench.wait()
    assert before.INTERRUPTED not in bench.requests[1].items[1].text


# Cancelar

@pytest.mark.parametrize("phase, sent", [("nombre", 0), ("salida", 0), ("pregunta", 0), ("transcribing", 0), ("thinking", 1),
                                         ("lectura", 1), ("review", 1), ("seguimiento", 2)])
@pytest.mark.parametrize("how", ["esc", "minimizar"])
def test_cancelar_detiene_todo_y_descarta_lo_tardio(make, phase, sent, how):
    bench = make()
    app = bench.app
    bench.ready()
    if phase not in ("review", "seguimiento"):
        bench.hold(phase)
    app.start()
    if phase in ("review", "seguimiento"):
        bench.review()
    if phase == "seguimiento":
        bench.hold(phase), app.send.invoke()
    if phase != "review":
        bench.reach(phase)
    late, before_it = app.review, list(bench.scene.kinds)
    app.cancel() if how == "esc" else app.unmap(SimpleNamespace(widget=bench.root))
    assert app.review is None and on(app) == [False] * 3 and not f9(app) and "ancelando" in app.state["text"]
    assert ("ya está cerrado" in app.state["text"]) == (phase not in ("nombre", "pregunta", "lectura", "seguimiento"))
    app.send.invoke(), app.confirm(), app.not_me(), app.ask()
    bench.wait()
    assert len(app.history) == 2 and app.discarded["canceladas"] == 1 and len(bench.requests) == sent and bench.scene.kinds == before_it
    assert "Cancelado" in app.state["text"] and "CERRADO" in app.mic["text"] and not bench.engine.session.assistant.privacy().consent
    assert ("ya había recibido" in app.guide["text"]) == bool(sent) and not (late and late.confirm(TWO))
    assert app.edit.get("1.0", "end-1c") == "" and not bench.engine.session.assistant.agent.turns


def test_un_cierre_confirmado_tras_cancelar_retira_la_alarma(make):
    """Aunque Small o la IA tarden en soltar el hilo, ya no hay ningún cierre que esperar."""
    bench = make()
    app = bench.app
    bench.ready(), bench.hold("nombre")
    app.start(), bench.reach("nombre"), app.cancel()
    assert app.close_by is not None
    app.phase("closed", monotonic())
    assert app.close_by is None and "CERRADO" in app.mic["text"]
    bench.wait()


def test_la_comprobacion_se_ve_hasta_la_conversacion_siguiente(make):
    bench = make(("Alfred", ONE, THREE, "Alfred", "Eso es todo"), (TWO,), records=[heard() for _ in range(5)])
    app, session = bench.app, bench.scene.session
    double = session.source = session.gate.inner = lab.Double(0)
    bench.ready()
    app.start(), bench.review(), app.send.invoke(), bench.wait()
    assert lab.RECEIVED in shown(app) and shown(app).count(THREE) == 2 and not double.received
    app.start()
    assert lab.RECEIVED not in shown(app)
    bench.wait()
    assert app.history[-1].end == lab.FAREWELL and lab.RECEIVED not in shown(app) and ONE not in everywhere(bench.root)


def test_otra_conversacion_no_hereda_nada(make):
    bench = make(("Alfred", ONE, "Alfred", THREE), (TWO, None), (A1, A3), records=[*[heard()] * 4, QUIET])
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.cancel(), bench.wait()
    app.start(), bench.wait()
    assert talked(bench.requests[1]) == [("user", THREE)] and ONE not in shown(app) and TWO not in everywhere(bench.root)


def test_un_aviso_tardio_no_se_muestra(make):
    bench = make()
    app = bench.app
    bench.ready(), bench.hold("lectura")
    app.start(), bench.reach("lectura"), app.cancel()
    for value in (lab.Review(TWO, CUT_IN), lab.Said("Alfred", A2), Cue("seguimiento"), "speaking", "greeting"):
        app.phase(value, monotonic())
    assert app.review is None and TWO not in everywhere(bench.root) and A2 not in everywhere(bench.root) and "ancelando" in app.state["text"]
    bench.wait()


def test_cerrar_la_ventana_durante_la_decision(make):
    bench = make()
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    late = app.review
    app.close()
    limit = monotonic() + 5
    while not (app.closed and bench.scene.provider.closed) and monotonic() < limit:
        if not app.closed:
            bench.root.update()
        sleep(.002)
    assert app.closed and bench.scene.provider.closed and len(bench.requests) == 1 and not app.talk and not late.confirm(TWO)


# Fallos

def test_un_fallo_de_la_ia_se_cuenta_sin_repetir(make):
    bench = make(replies=(A1, ModelError("Sin saldo.")))
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.send.invoke(), bench.wait()
    assert app.state["text"] == "La conversación falló" and "Sin saldo." in shown(app) and len(bench.requests) == 2
    assert bench.scene.mics == ["nombre", "pregunta", "lectura"] and "Sin saldo." in copied(bench)


def test_si_falla_la_primera_consulta_la_conversacion_falla(make):
    bench = make(replies=(ModelError("Sin saldo."),))
    app = bench.app
    bench.ready()
    app.start(), bench.wait()
    assert len(bench.requests) == 1 and "Sin saldo." in shown(app) and not app.review and "CERRADO" in app.mic["text"]


@pytest.mark.parametrize("records, readings", [
    ([CloseError("No pude confirmar el cierre del micrófono.")], ()),
    ([heard(), heard()], [lambda s: (cut_take(fault=obs.UNCLOSED, phrase=frase.replace(
        cut_take().phrase, refusal=obs.UNCLOSED)), None)])])
def test_un_cierre_sin_confirmar_impide_otra_conversacion(make, records, readings):
    bench = make(("Alfred", ONE), readings, records=records)
    app = bench.app
    bench.ready()
    app.start(), bench.wait()
    assert app.unclosed and "SIN CONFIRMAR" in app.mic["text"] and str(app.listen["state"]) == "disabled"
    opened = len(bench.scene.mics)
    app.start()
    assert app.job is None and len(bench.scene.mics) == opened and "no confirmó el cierre" in copied(bench)


def test_sin_microfono_no_se_envia_nada(make):
    bench = make(records=[TrialError("El micrófono ya no aparece.")])
    app = bench.app
    bench.ready()
    app.start(), bench.wait()
    assert app.state["text"] == "El micrófono ya no aparece." and not bench.requests and len(app.history) == 2


# Modo real

def test_en_modo_real_se_confirma_cada_envio_y_nunca_hay_un_cuarto(make):
    bench = make(("Alfred", ONE, THREE, "Alfred", ONE), (TWO, None), (A1, A2, A3, A1), real=True)
    app = bench.app
    bench.ready()
    app.start(), bench.review()
    assert app.send["text"] == "Enviar esta pregunta a OpenAI" and app.drop["text"] == "No enviar" and on(app) == [True, False, True]
    assert app.hint["text"].startswith("Se envía este texto con la fecha y la hora.") and "Puede generar costes" in app.hint["text"]
    assert not bench.requests and "CERRADO" in app.mic["text"] and app.edit.get("1.0", "end-1c") == ONE
    bench.hold("lectura")
    write(app.edit, ONE + " ¿Y la verde?"), app.send.invoke(), bench.reach("lectura")  # También se corrige la primera.
    assert app.state["text"] == "Ya puedes interrumpir"  # Confirmar la pregunta no es haber interrumpido.
    bench.release("lectura")
    bench.wait(lambda: app.review is not None and app.review.origin == CUT_IN)
    assert "tu mensaje anterior y su respuesta, un aviso de que cortaste la lectura, la fecha y la hora" in app.hint["text"]
    assert app.send["text"] == "Enviar a OpenAI texto y contexto" and on(app) == [True] * 3 and len(bench.requests) == 1
    app.send.invoke(), bench.wait(lambda: app.review is not None and app.review.origin == FOLLOWED)
    assert "tus 2 mensajes anteriores y sus respuestas, un aviso de que cortaste la lectura" in app.hint["text"] and len(bench.requests) == 2
    assert on(app) == [True, False, True] and app.state["text"] == "¿Envío esto a OpenAI?"
    app.send.invoke(), bench.wait()
    assert len(bench.requests) == 3 and "REAL" in copied(bench) and bench.requests[0].items[-1].text == ONE + " ¿Y la verde?"
    # Ni repetir ni volver a calibrar renuevan las consultas.
    app.repeat.invoke(), app.start()
    assert app.job is None and app.guide["text"] == lab.NO_MORE and len(bench.requests) == 3
    app.again.invoke(), app.again.invoke(), bench.ready(), app.start()
    assert app.job is None and app.guide["text"] == lab.NO_MORE and bench.scene.kinds[-1] == "salida"


def test_no_enviar_la_primera_pregunta_no_gasta(make):
    bench = make(("Alfred", ONE), real=True)
    app = bench.app
    bench.ready()
    app.start(), bench.review(), app.drop.invoke(), bench.wait()
    assert app.history[-1].end == lab.DISCARDED and not bench.requests and bench.scene.mics == ["nombre", "pregunta"]
    assert "consulta" not in app.guide["text"]


def test_dice_cuantas_consultas_quedan(make):
    bench = make(("Alfred", ONE) * 2, (None, None), (A1, A1), real=True, records=[heard(), heard(), QUIET, heard(), heard(), QUIET])
    app = bench.app
    bench.ready()
    for left in ("dos consultas", "una consulta"):
        app.start(), bench.review(), app.send.invoke(), bench.wait(), app.repeat.invoke()
        assert left in app.guide["text"], app.guide["text"]


def test_cancelar_en_modo_real_dice_que_no_se_deshace(make):
    bench = make(real=True)
    app = bench.app
    bench.ready(), bench.hold("lectura")
    app.start(), bench.review(), app.send.invoke(), bench.reach("lectura"), app.cancel(), bench.wait()
    assert "no se puede deshacer" in app.guide["text"] and "OpenAI" in app.guide["text"] and len(bench.requests) == 1


def test_el_modo_real_solo_se_elige_con_su_opcion():
    source = open(practica18b4.__file__, encoding="utf-8").read()
    assert 'real="--real" in sys.argv[1:]' in source
    with patch.object(lab, "load") as load, patch.object(practica18b4.Practica18B3, "__init__", side_effect=RuntimeError) as base_init:
        for real in (False, True):
            with pytest.raises(RuntimeError):
                practica18b4.Practica18B4(None, real=real)
            base_init.call_args.args[1](Event())
            assert load.call_args.kwargs == {"simulated": not real} and base_init.call_args.args[-1] is real
