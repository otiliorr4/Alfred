"""Práctica 18B.4. Primero los turnos, con guion. Después el recorrido con equipo, sala y Silero simulados. Sin audio, red ni claves."""
import ast
from dataclasses import replace
import logging
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("av")
from alfred.agent import Turn
from alfred.model import Call, Message, ModelError, Reply, TransientError
from alfred.voice import charla as lab, frase, observacion as obs, redireccion as before
from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.charla import BUTTON, CALLED, CHAT, CONTROL, CUT_IN, FOLLOWED, Cue, Review, Said
from alfred.voice.conversacion import ON_SCREEN, UNCLEAR
from alfred.voice.cortes import TrialError
from alfred.voice.dialogo import Activity
from alfred.voice.escucha import CloseError
from alfred.voice.respuesta import spoken
from alfred.voice.sesion import TextoInvalido
from .test_conversacion import QUIET, heard
from .test_cortes import CHOSEN
from .test_reconocer import segment
from .test_redireccion import LONG, READY, Provider, no, roles, trial, yes

ONE = "¿Cómo gira la noria azul?"
TWO = "Espera, ¿y si la noria fuera verde?"
THREE = "¿Cómo pintaría esa última?"
A1 = "La noria azul gira con un motor lento. El eje lleva dos rodamientos."
A2 = "La noria verde gira igual. Solo cambia la pintura de las cabinas."
A3 = "Lija las cabinas de la noria verde. Después aplica dos manos de pintura."
VOICE = np.sin(np.arange(40000) * .7).astype("float32") * .3  # A 1000 Hz. Cada letra dura una décima.
STEP = 2


def cut_take(**changes):
    return replace(trial(before.ANSWERED).take, near=frase.Near(4.2, 9, 31), **changes)


def refused(why):
    take = cut_take()
    return replace(take, phrase=replace(take.phrase, refusal=why)), None


class Scene:
    """Una conversación con guion. texts es lo que oye Small en las escuchas breves. readings es lo que pasa en cada lectura
    con el micrófono abierto: None si nadie habla, un texto, (toma, texto) o un fallo."""
    def __init__(self, monkeypatch, texts=("Alfred", ONE), readings=(), replies=(A1, A2, A3), *, simulated=True, budget=None,
                 records=None):
        self.cancel, self.ask_now, self.notes, self.scripts, self.played = Event(), Event(), [], [], []
        self.readings, self.open, self.kinds, self.chosen = list(readings), None, [], CHOSEN
        self.wait = lambda kind: None  # La ventana lo usa para detener el hilo de audio en un punto.
        self.limits = []  # Segundos que se pidieron en cada escucha breve.
        self.records = iter([heard() for _ in texts] if records is None else records)
        self.small = Mock()
        self.small.transcribe.side_effect = [([segment(t)], None) for t in texts]
        self.provider = Provider(*replies)
        self.session = lab.SesionHilo(self.provider, budget or (60 if simulated else lab.SENDS))
        self.rendered = []
        self.reader = lab.Reader(SimpleNamespace(hz=1000, render=self.render), self.small, VOICE[:900])
        self.reader.record = self.record
        self.engine = lab.Engine(SimpleNamespace(hz=1000, seconds=lambda step: 9.), self.reader, self.session, simulated)
        monkeypatch.setattr(lab, "TAIL", 0)
        monkeypatch.setattr(lab, "speaker", lambda chosen: self.play)
        monkeypatch.setattr(lab.frase, "listen", self.listen)

    def render(self, phrase, rng, *, cancel=None):
        self.rendered.append(phrase)
        return VOICE[:100 * len(phrase)].copy()

    def _enter(self, kind):
        assert self.open is None, f"{kind} con {self.open} abierto"
        self.open = kind
        self.kinds.append(kind)

    def record(self, cancel, emit, *, seconds, threshold=None, start=None, **options):
        kind = "seguimiento" if start else "pregunta" if threshold is not None else "nombre"
        self._enter(kind)
        assert seconds > 0 and (start is None or start == lab.FOLLOW)
        self.limits.append(seconds)
        emit("opening", None)
        emit("stage", kind)
        self.wait(kind)
        item = next(self.records)
        if callable(item):
            item = item(self)
        self.open = None
        if isinstance(item, CloseError):
            raise item
        emit("closed", None)
        if cancel.is_set():
            raise CaptureCancelled
        if isinstance(item, Exception):
            raise item
        return item

    def listen(self, voice, script, cues, chosen, prepared, marks, cancel, notify):
        assert not cues and chosen == self.chosen
        self._enter("lectura")
        self.scripts.append(len(script) / 1000)
        for phase in ("background", "playing", ("route", frase.DETECTOR, obs.LISTENING)):
            notify(phase)
        self.wait("lectura")
        item = self.readings.pop(0) if self.readings else None
        if callable(item):
            item = item(self)
        self.open = None
        if isinstance(item, Exception) and not cancel.is_set():
            raise item
        take, text = item if isinstance(item, tuple) else (cut_take(), item) if item else (trial(before.SILENT).take, None)
        if take.phrase:
            notify(("route", frase.DETECTOR, obs.DETECTED))
        notify("closing"), notify("unclosed" if take.fault == obs.UNCLOSED else "analysis")
        if cancel.is_set():
            raise InterruptedError
        return take, text

    def play(self, samples, hz, cancel, ready):
        self._enter("salida")
        self.played.append(len(samples))
        ready()
        self.wait("salida")
        self.open = None
        if cancel.is_set():
            raise CaptureCancelled

    def run(self, decide=None, *, follow=True, step=STEP):
        self.kinds = []

        def notify(value):
            self.notes.append(value)
            if isinstance(value, Review):
                assert self.open is None
                if decide:
                    decide(value)
        try:
            return self.engine.talk(step, follow, self.ask_now, CHOSEN, READY, obs.Marks(), self.cancel, notify)
        except (TrialError, InterruptedError) as exc:
            return exc

    @property
    def mics(self):
        return [k for k in self.kinds if k != "salida"]

    @property
    def said(self):
        return [(n.who, n.text) for n in self.notes if isinstance(n, Said)]

    @property
    def reviews(self):
        return [n for n in self.notes if isinstance(n, Review)]

    @property
    def requests(self):
        return self.provider.requests

    @property
    def allowed(self):
        return bool(self.session.assistant.privacy().consent)


@pytest.fixture
def scene(monkeypatch):
    return lambda *args, **options: Scene(monkeypatch, *args, **options)


def talked(request):
    """Los mensajes de una petición, sin la hora que añade la aplicación."""
    return [(i.role, i.text) for i in request.items if i.role != "app" or "lectura en voz alta" in i.text]


# El hilo

def test_llamada_interrupcion_y_seguimiento_conservan_el_hilo(scene):
    s = scene(("Alfred", ONE, THREE), [TWO])
    talk = s.run(yes)
    assert talk.end == lab.SPENT and [(t.origin, t.end) for t in talk.steps] == [
        (CALLED, lab.ANSWERED), (CUT_IN, lab.ANSWERED), (FOLLOWED, lab.ANSWERED)]
    # Un solo saludo, y la última respuesta se lee con el micrófono cerrado.
    assert s.kinds == ["nombre", "salida", "pregunta", "lectura", "lectura", "seguimiento", "salida"]
    assert s.notes.count("opening") == len(s.mics)  # Cada apertura se avisa.
    assert min(s.scripts) > 5 and len(s.scripts) == 2 and lab.met(CHAT, talk) and talk.steps[2].take is None
    # El tercer mensaje lleva los dos turnos anteriores, en orden y una vez, con el aviso del corte en su sitio.
    first, second, third = s.requests
    assert talked(first) == [("user", ONE)]
    note = second.items[1].text
    assert talked(second) == [("user", ONE), ("app", note), ("assistant", A1), ("user", TWO)]
    assert talked(third) == [("user", ONE), ("app", note), ("assistant", A1), ("user", TWO), ("assistant", A2), ("user", THREE)]
    assert before.INTERRUPTED in note and "No consta hasta dónde la oyó" in note
    assert all(r.tools == [] and r.timeout <= lab.THINK for r in s.requests)
    # En simulación solo la interrupción espera un clic.
    review, = s.reviews
    assert review.origin == CUT_IN and review.cut and not review.question and review.before == 1
    assert [x for x in s.said if x[0] in ("Tú", "Alfred")] == [("Tú", ONE), ("Alfred", A1), ("Tú", TWO), ("Alfred", A2), ("Tú", THREE),
                                                               ("Alfred", A3)]
    assert s.engine.tally == {lab.CUTS: 1, lab.HEARD: 1, lab.SENT: 1, lab.CLOSED: 5} and s.engine.gate.sent == 3
    assert not s.allowed and not s.session.assistant.agent.turns  # Al terminar no queda conversación.


def test_primero_seguimiento_y_luego_interrupcion(scene):
    s = scene(("Alfred", ONE, TWO), [None, THREE])
    talk = s.run(yes)
    assert [t.origin for t in talk.steps] == [CALLED, FOLLOWED, CUT_IN] and talk.end == lab.SPENT and lab.met(CHAT, talk)
    assert s.mics == ["nombre", "pregunta", "lectura", "seguimiento", "lectura"]
    note = s.requests[2].items[3].text
    assert talked(s.requests[1]) == [("user", ONE), ("assistant", A1), ("user", TWO)]
    assert talked(s.requests[2]) == [("user", ONE), ("assistant", A1), ("user", TWO), ("app", note), ("assistant", A2), ("user", THREE)]
    assert before.INTERRUPTED in note and s.reviews[0].before == 2


def test_dos_redirecciones_agotan_las_continuaciones(scene):
    s = scene(readings=[TWO, THREE, "No debería oírse"])
    talk = s.run(yes)
    assert [t.origin for t in talk.steps] == [CALLED, CUT_IN, CUT_IN] and s.mics == ["nombre", "pregunta", "lectura", "lectura"]
    assert talk.end == lab.SPENT and s.engine.gate.sent == 3 and len(s.readings) == 1
    assert sum(before.INTERRUPTED in t for _, t in talked(s.requests[2])) == 2


def test_la_explicacion_anterior_no_vuelve_a_sonar(scene):
    s = scene(("Alfred", ONE, THREE), [TWO])
    s.run(yes)
    parts = [spoken(a, codes=True)[0] for a in (A1, A2, A3)]
    assert s.rendered == [p for ps in parts for p in ps]  # Cada respuesta se prepara una sola vez y en orden.


def test_el_ultimo_turno_se_lee_sin_microfono_y_no_hay_mas(scene):
    s = scene(("Alfred", ONE, TWO, THREE, "Otra más"))
    talk = s.run()
    assert s.mics == ["nombre", "pregunta", "lectura", "seguimiento", "lectura", "seguimiento"] and len(s.requests) == 3
    assert talk.end == lab.SPENT and next(s.records, None) is not None


def test_f9_pregunta_sin_llamar(scene):
    def pressed(s):
        s.ask_now.set()
        return replace(QUIET, threshold=-48.)  # El fondo ya se había medido.
    s = scene((ONE,), records=[pressed, heard(), QUIET])
    s.ask_now.set()  # Una pulsación anterior a la escucha no cuenta.
    talk = s.run()
    assert talk.steps[0].origin == BUTTON and s.mics == ["nombre", "pregunta", "lectura", "seguimiento"]
    assert talk.end == lab.SILENCE and "botón F9 · respondida" in lab.summary([*READY, talk], s.engine, lab.STEPS)
    # Una pulsación sirve para una pregunta. Si no se entiende, hay que volver a llamar o a pulsar.
    s = scene(("", "Alfred", ONE), records=[pressed, heard(), QUIET, heard(), heard(), QUIET])
    assert s.run().steps[0].origin == CALLED and s.mics[:5] == ["nombre", "pregunta", "nombre", "nombre", "pregunta"]


def test_lo_que_hubiera_quedado_en_el_hilo_no_viaja(scene):
    """Se vacía al acabar y también al empezar."""
    s = scene(records=[heard(), heard(), QUIET])
    agent = s.session.assistant.agent
    agent.reset([Turn(TWO, A2)])
    assert s.run().end == lab.SILENCE and talked(s.requests[0]) == [("user", ONE)] and not agent.turns


def test_cada_conversacion_empieza_sin_la_anterior(scene):
    s = scene(("Alfred", ONE, "Alfred", TWO), records=[heard(), heard(), QUIET, heard(), heard(), QUIET])
    assert s.run().end == s.run(step=3).end == lab.SILENCE
    assert talked(s.requests[1]) == [("user", TWO)] and s.engine.gate.sent == 2


# Lo que no llega a enviarse

@pytest.mark.parametrize("name", ["Alfredo", "Alfred llegó temprano", "¿Qué hora es?"])
def test_solo_el_nombre_exacto_empieza(scene, name):
    s = scene((name, "Alfred", ONE), records=[heard(), heard(), heard(), QUIET])
    s.run()
    assert s.mics[:3] == ["nombre", "nombre", "pregunta"] and s.kinds[1] == "nombre" and len(s.requests) == 1
    assert [n.kind for n in s.notes if isinstance(n, Cue) and n.kind == "rejected"] == ["rejected"]
    text = lab.summary(READY, s.engine, lab.STEPS)
    assert "Sin saludo: " in text and (name == "Alfredo" or name not in text)


def test_nadie_llama(scene, monkeypatch):
    monkeypatch.setattr(lab, "IDLE", 2)
    result = scene().run()
    assert isinstance(result, TrialError) and str(result) == lab.NOBODY


def test_una_pregunta_que_no_se_entiende_vuelve_a_esperar_el_nombre(scene):
    s = scene(("Alfred", "Alfred", "", "Alfred", "Alfred", "Alfred", ONE), records=[heard(), QUIET, *[heard() for _ in range(6)], QUIET])
    talk = s.run()
    assert s.mics == ["nombre", "pregunta"] * 4 + ["lectura", "seguimiento"] and len(talk.steps) == 1
    assert ("Aviso", lab.JUST_NAME) in s.said and ("Aviso", QUIET.advice) in s.said and UNCLEAR in s.rendered
    assert talked(s.requests[0]) == [("user", ONE)]


@pytest.mark.parametrize("text", ["Eso es todo.", "Alfred, eso es todo", "Gracias, eso es todo", "Termina la conversación"])
@pytest.mark.parametrize("when", ["pregunta", "seguimiento", "interrupción"])
def test_una_despedida_termina_aqui(scene, text, when):
    s = {"pregunta": lambda: scene(("Alfred", text)), "seguimiento": lambda: scene(("Alfred", ONE, text)),
         "interrupción": lambda: scene(readings=[text])}[when]()
    talk = s.run()
    assert talk.end == talk.steps[-1].end == lab.FAREWELL and len(s.requests) == (when != "pregunta") and not s.reviews
    assert ("Tú", text) in s.said and text not in repr(s.requests)


@pytest.mark.parametrize("text, end", [("Para", lab.STOPPED), ("No, gracias", lab.STOPPED), ("Alfred", lab.NAMED), ("Alfredo", lab.NAMED)])
@pytest.mark.parametrize("when", ["seguimiento", "interrupción"])
def test_parar_o_decir_solo_el_nombre_no_se_envia(scene, text, end, when):
    s = scene(("Alfred", ONE, text) if when == "seguimiento" else ("Alfred", ONE), [] if when == "seguimiento" else [text])
    talk = s.run()
    assert talk.end == end and len(s.requests) == 1 and not s.reviews


@pytest.mark.parametrize("text", ["No", "No termines la conversación", "¿Eso es todo lo que hay que mirar?", "Abre la calculadora",
                                  "No abras el programa todavía"])
@pytest.mark.parametrize("when", ["seguimiento", "interrupción"])
def test_negaciones_y_ordenes_solo_son_texto(scene, text, when):
    texts, readings = (("Alfred", ONE, text), []) if when == "seguimiento" else (("Alfred", ONE), [text])
    s = scene(texts, readings, records=[*[heard() for _ in texts], QUIET])
    with patch("alfred.agent.execute") as execute, patch("alfred.voice.sesion.match") as shortcut:
        talk = s.run(yes)
    assert s.requests[1].items[-1] == Message("user", text) and talk.steps[1].end == lab.ANSWERED
    execute.assert_not_called(), shortcut.assert_not_called()


def test_no_guarda_recuerdos(scene):
    text = "Recuerda que la noria es azul"
    for texts in (("Alfred", text), ("Alfred", ONE, text)):
        s = scene(texts)
        talk = s.run()
        assert talk.end == lab.KEPT and ("Aviso", lab.NO_MEMORY) in s.said and all(text not in repr(r) for r in s.requests)
    s = scene(readings=[text])  # Tras una interrupción se puede corregir.

    def fix(review):
        with pytest.raises(TextoInvalido):
            review.confirm(review.text)
        review.confirm("¿Es azul?")
    s.records = iter([heard(), heard(), QUIET])
    assert s.run(fix).steps[1].edited and s.requests[1].items[-1].text == "¿Es azul?" and text not in repr(s.requests)


@pytest.mark.parametrize("text", ["Eso es todo", "Alfred", "Cancela"])
def test_una_frase_local_tampoco_se_confirma_corrigiendo(text):
    review = Review(TWO, CUT_IN)
    with pytest.raises(TextoInvalido, match="no se envía"):
        review.confirm(text)
    assert not review.done.is_set() and review.confirm(TWO)


# Descartar, dudar o fallar no sigue solo

@pytest.mark.parametrize("decide, end, tally", [(no, lab.DISCARDED, lab.DROPPED), (lambda r: r.discard(alone=True), lab.DISCARDED, lab.ALONE),
                                                (None, lab.EXPIRED, lab.LATE)])
def test_sin_confirmar_no_hay_otra_consulta_ni_escucha(scene, monkeypatch, decide, end, tally):
    monkeypatch.setattr(before, "DECIDE", .15)
    s = scene(("Alfred", ONE, THREE), [TWO])
    talk = s.run(decide)
    assert talk.end == talk.steps[-1].end == end and s.mics == ["nombre", "pregunta", "lectura"] and len(s.requests) == 1
    assert s.engine.tally[tally] == 1 and s.engine.tally[lab.SENT] == 0 and TWO not in str(s.said) and len(s.played) == 1
    assert talk.steps[-1].alone == (tally == lab.ALONE) and len(s.engine.odd) == (tally == lab.ALONE)
    # Lo descartado tampoco aparece en la conversación siguiente.
    s.records, s.readings = iter([heard(), heard(), QUIET]), []
    s.small.transcribe.side_effect = [([segment(t)], None) for t in ("Alfred", THREE)]
    s.run()
    assert talked(s.requests[1]) == [("user", THREE)] and TWO not in repr(s.requests)


@pytest.mark.parametrize("why", [frase.DOUBTFUL, frase.LIMIT, frase.PARTIAL, frase.FAILED, frase.GONE])
def test_una_interrupcion_sin_texto_no_se_completa_en_el_seguimiento(scene, why):
    s = scene(("Alfred", ONE, "el resto de la frase"), [refused(why)])
    talk = s.run()
    assert talk.end == lab.REFUSED and s.mics == ["nombre", "pregunta", "lectura"] and len(s.requests) == 1 and not s.reviews
    assert why in lab.summary([*READY, talk], s.engine, lab.STEPS) and lab.excusable(talk)
    marked = s.engine.mark(STEP, talk)
    assert marked.steps[-1].alone and not lab.excusable(marked) and s.engine.odd == [(STEP, talk.steps[0].take)]


@pytest.mark.parametrize("start, live, end", [(.05, 0., lab.EARLY), (.29, 0., lab.EARLY), (.75, .5, lab.EARLY), (.31, 0., lab.SPENT),
                                              (5.8, .5, lab.SPENT)])
def test_una_voz_que_venia_de_antes_no_se_envia_a_medias(scene, start, live, end):
    """En la frontera entre la lectura y el seguimiento falta el principio. No se envía ni se adivina."""
    def early(s):
        s.reader.live = live
        return replace(heard(), activity=Activity(start, 1.))
    s = scene(("Alfred", ONE, TWO, THREE), records=[heard(), heard(), early, heard()])
    talk = s.run()
    assert talk.end == end and (len(s.requests) == 1 and ("Aviso", lab.TOO_SOON) in s.said) == (end == lab.EARLY)


def test_un_seguimiento_dudoso_termina_sin_enviar(scene):
    for text in ("", "/nuevo"):  # Vacío o no válido.
        s = scene(("Alfred", ONE, text))
        talk = s.run()
        assert talk.end == lab.UNSURE and len(s.requests) == 1 and ("Aviso", lab.NOT_CLEAR) in s.said and len(talk.steps) == 1


@pytest.mark.parametrize("reason, end", [("sin actividad", lab.SILENCE), ("solo sonidos breves", lab.SILENCE),
                                         ("frase incompleta", lab.UNFINISHED)])
def test_el_control_solo_aprueba_si_nadie_siguio(scene, reason, end):
    """Un sonido que no terminó no se puede evaluar: no es silencio, no se envía y no abre otra escucha."""
    s = scene(records=[heard(), heard(), replace(QUIET, reason=reason)])
    talk = s.run(step=3)
    assert talk.end == end and lab.met(CONTROL, talk) == (end == lab.SILENCE) and not lab.met(CHAT, talk)
    assert (("Aviso", QUIET.advice) in s.said) == (end == lab.UNFINISHED)
    assert s.mics == ["nombre", "pregunta", "lectura", "seguimiento"] and len(s.requests) == len(talk.steps) == 1
    assert f"Control: {'salió' if end == lab.SILENCE else 'no salió'} como" in lab.summary([*READY, talk, talk], s.engine, lab.STEPS)


def test_sin_seguimiento_aun_se_puede_interrumpir(scene):
    s = scene(("Alfred", ONE, THREE), [TWO])
    talk = s.run(yes, follow=False)
    assert talk.end == lab.UNFOLLOWED and [t.origin for t in talk.steps] == [CALLED, CUT_IN] and "seguimiento" not in s.mics
    assert not talk.follow and "seguimiento desactivado" in lab.summary([*READY, talk], s.engine, lab.STEPS)


@pytest.mark.parametrize("answer, reason", [(LONG, "longitud"), ("El código de acceso es 482913.", "contenido protegido")])
def test_una_respuesta_que_no_se_lee_no_abre_el_microfono(scene, answer, reason):
    s = scene(replies=[answer])
    talk = s.run()
    assert talk.end == lab.SCREEN and talk.steps[0].screen == reason and s.mics == ["nombre", "pregunta"]
    assert s.rendered == [ON_SCREEN] and ("Alfred", answer) in s.said


def test_una_respuesta_corta_se_lee_con_el_microfono_cerrado_y_admite_seguimiento(scene):
    """Por ejemplo, una aclaración. No da tiempo a interrumpirla."""
    s = scene(("Alfred", ONE, "Es una AS5600"), replies=["¿Qué modelo es?", A2], records=[heard(), heard(), heard(), QUIET])
    talk = s.run()
    assert s.mics == ["nombre", "pregunta", "seguimiento", "lectura", "seguimiento"] and talk.steps[0].voiced > 0
    assert talked(s.requests[1]) == [("user", ONE), ("assistant", "¿Qué modelo es?"), ("user", "Es una AS5600")]
    assert s.rendered == ["¿Qué modelo es?", A2]


def test_una_deteccion_al_final_no_se_presenta_como_corte(scene):
    take = cut_take()
    late = replace(take, stop=replace(take.stop, given=take.last))
    s = scene(("Alfred", ONE, THREE), [(late, TWO)])
    talk = s.run(yes)
    assert not s.reviews[0].cut and (s.reviews[0].cuts, s.reviews[0].lates) == (0, 1) and s.engine.tally[lab.UNCUT] == 1 and not s.engine.tally[lab.CUTS] and not lab.met(CHAT, talk)
    note = s.requests[1].items[1].text
    assert before.WHOLE in note and before.INTERRUPTED not in note and note in repr(s.requests[2])
    assert "detección al final" in lab.summary([*READY, talk], s.engine, lab.STEPS)


# Límites

def test_el_tiempo_de_la_sesion_deja_de_abrir_el_microfono(scene, monkeypatch):
    for limit, end, mics in ((6.3, lab.SILENCE, ["nombre", "pregunta", "seguimiento", "seguimiento"]), (5., lab.TIME, ["nombre", "pregunta"])):
        monkeypatch.setattr(lab, "SESSION", limit)  # No alcanza para leer la respuesta con el micrófono abierto.
        s = scene(("Alfred", ONE, TWO), records=[heard(), heard(), heard(), QUIET])
        assert s.run().end == end and s.mics == mics


@pytest.fixture
def clock(monkeypatch):
    """Solo avanza cuando la prueba lo dice."""
    now = SimpleNamespace(value=0.)
    monkeypatch.setattr(lab, "monotonic", lambda: now.value)
    return now


@pytest.mark.parametrize("by_hand", [False, True])
@pytest.mark.parametrize("now, opens", [(299.9, True), (300., False), (305., False)])
def test_el_plazo_se_mira_otra_vez_antes_de_abrir_la_pregunta(scene, clock, now, opens, by_hand):
    """Reconocer el nombre y saludar también gastan tiempo. Una pregunta empezada a tiempo no se acorta."""
    def pressed(s):
        s.ask_now.set()
        return replace(QUIET, threshold=-48.)
    s = scene((ONE,) if by_hand else ("Alfred", ONE), records=[pressed if by_hand else heard(), heard()])
    s.wait = lambda kind: setattr(clock, "value", now) if kind == "salida" else None
    result = s.run()
    if opens:
        assert result.end == lab.TIME and s.mics == ["nombre", "pregunta"] and s.limits[1] == lab.QUESTION and len(s.requests) == 1
    else:
        assert isinstance(result, TrialError) and str(result) == lab.TIME_UP and s.mics == ["nombre"] and not s.requests
        assert not s.engine.gate.sent and s.open is None


def test_el_aviso_dice_que_plazo_se_agoto(scene, clock):
    def asleep(s):
        clock.value += 59
        return QUIET
    s = scene(records=[asleep])
    assert str(s.run()) == lab.NOBODY
    clock.value = 0
    s = scene([""] * 5, records=[heard() for _ in range(10)])  # Con cada pregunta fallida empieza otro minuto, pero no otra sesión.
    s.small.transcribe.side_effect = [([segment(t)], None) for t in ("Alfred", "") * 5]
    s.wait = lambda kind: setattr(clock, "value", clock.value + 59.5) if kind == "nombre" else None
    assert str(s.run()) == lab.TIME_UP and s.mics == ["nombre", "pregunta"] * 5 and not s.requests


@pytest.mark.parametrize("where", ["decisión", "pensando", "lectura", "salida"])
def test_ninguna_espera_abre_el_seguimiento_fuera_de_plazo(scene, clock, where):
    def late():
        clock.value = lab.SESSION - lab.FOLLOW + .1

    s = scene(("Alfred", ONE, THREE), [TWO] if where == "decisión" else [],
              [lambda: (late() if where == "pensando" else None, "Es corta." if where == "salida" else A1)[1], A2])
    s.wait = lambda kind: late() if kind == where and s.requests else None
    talk = s.run(lambda review: (late(), yes(review)))
    assert talk.end == lab.TIME and "seguimiento" not in s.mics and talk.steps[-1].end == lab.ANSWERED
    assert s.mics[2:] == ["lectura"] * (where in ("decisión", "lectura")) and len(s.requests) == 1 + (where == "decisión")


def test_tres_consultas_en_toda_la_ventana(scene):
    s = scene(("Alfred", ONE, "Alfred", TWO, THREE), [None, None], simulated=False,
              records=[heard(), heard(), QUIET, heard(), heard(), heard()])
    assert s.run(yes).end == lab.SILENCE and s.engine.gate.left == 2
    talk = s.run(yes)  # Otra conversación no renueva nada.
    assert talk.end == lab.DRY and s.engine.gate.left == 0 and s.mics[-1] == "seguimiento" and len(s.requests) == 3
    assert str(s.run(yes)) == lab.NO_MORE and not s.kinds and len(s.requests) == 3


@pytest.mark.parametrize("failure, text", [
    (TransientError("Se cortó la conexión."), "Se cortó la conexión."), (ModelError("Sin saldo."), "Sin saldo."),
    (Reply("", (Call("abrir", "{}", "1"),)), "ninguna"), (Reply(A1, complete=False), "cortada"), (ValueError(TWO), "La consulta falló.")])
@pytest.mark.parametrize("turn", [1, 2, 3])
def test_un_fallo_de_la_ia_no_se_reintenta_ni_sigue(scene, failure, text, turn):
    s = scene(("Alfred", ONE, THREE), [TWO], [A1, A2, A3][:turn - 1] + [failure, A1, A2], simulated=False)
    talk = s.run(yes)
    assert talk.end == lab.FAILED and text in talk.why and len(talk.steps) == turn and talk.steps[-1].end == lab.FAILED
    assert len(s.requests) == s.engine.gate.sent == turn and s.mics == ["nombre", "pregunta", "lectura", "lectura", "seguimiento"][:[2, 3, 5][turn - 1]]
    assert s.said[-1] == ("Aviso", talk.why) and not s.allowed and not s.session.assistant.agent.turns


# Modo real, con un proveedor sustituido

def test_en_modo_real_cada_envio_espera_su_confirmacion(scene):
    s, seen = scene(("Alfred", ONE, THREE), [TWO], simulated=False), []

    def decide(review):
        seen.append((review.text, review.origin, review.before, review.cut, review.cuts, review.lates, len(s.requests)))
        yes(review)
    talk = s.run(decide)
    assert seen == [(ONE, CALLED, 0, False, 0, 0, 0), (TWO, CUT_IN, 1, True, 1, 0, 1), (THREE, FOLLOWED, 2, False, 1, 0, 2)]
    assert talk.end == lab.SPENT and s.engine.gate.left == 0 and lab.met(CHAT, talk) and s.engine.tally[lab.SENT] == 3
    assert not any("proveedor simulado" in who for who, _ in s.said)
    text = lab.summary([*READY, talk], s.engine, lab.REAL_STEPS)
    assert "Modo: REAL" in text and "Peticiones a OpenAI 3" in text and "Conversación de tres turnos: salió como" in text


@pytest.mark.parametrize("turn", [1, 3])
def test_en_modo_real_no_enviar_la_pregunta_termina(scene, turn):
    s = scene(("Alfred", ONE, THREE), [TWO], simulated=False)
    asked = []
    talk = s.run(lambda r: (asked.append(r), (no if len(asked) == turn else yes)(r)))
    assert talk.end == lab.DISCARDED and len(s.requests) == turn - 1 and len(talk.steps) == turn and s.engine.tally[lab.DROPPED] == 1


def test_el_modo_real_lee_la_configuracion_solo_al_confirmar(scene, monkeypatch):
    s = scene(("Alfred", ONE, THREE), [TWO], simulated=False)
    session = s.engine.session = lab.SesionHilo()
    s.engine.gate, provider = session.gate, Provider(A1, A2, A3)
    assert isinstance(session.source, before.LazyModel) and session.gate.left == lab.SENDS == 3
    ready = []
    monkeypatch.setattr(session.source, "prepare", lambda agent: (ready.append(len(provider.requests)), setattr(session.source, "client", provider)))
    checked = []
    with patch("alfred.config.load_settings") as settings:
        talk = s.run(lambda r: (checked.append(len(ready)), yes(r)))
    settings.assert_not_called()
    assert talk.end == lab.SPENT and checked == [0, 1, 2] and ready == [0, 1, 2] and [roles(r).count("user") for r in provider.requests] == [1, 2, 3]
    session.close()
    assert provider.closed


# Cancelar

@pytest.mark.parametrize("when", ["opening", "greeting", "Said Tú", "thinking", "busy", "preparing", "background", "playing", "analysis", "Review",
                                  "approved", "speaking"])
@pytest.mark.parametrize("nth", [1, 2])
def test_cancelar_es_definitivo(scene, when, nth):
    s = scene(("Alfred", ONE, THREE), [TWO])
    count = 0
    s.provider.replies = [lambda a=a: (s.cancel.set() if when == "busy" and len(s.requests) == nth else None, a)[1] for a in (A1, A2, A3)]
    inner = s.engine.talk

    def watched(*args):
        *rest, notify = args

        def tell(value):
            nonlocal count
            notify(value)
            name = value if isinstance(value, str) else f"Said {value.who}" if isinstance(value, Said) else type(value).__name__
            if name == when:
                count += 1
                if count == nth:
                    s.cancel.set()
        return inner(*rest, tell)
    s.engine.talk = watched

    def decide(review):
        yes(review)
        if when == "approved":
            s.cancel.set()
    result = s.run(decide)
    if when in ("greeting", "Review", "approved", "speaking") and nth == 2:
        return  # Solo pasa una vez.
    assert isinstance(result, InterruptedError), result
    before_, mics = (len(s.notes), len(s.played), len(s.requests)), len(s.kinds)
    sleep(.05)
    assert (len(s.notes), len(s.played), len(s.requests)) == before_ and len(s.kinds) == mics and s.open is None
    assert not s.allowed and s.engine.gate.approved is None and not s.session.assistant.agent.turns
    assert not any(who == lab.RECEIVED for who, _ in s.said)


def test_una_respuesta_que_llega_tarde_no_entra_en_el_hilo(scene, monkeypatch):
    free, monkey = Event(), monkeypatch.setattr
    monkey(before, "THINK", .3)
    s = scene(("Alfred", ONE), [TWO], [A1, lambda: free.wait(5) and A2, A3])
    talk = s.run(yes)
    assert talk.end == lab.FAILED and "dejé de esperar" in talk.why and s.engine.gate.sent == 2
    free.set()
    limit = monotonic() + 5
    while s.engine.gate.answered < 2 and monotonic() < limit:
        sleep(.01)
    assert A2 not in str(s.said) and not s.session.assistant.agent.turns


# Fallos del equipo

@pytest.mark.parametrize("where", [0, 1, 2])
def test_un_cierre_sin_confirmar_en_una_escucha_breve_lo_detiene_todo(scene, where):
    records = [heard(), heard(), heard()]
    records[where] = CloseError("No se pudo confirmar el cierre del micrófono.")
    s = scene(("Alfred", ONE, THREE), records=records)
    result = s.run()
    assert "unclosed" in s.notes and s.engine.tally[lab.UNCLOSED] == 1 and len(s.requests) == (where == 2)
    assert "No se pudo confirmar" in (result.why if where == 2 else str(result)) and s.mics[-1] == ["nombre", "pregunta", "seguimiento"][where]


def test_un_cierre_sin_confirmar_se_nota_aunque_se_cancele(scene):
    def cancelled(s):
        s.cancel.set()
        return CloseError("No se pudo confirmar el cierre del micrófono.")
    s = scene(records=[cancelled])
    assert isinstance(s.run(), InterruptedError) and "unclosed" in s.notes


def test_un_texto_de_una_toma_con_problemas_no_se_ofrece(scene):
    """La captura ya no lo entrega. Si algún día lo hiciera, tampoco se podría confirmar."""
    take = cut_take()
    for bad in (replace(take, fault=obs.UNCLOSED), replace(take, heard=replace(take.heard, problem=obs.STOPPED))):
        s = scene(readings=[(bad, TWO)])
        assert s.run(yes).end == lab.REFUSED and not s.reviews and len(s.requests) == 1 and s.mics[-1] == "lectura"


def test_un_cierre_sin_confirmar_en_la_lectura_no_sigue(scene):
    take, _ = refused(obs.UNCLOSED)
    s = scene(("Alfred", ONE, THREE), [(replace(take, fault=obs.UNCLOSED), None)])
    assert s.run().end == lab.REFUSED and "unclosed" in s.notes and s.mics[-1] == "lectura" and len(s.requests) == 1


@pytest.mark.parametrize("failure, why", [(TrialError("Falta el micrófono."), "Falta el micrófono."), (CaptureError("Sin señal."), "Sin señal."),
                                          (OSError(ONE), lab.BROKEN)])
@pytest.mark.parametrize("where", ["pregunta", "lectura", "seguimiento"])
def test_perder_el_microfono_termina_sin_reintentar(scene, failure, why, where):
    records = {"pregunta": [heard(), failure], "lectura": [heard(), heard()], "seguimiento": [heard(), heard(), failure]}[where]
    s = scene(("Alfred", ONE), [failure] if where == "lectura" else [], records=records)
    result = s.run()
    if where == "pregunta":
        assert isinstance(result, TrialError) and str(result) == why
    else:
        assert result.end == lab.FAILED and result.why == why and result.steps[0].end == lab.ANSWERED and ONE not in repr(result)
    assert s.mics[-1] == where and len(s.requests) == (where != "pregunta")


def test_perder_las_bocinas_deja_la_respuesta_en_pantalla(scene, monkeypatch):
    s = scene(replies=["Es corta."])
    monkeypatch.setattr(lab, "speaker", Mock(side_effect=[s.play, TrialError("Faltan las bocinas.")]))
    talk = s.run()
    assert talk.end == lab.SCREEN and ("Aviso", "Faltan las bocinas.") in s.said and s.mics == ["nombre", "pregunta"]


# El micrófono elegido

def test_la_escucha_breve_abre_solo_el_microfono_elegido(monkeypatch):
    reader, opened, closing = lab.Reader(Mock(hz=1000)), {}, Mock()
    reader.chosen, reader.closing = CHOSEN, closing
    monkeypatch.setattr(lab.cortes, "_locate", lambda sd, chosen: [(7, {}), (3, {})] if chosen == CHOSEN else None)

    def listen(cancel, consume, **options):
        opened.update(options)
        for i in range(options["seconds"] * 50):
            if consume(np.zeros(4) if i < 5 else np.ones(4), 0., 200):
                break
    monkeypatch.setattr(lab, "listen", listen)
    with patch.dict("sys.modules", {"sounddevice": Mock()}):
        reader.hear(Event(), lambda *block: False, seconds=1, single=True)
        assert opened == {"seconds": 1, "single": True, "device": 7} and reader.live == .1
        closing.assert_called_once_with()  # También al agotarse el tiempo.
        reader.hear(Event(), lambda *block: True, seconds=1, single=True)
    assert closing.call_count == 2 and reader.live is None


# El proveedor simulado

def test_el_proveedor_simulado_identifica_cada_turno(scene):
    double = lab.Double(0)
    s = scene(("Alfred", ONE, THREE), [TWO])
    s.session.source = s.session.gate.inner = double
    s.run(yes)
    answers = [text for who, text in s.said if who == "Alfred"]
    assert answers[0] == lab.Double.FIXED and answers[1].startswith("Respuesta de prueba dos.") and answers[2].startswith("Respuesta de prueba tres.")
    assert "dos mensajes tuyos, una respuesta mía y un aviso de que me cortaste" in answers[1] and "siete palabras" in answers[1]
    assert "tres mensajes tuyos, dos respuestas mías y un aviso de que me cortaste" in answers[2]
    for text in answers:
        parts, reason = spoken(text, codes=True)
        assert parts and not reason and before.SHORTEST < len(text) / 15 < before.LONGEST
    who, trace = s.said[-1]
    assert who == lab.RECEIVED and [line.split(":")[0] for line in trace.splitlines()] == [
        "1 · Tú", "2 · Aplicación", "3 · Alfred", "4 · Tú", "5 · Alfred", "6 · Aplicación", "7 · Tú"] and trace.endswith(THREE)
    late = [Message("user", ONE), Message("app", f"Registro. {before.WHOLE}."), Message("assistant", A1), Message("user", TWO)]
    assert "ningún aviso de que me cortaste y otro de que hablaste al final" in double.complete("", late, [], 9).text


def doubled(s, kind=lab.Double, delay=0):
    s.session.source = s.session.gate.inner = kind(delay)
    return s.session.source


def test_el_proveedor_de_prueba_suelta_lo_recibido_al_acabar(scene):
    """La ventana ya lo muestra. En el proveedor no debe quedar nada para la conversación siguiente."""
    s = scene(("Alfred", ONE, THREE, "Alfred", "Eso es todo"), [TWO], records=[heard() for _ in range(5)])
    double = doubled(s)
    s.run(yes)
    assert s.said[-1][0] == lab.RECEIVED and THREE in s.said[-1][1] and not double.received
    assert s.run().end == lab.FAREWELL and not double.received and [who for who, _ in s.said].count(lab.RECEIVED) == 1
    s = scene(readings=[TrialError("Falta el micrófono.")])  # Un fallo después de una respuesta.
    double = doubled(s)
    assert s.run().end == lab.FAILED and s.said[-1][0] == lab.RECEIVED and ONE in s.said[-1][1]
    assert not double.received


def test_una_consulta_abandonada_tampoco_deja_el_texto(scene):
    """Al cancelar, el hilo de la consulta sigue esperando. Lo que anote después no puede quedar a mano."""
    s = scene()

    class Slow(lab.Double):
        def complete(self, *args):
            s.cancel.set()
            return super().complete(*args)
    double = doubled(s, Slow, .4)
    assert isinstance(s.run(), InterruptedError) and s.engine.gate.answered == 0 and not double.received
    limit = monotonic() + 5
    while not s.engine.gate.answered and monotonic() < limit:
        sleep(.01)
    assert s.engine.gate.answered == 1 and not double.received and not any(who == lab.RECEIVED for who, _ in s.said)


def test_las_instrucciones_piden_los_datos_que_faltan(scene):
    s = scene(records=[heard(), heard(), QUIET])
    s.run()
    text = s.requests[0].instructions
    assert "no inventes pines ni valores" in text and "sin repetir tu nombre" in text and before.SesionDirigida.guidance in text


# Privacidad y estructura

def test_nada_de_lo_dicho_queda_en_resultados_resumen_ni_registros(scene, caplog):
    caplog.set_level(logging.DEBUG)
    done = []
    for texts, readings, decide in ((("Alfred", ONE, THREE), [TWO], yes), (("Alfred", ONE), [TWO], no)):
        s = scene(texts, readings)
        done.append((s, s.run(decide)))
    s = scene(replies=[ValueError(ONE)])
    done.append((s, s.run()))
    for s, talk in done:
        text = repr(talk) + caplog.text + lab.summary([*READY, talk], s.engine, lab.STEPS, None, [(2, "Sin saldo.")])
        for secret in ("noria", "pintura", "cabinas"):
            assert secret not in text


def test_la_practica_no_conoce_la_ventana_ni_herramientas():
    tree = ast.parse(Path(lab.__file__).read_text(encoding="utf-8"))
    names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any(n in ("tkinter", "alfred.tools") or "practica" in n for n in names)
    session = lab.SesionHilo(Provider())
    assert session.tools == () and not session.offers and not session.assistant.agent.tools
    assert (lab.FOLLOW, lab.FOLLOWUPS, lab.SENDS, lab.SESSION, lab.IDLE) == (6, 2, 3, 300, 60)


def test_cargar_no_lee_claves_ni_consulta(monkeypatch):
    small = object()
    monkeypatch.setattr(lab.frase, "load", lambda cancel: (SimpleNamespace(small=small), ([], [])))
    monkeypatch.setattr(lab, "motor", lambda: SimpleNamespace(hz=1000, render=lambda *_, **__: VOICE[:900].copy()))
    monkeypatch.setattr(lab.silero, "load", lambda: "silero")
    with patch("alfred.config.load_settings") as settings:
        fake, ports = lab.load(Event())
        assert fake.simulated and isinstance(fake.session.source, lab.Double) and ports == ([], [])
        assert fake.reader.small is small and fake.reader.speech == "silero" and len(fake.reader.greeting)
        real, _ = lab.load(Event(), simulated=False)
        assert not real.simulated and isinstance(real.session.source, before.LazyModel) and real.gate.left == 3
        settings.assert_not_called()
    fake.session.close(), real.session.close()


# Resumen

def test_el_resumen_separa_origen_cortes_decisiones_y_tiempos(scene):
    s = scene(("Alfred", ONE, THREE), [TWO])
    chat = s.run(yes)
    s.records, s.readings = iter([heard(), heard(), QUIET]), []
    s.small.transcribe.side_effect = [([segment(t)], None) for t in ("Alfred", ONE)]
    s.provider.replies = [A1]
    quiet = s.run(step=3)
    text = lab.summary([*READY, chat, quiet], s.engine, lab.STEPS)
    for part in ("Práctica 18B.4", "Modo: SIMULACIÓN", "3 · Conversación de tres turnos · terminó por límite de continuaciones · seguimiento activado",
                 "1 · «Alfred» · respondida · corte a los", "2 · interrupción · respondida · leída entera con el micrófono abierto",
                 "3 · seguimiento · respondida · leída con el micrófono cerrado", "tu decisión", "4 · Control · terminó por nadie siguió",
                 "cortes 1 · detecciones sin corte 0 · sin que hablaras 0", "confirmados 1 · descartados 0",
                 "Peticiones al proveedor simulado 4, respondidas 4. Herramientas disponibles 0", "micrófono cerrado 9 · sin confirmar 0",
                 "Conversación de tres turnos: salió como pedía la consigna.", "Control: salió como", "son tu tiempo, no latencia"):
        assert part in text, part
    assert "Sin saludo" not in text and "sin que hablaras. Los datos" not in text and "Prueba incompleta, 3 de 4" in lab.summary(
        [*READY, chat], s.engine, lab.STEPS)


TEXTS = "Textos por confirmar {} · confirmados {} · descartados {} · rechazados con «Yo no hablé» {} · caducados {}"


def test_dos_interrupciones_completan_los_turnos_sin_probar_el_seguimiento(scene):
    """La primera serie con micrófono: dos cortes confirmados y, en el control, un corte que la persona no provocó."""
    s = scene(("Alfred", ONE) * 2, [TWO, THREE, TWO], [A1, A2, A3, A1])
    chat, quiet = s.run(yes), s.run(lambda r: r.discard(alone=True), step=3)
    text = lab.summary([*READY, chat, quiet], s.engine, lab.STEPS)
    assert "Conversación de tres turnos: no salió como pedía la consigna. Se completaron los tres turnos" in text
    assert "Quedó sin probar el seguimiento" in text and "Control: no salió como pedía la consigna." in text and "falso corte" in text
    assert TEXTS.format(3, 2, 0, 1, 0) in text and "cortes 3 · detecciones sin corte 0 · sin que hablaras 1" in text
    assert "Peticiones al proveedor simulado 4, respondidas 4" in text and "cerrado 7 · sin confirmar 0" in text
    assert not lab.met(CHAT, chat) and not lab.met(CONTROL, quiet) and not lab.gap(CONTROL, quiet)


def test_que_quedo_sin_probar(scene):
    follows = scene(("Alfred", ONE, TWO, THREE)).run()
    assert "Quedó sin probar la interrupción" in lab.gap(CHAT, follows) and not lab.gap(CONTROL, follows)
    both = scene(("Alfred", ONE, THREE), [TWO]).run(yes)
    dropped = scene(readings=[TWO, THREE]).run(lambda r: yes(r) if r.text == TWO else no(r))
    broken = scene(readings=[TWO, THREE], replies=[A1, A2, ModelError("Sin saldo.")]).run(yes)
    assert len(dropped.steps) == len(broken.steps) == 3 and not any(lab.gap(CHAT, t) for t in (both, dropped, broken))


@pytest.mark.parametrize("decide, counts", [(yes, (1, 1, 0, 0, 0)), (no, (1, 0, 1, 0, 0)), (lambda r: r.discard(alone=True), (1, 0, 0, 1, 0)),
                                            (None, (1, 0, 0, 0, 1))])
def test_cada_texto_se_cuenta_una_vez_y_en_su_sitio(scene, monkeypatch, decide, counts):
    monkeypatch.setattr(before, "DECIDE", .15)
    s = scene(readings=[TWO], records=[heard(), heard(), QUIET])
    assert TEXTS.format(*counts) in lab.summary([*READY, s.run(decide)], s.engine, lab.STEPS)


def test_yo_no_hable_sin_transcripcion_no_cuenta_ningun_texto(scene):
    s = scene(readings=[refused(frase.DOUBTFUL)])
    talk = s.engine.mark(3, s.run(step=3))
    text = lab.summary([*READY, talk, talk], s.engine, lab.STEPS)
    assert TEXTS.format(0, 0, 0, 0, 0) in text and "sin que hablaras 1" in text
    assert not lab.met(CONTROL, talk) and "Control: no salió" in text and "falso corte" in text


def test_las_cifras_cercanas_a_la_decision_solo_salen_con_yo_no_hable(scene):
    s = scene(readings=[TWO])
    talk = s.run(lambda r: r.discard(alone=True), step=3)
    text = lab.summary([*READY, talk, talk], s.engine, lab.STEPS)
    assert "Al decidir, el sonido superaba el umbral en 4.2 dB y Silero marcó voz en 9 de las últimas 31 ventanas" in text
    assert "En el 4, a " in text and "no explican la causa" in text and "falso corte a los" in text and "Control: no salió" in text
    s = scene(readings=[TWO])
    assert "Silero" not in lab.summary([*READY, s.run(no)], s.engine, lab.STEPS)


def test_cada_consigna_se_cumple_solo_con_lo_suyo(scene):
    drop = scene(("Alfred", ONE), [TWO]).run(no)
    assert lab.met(CONTROL, drop) and not lab.met(CHAT, drop)
    twice = scene(("Alfred", ONE), [TWO, THREE]).run(yes)
    assert len(twice.steps) == 3 and not lab.met(CHAT, twice)  # Faltó seguir sin llamar.
    # En el control, solo descartarla dice que la interrupción fue de la persona.
    s = scene(("Alfred", ONE), [TWO], records=[heard(), heard(), QUIET])
    sure = s.run(yes)
    assert not lab.met(CONTROL, sure)
    for name, talk, wrong in ((CONTROL, sure, True), (CONTROL, drop, False), (CHAT, sure, False)):
        assert ("falso corte" in " ".join(lab._lines(name, talk, 0))) == wrong
    assert not lab.met(CONTROL, scene(("Alfred", ONE), [TWO]).run(lambda r: r.discard(alone=True)))
    assert not lab.met(CONTROL, scene(readings=[refused(frase.DOUBTFUL)]).run())
    three = scene(("Alfred", ONE, TWO, THREE)).run()
    assert not lab.met(CHAT, three)  # Tres turnos sin ninguna interrupción.
    deaf = trial(before.DEAF).take
    deaf = replace(deaf, heard=replace(deaf.heard, problem="sin alineación"))
    s = scene(readings=[(deaf, None)], records=[heard(), heard(), QUIET])
    talk = s.run()
    assert talk.end == lab.SILENCE and not lab.met(CONTROL, talk) and "sin poder oírte (sin alineación)" in lab.summary([*READY, talk], s.engine, lab.STEPS)
