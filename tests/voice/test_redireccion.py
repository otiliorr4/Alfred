"""Práctica 18B.3 con equipo, sala, Silero, Small, Serena y proveedor simulados. Nada abre audio real, red ni claves."""
import ast
from dataclasses import replace
import logging
from pathlib import Path
import sys
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("av")
from alfred.agent import Turn
from alfred.interface import Option, Question, YES
from alfred.model import Call, Message, ModelError, Reply, TransientError
from alfred.voice import eco, frase, observacion as obs, redireccion as lab
from alfred.voice.conversacion import ON_SCREEN
from alfred.voice.intervencion import TrialError
from alfred.voice.redireccion import CONFIRM, CONTROL, DISCARD, Review, Said
from alfred.voice.respuesta import spoken
from alfred.voice.sesion import TextoInvalido
from . import test_parada as base
from .test_cortes import CHOSEN
from .test_eco import fake
from .test_frase import Device, Small, clips, prepared, seen, words  # noqa: F401
from .test_intervencion import RATE, serena, typing

QUESTION = "¿Por qué oscila la noria azul?"
FIRST = ("La noria azul oscila porque su freno llega tarde y la rueda sigue girando un poco más de la cuenta. También influye el "
         "viento de costado, que empuja las cabinas vacías hacia el mismo lado.")
HEARD = "Espera, ¿qué es el freno de esa noria?"
SECOND = "El freno es la pieza que sujeta la rueda. En esa noria actúa con retraso."
LONG = "Uno. " + "Esto no cabe en una lectura breve. " * 12
READY = base.history([])
STEP = {name: lab.STEPS.index(name) for name in lab.STEPS}


class Provider:
    """Guarda lo que recibe. replies son textos, Reply, excepciones o funciones que se ejecutan durante la consulta."""
    provider = "el proveedor de pruebas"
    received = ()

    def __init__(self, *replies):
        self.replies, self.requests, self.closed = list(replies), [], False

    def complete(self, instructions, items, tools, timeout, allow_tools=True):
        self.requests.append(SimpleNamespace(instructions=instructions, items=tuple(items), tools=tools, timeout=timeout))
        reply = self.replies.pop(0)
        if callable(reply):
            reply = reply()
        if isinstance(reply, Exception):
            raise reply
        return Reply(reply) if isinstance(reply, str) else reply

    def close(self):
        self.closed = True


class Bench:
    def __init__(self, clips, seen, prepared, monkeypatch):
        self.clips, self.seen, self.prepared = clips, seen, prepared
        self.played, self.rendered, self.scripts, self.notes = [], [], [], []
        self.where = Mock(side_effect=lambda chosen: self.play)
        monkeypatch.setattr(lab, "speaker", self.where)

    def play(self, samples, hz, cancel, ready):
        assert self.device is None or self.device.stop.is_set()  # El micrófono ya está cerrado.
        self.played.append(samples)
        ready()

    def render(self, phrase, rng, cancel=None):
        self.rendered.append(phrase)
        return serena(40 + len(self.rendered), self.length)

    def engine(self, *replies, small=None, simulated=True, budget=None):
        self.length = 4.2
        self.small = small or Small(HEARD)
        self.provider = Provider(*(replies or (FIRST, SECOND)))
        self.session = lab.SesionDirigida(self.provider, budget or (40 if simulated else lab.SENDS))
        voice = frase.Voice(**self.clips, small=self.small)
        reader = lab.Reader(SimpleNamespace(hz=RATE, render=self.render))
        reader.whole = lambda *args: self.scripts.append(lab.Reader.whole(reader, *args)) or self.scripts[-1]
        self.motor = lab.Engine(voice, reader, self.session, simulated)
        return self.motor

    def run(self, decide=None, *, question=QUESTION, at=4., step=2, cancel=None, on=None, extra=None, device=None, seconds=2.):
        """Un ensayo. decide responde a cada Review. on(fase) se llama con cada aviso."""
        self.cancel, self.device = cancel or Event(), None
        size, begin, talk = RATE // 50, round((eco.PRE + (at or 0)) * 50), words(seconds, RATE)

        def room(now):
            block = np.zeros(size)
            if at is not None and now >= begin:
                part = talk[(now - begin) * size:][:size]
                block[:len(part)] += part
            return block + (extra(now) if extra else 0)

        self.device = d = Device(self.seen, RATE, extra=room, **(device or {}))

        def notify(value):
            self.notes.append(value)
            if on:
                on(value)
            if isinstance(value, Review) and decide:
                decide(value)

        with patch.dict(sys.modules, {"sounddevice": d.sd}):
            try:
                return self.motor.trial(step, question, CHOSEN, self.prepared(RATE), obs.Marks(), self.cancel, notify)
            except (TrialError, InterruptedError) as exc:
                return exc

    @property
    def allowed(self):
        return bool(self.session.assistant.privacy().consent)

    @property
    def opened(self):
        return self.device.sd.Stream.call_count

    @property
    def phases(self):
        return [n for n in self.notes if isinstance(n, str)]

    @property
    def said(self):
        return [(n.who, n.text) for n in self.notes if isinstance(n, Said)]


@pytest.fixture
def bench(clips, seen, prepared, monkeypatch):
    return Bench(clips, seen, prepared, monkeypatch)


def yes(review):
    assert review.confirm(review.text)


def no(review):
    assert review.discard()


def roles(request):
    return [item.role for item in request.items]


# El recorrido completo

def test_interrumpir_confirmar_y_recibir_la_respuesta_nueva(bench):
    engine = bench.engine()
    trial = bench.run(yes)
    assert trial.end == lab.ANSWERED and trial.take.cut and not trial.edited and not trial.screen
    # Una consulta por texto aprobado, sin herramientas ni recuerdos.
    first, second = bench.provider.requests
    assert roles(first) == ["app", "user"] and first.items[-1].text == QUESTION
    assert roles(second) == ["user", "app", "assistant", "app", "user"]
    assert [second.items[i].text for i in (0, 2, 4)] == [QUESTION, FIRST, HEARD]
    assert lab.INTERRUPTED in second.items[1].text and "No consta" in second.items[1].text
    assert first.tools == second.tools == [] and max(first.timeout, second.timeout) <= lab.THINK
    # Una sola apertura del micrófono, cerrada antes de decidir, consultar y volver a leer.
    assert bench.opened == 1 and bench.device.sd.Stream.return_value.close.call_count == 1
    review = next(i for i, n in enumerate(bench.notes) if isinstance(n, Review))
    assert bench.notes.index("analysis") < bench.notes.index("transcribing") < review
    assert [p for p in bench.phases if p in ("thinking", "preparing", "opening", "speaking")] == \
        ["thinking", "preparing", "opening", "thinking", "preparing", "speaking"]
    assert [x for x in bench.said if x[1]] == [("Tú", QUESTION), ("Alfred", FIRST), ("Tú", HEARD), ("Alfred", SECOND)]
    assert (engine.gate.sent, engine.gate.answered) == (2, 2) and engine.tally == {lab.CUTS: 1, lab.HEARD: 1, lab.SENT: 1}
    assert trial.thought is not None and trial.voiced > 0 and trial.decided >= 0


def test_la_explicacion_anterior_no_vuelve_a_sonar(bench):
    engine = bench.engine()
    trial = bench.run(yes)
    given = round(trial.take.stop.given * RATE)
    with patch.dict(sys.modules, {"sounddevice": bench.device.sd}):
        answer = eco.located(bench.device.sd, bench.scripts[0], RATE, CHOSEN)[0]
    assert np.array_equal(bench.device.out[:given, 0], answer[:given]) and np.abs(answer[given:]).max() > .01
    assert not bench.device.out[given:].any() and len(bench.scripts) == 1
    parts, _ = spoken(FIRST, codes=True)
    after = bench.rendered[len(parts):]
    assert len(parts) > 1 and bench.rendered[:len(parts)] == [*parts] and after == [*spoken(SECOND, codes=True)[0]]
    assert len(bench.played) == len(after)
    assert bench.seen.clean() and not bench.small.audio.any() and engine.gate.sent == 2


def test_el_registro_no_inventa_lo_que_se_oyo():
    def record(given, note=""):
        take = trial(lab.ANSWERED).take
        turn = lab.interrupted(Turn(QUESTION, FIRST, note), replace(take, stop=given and replace(take.stop, given=given)))
        assert (turn.message, turn.answer) == (QUESTION, FIRST)
        return turn.record

    text = record(4.1, "Nota previa.")
    assert text.startswith("Nota previa. " + lab.INTERRUPTED) and "más o menos el 30 por ciento" in text
    for given, part in ((1.1, "menos del 10 por ciento"), (.5, "menos del 10 por ciento"), (10.98, "el 100 por ciento")):
        assert part in record(given) and lab.WHOLE not in record(given)
    for given in (11., 11.02, 40., None):  # Ya no quedaba nada que cortar, tampoco en el límite.
        text = record(given)
        assert text.startswith(lab.WHOLE) and "No consta que se acortara" in text and "por ciento" not in text
        assert "interrump" not in text.lower() and "cort" not in text.replace("acortara", "")
    assert all("No consta" in record(g) and "hasta dónde la oyó" in record(g) for g in (4.1, 11.))


# Una voz que se detecta cuando ya no queda lectura

@pytest.mark.parametrize("left, cut", [(.02, True), (0., False), (-.06, False)])
def test_sin_voz_pendiente_no_hay_interrupcion_que_contar(bench, monkeypatch, left, cut):
    """left es lo que quedaba por entregar. Se puede confirmar o descartar igual, con sus mismos permisos."""
    engine, listen = bench.engine(FIRST, SECOND, FIRST), frase.listen

    def ending(*args):
        take, text = listen(*args)
        return replace(take, last=take.stop.given + left), text
    monkeypatch.setattr(lab.frase, "listen", ending)
    sent = bench.run(yes)
    asked = next(n for n in bench.notes if isinstance(n, Review))
    note = bench.provider.requests[1].items[1].text
    assert sent.end == lab.ANSWERED and sent.take.cut == asked.cut == lab.met(CONFIRM, sent) == lab.met(lab.REAL, sent) == cut
    assert (lab.INTERRUPTED in note, lab.WHOLE in note) == (cut, not cut) and lab.settled(CONFIRM, sent)
    assert roles(bench.provider.requests[1]) == ["user", "app", "assistant", "app", "user"] and engine.gate.sent == 2
    dropped = bench.run(no, step=STEP[DISCARD])
    assert dropped.end == lab.DISCARDED and lab.met(DISCARD, dropped) == cut and lab.settled(DISCARD, dropped)
    assert engine.gate.sent == engine.gate.answered == 3 and not bench.allowed and engine.gate.approved is None
    kind = lab.CUTS if cut else lab.UNCUT
    assert engine.tally == {kind: 2, lab.HEARD: 2, lab.SENT: 1, lab.DROPPED: 1}
    text = lab.summary([*READY, sent, dropped, trial(lab.SILENT)], engine, lab.STEPS)
    assert f"cortaron la lectura {2 * cut}, el texto acabó como se pidió en 2. Falsos cortes 0" in text
    assert f"{3 if cut else 1} de 3 ensayos salieron" in text and ("no consta que se acortara" in text) == (not cut)


def test_hablar_en_el_ultimo_instante_se_revisa_sin_fingir_un_corte(bench):
    engine = bench.engine()
    trial = bench.run(yes, at=9. - eco.PRE - .04)
    assert trial.take.stop.given >= trial.take.last and not trial.take.cut and trial.end == lab.ANSWERED
    assert bench.provider.requests[1].items[-1].text == HEARD and engine.gate.sent == 2 and engine.tally[lab.UNCUT] == 1
    assert lab.WHOLE in bench.provider.requests[1].items[1].text and not lab.met(CONFIRM, trial)


# Un corte que la persona no provocó

def test_un_falso_corte_rechazado_sigue_siendo_un_falso_corte(bench):
    """Como en la serie física: a mitad de la lectura del control, Small duda y la persona dice que no habló."""
    engine = bench.engine(FIRST, FIRST, SECOND, small=Small("Adiós, noria", sure=False))
    result = bench.run(yes, step=STEP[CONTROL])
    history, (first,) = engine.session.assistant.agent.turns, bench.provider.requests
    assert result.end == lab.REFUSED and result.take.cut and [(t.message, t.answer) for t in history] == [(QUESTION, FIRST)]
    for case in (result, engine.mark(STEP[CONTROL], result)):  # También antes de que lo diga.
        assert lab.told(CONTROL, case).startswith("falso corte · sin texto que confirmar") and not lab.met(CONTROL, case)
        text = lab.summary([*READY, trial(lab.ANSWERED), trial(lab.DISCARDED), case], engine, lab.STEPS)
        assert "5 · Sin hablar · falso corte · " in text and "Falsos cortes 1" in text and "2 de 3 ensayos" in text
    assert "(transcripción dudosa), y dijiste que no habías hablado" in text and "· En el 5, a " in text and "noria" not in text
    # Ni otra consulta, ni permiso, ni rastro de lo rechazado, tampoco en el ensayo siguiente.
    assert not any(isinstance(n, Review) for n in bench.notes) and len(bench.provider.requests) == engine.gate.sent == 1
    assert engine.session.assistant.agent.turns == history and not history[0].record and not bench.allowed and not bench.played
    bench.small.text, bench.small.sure = HEARD, True
    assert bench.run(yes).end == lab.ANSWERED and engine.gate.sent == 3
    assert roles(bench.provider.requests[1]) == roles(first) and "Adiós" not in repr(bench.provider.requests)


@pytest.mark.parametrize("name", [CONFIRM, DISCARD])
def test_un_corte_ajeno_nunca_es_un_acierto(name):
    marked = trial(lab.WANTED[name], alone=True)
    assert lab.told(name, marked).startswith("falso corte") and not (lab.met(name, marked) or lab.cut(name, marked))
    assert not lab.settled(name, marked)


def test_un_equipo_que_falla_no_se_cuenta_como_final():
    take = replace(trial(lab.REFUSED).take, stop=None)
    assert "detección al final, no consta" in lab.told(CONFIRM, lab.Trial(lab.REFUSED, take))
    text = lab.told(CONTROL, lab.Trial(lab.REFUSED, replace(take, fault=obs.STUCK)))
    assert text.startswith("falsa detección sin corte, no consta") and "al final" not in text


def test_descartar_no_envia_ni_queda_en_el_contexto(bench):
    engine = bench.engine(FIRST, FIRST, SECOND)
    trial = bench.run(no)
    assert trial.end == lab.DISCARDED and not trial.alone and len(bench.provider.requests) == 1 and not bench.played
    assert bench.phases[-1] == "transcribing" and engine.gate.sent == 1 and not bench.allowed
    # El ensayo siguiente empieza limpio: ni el borrador descartado ni la conversación anterior llegan a la IA.
    bench.small.text = "Mejor dime otra cosa"
    assert bench.run(yes).end == lab.ANSWERED
    assert roles(bench.provider.requests[1]) == ["app", "user"]
    assert HEARD not in repr(bench.provider.requests) and engine.tally[lab.DROPPED] == engine.tally[lab.SENT] == 1


def test_corregir_envia_solo_el_texto_corregido(bench):
    bench.engine()
    trial = bench.run(lambda r: r.confirm("  ¿Qué es la palanca de esa noria?  "))
    assert trial.end == lab.ANSWERED and trial.edited
    assert bench.provider.requests[1].items[-1] == Message("user", "¿Qué es la palanca de esa noria?")
    assert HEARD not in repr(bench.provider.requests)


@pytest.mark.parametrize("text", ["No abras el programa todavía", "No", "Abre la calculadora", "Cancela"])
def test_negaciones_y_ordenes_solo_son_texto(bench, text):
    """Nada decide por la persona ni se ejecuta, tampoco un atajo local."""
    engine = bench.engine(small=Small(text))
    with patch("alfred.agent.execute") as execute, patch("alfred.voice.sesion.match") as shortcut:
        kept = []
        assert bench.run(lambda r: (kept.append(r.text), no(r))).end == lab.DISCARDED
        assert kept == [text] and engine.gate.sent == 1
        bench.provider.replies[:] = [FIRST, SECOND]
        assert bench.run(yes).end == lab.ANSWERED
    assert bench.provider.requests[-1].items[-1].text == text
    execute.assert_not_called(), shortcut.assert_not_called()


# Sin interrupción, o con una que no vale

def test_en_silencio_termina_sin_transcribir_ni_consultar_otra_vez(bench):
    engine = bench.engine()
    trial = bench.run(at=None, step=STEP[CONTROL])
    assert trial.end == lab.SILENT and trial.take.phrase is None and not bench.small.heard and engine.gate.sent == 1
    assert not bench.played and bench.phases[-1] == "analysis" and lab.met(CONTROL, trial) and not engine.tally[lab.CUTS]


def test_solo_teclado_no_interrumpe(bench):
    engine = bench.engine()
    trial = bench.run(at=None, extra=lambda now: typing(RATE // 50, seed=now) if now > 180 else 0)
    assert trial.end == lab.SILENT and engine.gate.sent == 1 and not bench.small.heard


@pytest.mark.parametrize("small, refusal", [(Small(HEARD, sure=False), frase.DOUBTFUL), (Small(""), frase.DOUBTFUL),
                                            (Small(HEARD, more=[False]), frase.DOUBTFUL),
                                            (Small(before=Mock(side_effect=OSError(HEARD))), frase.FAILED)])
def test_un_texto_dudoso_vacio_o_fallido_no_llega_a_revisarse(bench, small, refusal):
    engine = bench.engine(small=small)
    trial = bench.run(yes)
    assert trial.end == lab.REFUSED and trial.take.phrase.refusal == refusal and trial.take.cut
    assert not any(isinstance(n, Review) for n in bench.notes) and engine.gate.sent == 1 and not bench.played
    assert refusal in lab.told(CONFIRM, trial) and HEARD not in repr(trial)


def test_una_frase_que_no_termina_no_se_envia(bench):
    engine = bench.engine()
    trial = bench.run(yes, seconds=9)
    assert trial.take.phrase.refusal == frase.LIMIT and trial.end == lab.REFUSED and not bench.small.heard
    assert engine.gate.sent == 1 and frase.LIMIT in lab.told(CONFIRM, trial)


def test_un_cierre_sin_confirmar_no_transcribe_ni_envia(bench):
    engine = bench.engine()
    trial = bench.run(yes, device={"refuses": True})
    assert trial.end == lab.REFUSED and trial.take.phrase.refusal == obs.UNCLOSED and "unclosed" in bench.phases
    assert not bench.small.heard and engine.gate.sent == 1 and not bench.played


def test_un_detector_atascado_termina_el_ensayo(bench, monkeypatch):
    engine, free = bench.engine(), Event()
    monkeypatch.setattr(frase, "WAIT", .2), monkeypatch.setattr(frase, "AFTER", 1.)
    real = frase.Follower.sent

    def stuck(self, i, size):
        if self.cut.pos is not None:
            bench.seen.stuck.set(), free.wait(20)
        return real(self, i, size)
    monkeypatch.setattr(frase.Follower, "sent", stuck)
    try:
        result = bench.run(yes)
    finally:
        free.set()
    assert isinstance(result, TrialError) and str(result) == frase.HUNG and "hung" in bench.phases
    assert engine.gate.sent == 1 and not bench.small.heard


def test_un_corte_por_ganancia_se_marca_y_no_envia(bench):
    """Un corte sin que nadie hable. La persona lo dice y queda anotado, sin texto."""
    engine = bench.engine()
    trial = bench.run(lambda r: r.discard(alone=True), step=STEP[CONTROL])
    assert trial.end == lab.DISCARDED and trial.alone and not lab.met(CONTROL, trial) and not lab.met(DISCARD, trial)
    assert engine.odd == [(STEP[CONTROL], trial.take)] and engine.tally[lab.ALONE] == 1 and not engine.tally[lab.DROPPED]
    assert engine.gate.sent == 1 and HEARD not in repr(trial)
    refused = replace(trial, end=lab.REFUSED, alone=False)
    assert engine.mark(3, refused).alone and engine.tally[lab.ALONE] == 2 and engine.odd[-1] == (3, trial.take)


@pytest.mark.parametrize("answer, reason", [(LONG, "longitud"), ("Mira:\n```\nx = 1\n```", None), ("Vale.", None)])
def test_una_respuesta_que_no_se_puede_leer_deja_el_micrófono_cerrado(bench, answer, reason):
    engine = bench.engine(answer)
    trial = bench.run(yes)
    assert trial.end == lab.UNSPOKEN and trial.screen and (reason is None or trial.screen == reason)
    assert not bench.opened and "opening" not in bench.phases and engine.gate.sent == 1 and trial.take is None
    assert ("Alfred", answer) in bench.said and trial.screen in lab.told(CONFIRM, trial)


def test_una_lectura_demasiado_larga_no_abre_el_microfono(bench, monkeypatch):
    bench.engine()
    monkeypatch.setattr(lab, "LONGEST", 6.)
    assert bench.run(yes).screen == "duración excesiva" and not bench.opened


# La decisión

def test_una_decision_vale_una_sola_vez():
    review = Review(HEARD)
    assert review.confirm(HEARD) and not review.confirm(HEARD) and not review.confirm("Otro texto") and not review.discard()
    assert review.wait(Event()) == HEARD and review.text is None and not review.confirm(HEARD)
    review = Review(HEARD)
    assert review.discard() and not review.confirm(HEARD) and review.wait(Event()) is None


def test_dos_clics_a_la_vez_solo_aprueban_uno():
    for _ in range(30):
        review, start, won = Review(HEARD), Event(), []
        clicks = [Thread(target=lambda t=t: (start.wait(), won.append((review.confirm(t), t)))) for t in "ab"]
        [c.start() for c in clicks], start.set(), [c.join() for c in clicks]
        assert sum(ok for ok, _ in won) == 1 and review.wait(Event()) == next(t for ok, t in won if ok)


@pytest.mark.parametrize("text", ["", "   ", "dos\nlíneas", "/privacidad", "x" * 501, "Recuerda que la noria es azul"])
def test_un_texto_no_valido_deja_la_decision_pendiente(text):
    review = Review(HEARD)
    with pytest.raises(TextoInvalido):
        review.confirm(text)
    assert not review.done.is_set() and review.confirm(HEARD)


def test_sin_decision_caduca_y_no_se_envia(bench, monkeypatch):
    engine = bench.engine()
    monkeypatch.setattr(lab, "DECIDE", .3)
    kept = []
    trial = bench.run(kept.append)
    assert trial.end == lab.EXPIRED and engine.gate.sent == 1 and engine.tally[lab.LATE] == 1 and not bench.played
    assert not kept[0].confirm(HEARD) and engine.gate.sent == 1


def test_un_clic_en_el_ultimo_instante_no_revive_lo_caducado(monkeypatch):
    monkeypatch.setattr(lab, "DECIDE", 0.)
    review = Review(HEARD)
    assert not review.confirm(HEARD) and review.wait(Event()) is None and review.why == lab.EXPIRED


def test_cancelar_gana_a_una_confirmacion():
    review, cancel = Review(HEARD), Event()
    assert review.confirm(HEARD)
    cancel.set()
    with pytest.raises(InterruptedError):
        review.wait(cancel)


# La compuerta

def test_sin_aprobacion_vigente_no_sale_nada():
    provider = Provider("a", "b", "c")
    gate = lab.Gate(provider, 2)

    def ask(text):
        return gate.complete("", [Message("app", "x"), Message("user", text)], ["algo"], 9)
    for before in (lambda: None, lambda: gate.approve("otro"), lambda: (gate.approve("uno"), gate.approve(None))):
        before()
        with pytest.raises(ModelError, match="No se envió"):
            ask("uno")
    assert not provider.requests and gate.sent == 0
    gate.approve("uno")
    assert ask("uno").text == "a" and provider.requests[0].tools == []
    with pytest.raises(ModelError):
        ask("uno")  # La aprobación ya se gastó.
    gate.approve("uno"), ask("uno"), gate.approve("uno")
    with pytest.raises(ModelError):
        ask("uno")  # Y también las consultas.
    assert (gate.sent, gate.answered, gate.left, len(provider.requests)) == (2, 2, 0, 2)


def test_dos_consultas_a_la_vez_gastan_una_aprobacion():
    provider, results = Provider(lambda: sleep(.05) or "a", "b"), []
    gate = lab.Gate(provider, 9)
    gate.approve("uno")

    def ask():
        try:
            results.append(gate.complete("", [Message("user", "uno")], [], 9))
        except ModelError as exc:
            results.append(exc)
    threads = [Thread(target=ask) for _ in range(5)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert len(provider.requests) == 1 and sum(isinstance(r, Reply) for r in results) == 1


def test_el_permiso_de_conversar_no_se_hereda(bench):
    bench.engine()
    question = Question("¿?", "¿?", (Option(YES, "Sí"), Option("n", "No")))
    assert bench.session.ask(question) == ""
    bench.run(no)
    assert not bench.allowed and bench.session.ask(question) == ""
    bench.session.gate.approve("algo")
    assert bench.session.ask(question) == YES and bench.session.ask(replace(question, strong=True)) == ""


@pytest.mark.parametrize("failure, text", [
    (TransientError("Se cortó la conexión."), "Se cortó la conexión."), (ModelError("Sin saldo."), "Sin saldo."),
    (Reply("", (Call("abrir", "{}", "1"),)), "ninguna"), (Reply(FIRST, complete=False), "cortada"),
    (ValueError(HEARD), "La consulta falló.")])
@pytest.mark.parametrize("phase", [1, 2])
def test_un_fallo_del_proveedor_no_se_reintenta(bench, failure, text, phase):
    engine = bench.engine(*[FIRST, SECOND][:phase - 1], failure, SECOND, SECOND)
    result = bench.run(yes)
    assert isinstance(result, TrialError) and text in str(result) and HEARD not in str(result) and QUESTION not in str(result)
    assert engine.gate.sent == len(bench.provider.requests) == phase
    assert engine.gate.answered == phase - (not isinstance(failure, Reply))  # Una respuesta rechazada también se cobra.
    assert bench.opened == phase - 1 and not bench.played and "No salió nada" not in str(result)


def test_un_fallo_antes_de_enviar_lo_dice(bench):
    engine = bench.engine()
    engine.session.assistant.submit = Mock(side_effect=ModelError("Configura la clave."))
    assert str(bench.run()) == "Configura la clave. No salió nada." and engine.gate.sent == 0


def test_una_respuesta_lenta_se_abandona_y_no_se_usa(bench, monkeypatch):
    free = Event()
    engine = bench.engine(FIRST, lambda: free.wait(5) and SECOND)
    monkeypatch.setattr(lab, "THINK", .5)
    result = bench.run(yes)
    assert isinstance(result, TrialError) and "dejé de esperar" in str(result) and engine.gate.sent == 2
    free.set()
    limit = monotonic() + 5
    while engine.gate.answered < 2 and monotonic() < limit:
        sleep(.01)
    assert SECOND not in str(bench.said) and not bench.played and SECOND not in repr(bench.session.assistant.agent.turns)


# Cancelar

@pytest.mark.parametrize("when, sent, opened", [
    ("thinking", 0, 0), ("preparing", 1, 0), ("opening", 1, 0), ("playing", 1, 1), (obs.DETECTED, 1, 1), ("analysis", 1, 1),
    ("transcribing", 1, 1), ("review", 1, 1), ("approved", 1, 1), ("thinking 2", 1, 1), ("busy", 2, 1), ("preparing 2", 2, 1),
    ("speaking", 2, 1)])
def test_cancelar_en_cada_fase_es_definitivo(bench, when, sent, opened):
    cancel, count = Event(), {}
    engine = bench.engine(FIRST, lambda: (cancel.set() if when == "busy" else None, sleep(.3), SECOND)[-1])

    def on(value):
        name = value[2] if isinstance(value, tuple) else "review" if isinstance(value, Review) else value
        if isinstance(name, str):
            count[name] = count.get(name, 0) + 1
            if when in (name, f"{name} {count[name]}") and (" " not in when or count[name] == 2 or when == obs.DETECTED):
                cancel.set()

    def decide(review):
        yes(review)
        if when == "approved":
            cancel.set()
    result = bench.run(None if when == "review" else decide, cancel=cancel, on=on)
    assert isinstance(result, InterruptedError), result
    before = len(bench.notes), len(bench.played)
    sleep(.4)
    assert engine.gate.sent == sent and bench.opened == opened and (len(bench.notes), len(bench.played)) == before
    assert len(bench.played) == (when == "speaking") and not bench.allowed and engine.gate.approved is None
    if opened:
        assert bench.device.stop.is_set() and bench.seen.clean()
    if sent < 2:
        assert SECOND not in str(bench.said)


# La lectura de la respuesta nueva

def test_una_respuesta_nueva_que_no_se_lee_avisa_y_queda_en_pantalla(bench):
    bench.engine(FIRST, LONG)
    trial = bench.run(yes)
    assert trial.end == lab.ANSWERED and trial.screen == "longitud" and bench.rendered[-1] == ON_SCREEN
    assert bench.said[-1] == ("Alfred", LONG)


def test_sin_las_bocinas_elegidas_no_se_usan_otras(bench):
    engine = bench.engine()
    bench.where.side_effect = TrialError("Esa salida ya no aparece.")
    trial = bench.run(yes)
    assert trial.end == lab.ANSWERED and trial.screen == "fallo de la lectura" and trial.voiced is None and not bench.played
    assert ("Aviso", "Esa salida ya no aparece.") in bench.said and engine.gate.sent == 2


def test_la_segunda_lectura_usa_la_salida_elegida():
    sd, _ = fake([])
    with patch.dict(sys.modules, {"sounddevice": sd}), patch.object(lab, "reproducir") as play:
        lab.speaker(CHOSEN)("audio", 1, 2, 3)
        play.assert_called_once_with("audio", 1, 2, 3, device=1)
        sd.query_devices.return_value = [d for d in sd.query_devices.return_value if d["name"] != CHOSEN[1].name]
        with pytest.raises(TrialError):
            lab.speaker(CHOSEN)


def test_un_aviso_del_nucleo_se_muestra(bench):
    bench.engine(FIRST, "Ya he guardado tu noria. No hace falta nada más por hoy.")
    bench.run(yes)
    assert any(who == "Aviso" and "no se abrió, guardó ni cambió nada" in text for who, text in bench.said)


# Modo real, con un proveedor falso

def test_en_modo_real_la_pregunta_inicial_tambien_se_confirma(bench):
    engine = bench.engine(simulated=False)
    asked = []
    trial = bench.run(lambda r: (asked.append((r.text, r.question, engine.gate.sent)), yes(r)))
    assert trial.end == lab.ANSWERED and asked == [(QUESTION, True, 0), (HEARD, False, 1)]
    assert engine.gate.left == 0 and engine.short(QUESTION) == lab.SPENT
    assert str(bench.run(yes)) == lab.SPENT and len(bench.provider.requests) == 2 and not bench.opened


def test_en_modo_real_no_decidir_la_pregunta_no_envia(bench, monkeypatch):
    engine = bench.engine(simulated=False)
    monkeypatch.setattr(lab, "DECIDE", .1)
    assert "No envié nada" in str(bench.run()) and engine.gate.sent == 0 and not bench.opened


def test_repetir_la_lectura_no_gasta_otra_consulta(bench):
    engine = bench.engine(simulated=False)
    assert bench.run(lambda r: yes(r) if r.question else no(r)).end == lab.DISCARDED
    assert engine.gate.left == 1 and engine.short(QUESTION) == "" and engine.short("Otra pregunta") == lab.CHANGED
    assert str(bench.run(yes, question="Otra pregunta")) == lab.CHANGED and engine.gate.sent == 1
    bench.notes.clear()
    assert bench.run(yes).end == lab.ANSWERED and len(bench.provider.requests) == 2
    assert sum(isinstance(n, Review) for n in bench.notes) == 1  # Solo la interrupción.
    assert roles(bench.provider.requests[1]) == ["user", "app", "assistant", "app", "user"]


def test_una_redireccion_que_no_llego_a_salir_se_puede_repetir(bench):
    engine = bench.engine(simulated=False)
    send = bench.session.assistant.submit
    broken = Mock(side_effect=[ModelError("Configura la clave.")])
    decide = lambda r: (yes(r), None if r.question else setattr(bench.session.assistant, "submit", broken))
    assert "No salió nada" in str(bench.run(decide)) and engine.gate.left == 1 and engine.short(QUESTION) == ""
    bench.session.assistant.submit = send
    assert bench.run(yes).end == lab.ANSWERED and roles(bench.provider.requests[1]) == ["user", "app", "assistant", "app", "user"]
    assert engine.gate.sent == 2 and engine.short(QUESTION) == lab.SPENT


def test_la_pregunta_se_valida_antes_de_todo(bench):
    engine = bench.engine()
    for text in ("", "/salir", "Recuerda que la noria es azul"):
        assert isinstance(bench.run(question=text), TrialError)
    assert engine.gate.sent == 0 and not bench.opened


def test_la_configuracion_real_se_lee_solo_al_confirmar(monkeypatch):
    session = lab.SesionDirigida()
    assert isinstance(session.source, lab.LazyModel) and session.gate.left == 2
    prepare = Mock(side_effect=ModelError("Configura la clave."))
    monkeypatch.setattr(session.source, "prepare", prepare)
    with pytest.raises(ModelError, match="Configura"):
        session.send(QUESTION, Event(), Mock())
    prepare.assert_called_once_with(session.assistant.agent)
    assert session.gate.sent == 0 and session.gate.approved is None
    session.close()


def test_el_modo_real_pasa_por_la_misma_compuerta(monkeypatch):
    session, provider = lab.SesionDirigida(), Provider(FIRST)
    monkeypatch.setattr(session.source, "prepare", lambda agent: setattr(session.source, "client", provider))
    assert session.send(QUESTION, Event(), Mock()).answer == FIRST
    request, = provider.requests
    assert request.tools == [] and "no tienes ninguna herramienta" in request.instructions and session.gate.left == 1
    with pytest.raises(ModelError, match="No se envió"):
        session.gate.complete("", request.items, [], 9)
    assert len(provider.requests) == 1
    session.close()
    assert provider.closed


# El proveedor simulado

def test_el_proveedor_simulado_no_finge_entender():
    double = lab.Double(0)
    first = double.complete("", [Message("app", "hora"), Message("user", QUESTION)], [], 9).text
    assert first == lab.Double.FIXED and first.startswith("Respuesta de prueba") and QUESTION not in first
    parts, reason = spoken(first, codes=True)
    assert parts and not reason and 12 <= len(first) / 15 <= 24
    items = [Message("user", QUESTION), Message("app", f"Registro. {lab.INTERRUPTED}."), Message("assistant", first),
             Message("app", "hora"), Message("user", "Espera, ¿qué es eso?")]
    second = double.complete("", items, [], 9).text
    assert all(x in second for x in ("Respuesta de prueba", "No sé qué me dijiste", "dos mensajes", "mi respuesta anterior",
                                     "el aviso", "cuatro palabras"))
    assert spoken(second, codes=True)[0] and double.received[-1] == ("user", "Espera, ¿qué es eso?")
    assert "ningún aviso" in double.complete("", [items[0], *items[2:]], [], 9).text
    assert "ninguna respuesta" in double.complete("", [items[0], items[1], items[4]], [], 9).text


def test_la_simulacion_muestra_lo_que_recibio_el_proveedor(bench):
    bench.engine()
    double = bench.session.source = bench.session.gate.inner = lab.Double(0)
    bench.length = 3.
    trial = bench.run(yes)
    assert trial.end == lab.ANSWERED and len(double.received) == 5
    who, text = next(s for s in bench.said if "recibió" in s[0])
    assert "simulado" in who and f"5 · Tú: {HEARD}" in text and f"1 · Tú: {QUESTION}" in text and "2 · Aplicación: " in text


def test_cargar_no_lee_claves_ni_consulta(monkeypatch):
    voice = frase.Voice({}, RATE, None, {}, object())
    monkeypatch.setattr(lab.frase, "load", lambda cancel: (voice, ([], [])))
    monkeypatch.setattr(lab, "motor", lambda: SimpleNamespace(hz=RATE))
    with patch("alfred.config.load_settings") as settings:
        fake_engine, ports = lab.load(Event())
        assert fake_engine.simulated and isinstance(fake_engine.session.source, lab.Double) and ports == ([], [])
        real, _ = lab.load(Event(), simulated=False)
        assert not real.simulated and isinstance(real.session.source, lab.LazyModel) and real.gate.left == lab.SENDS == 2
        settings.assert_not_called()
    fake_engine.session.close(), real.session.close()


# Privacidad y estructura

def test_nada_de_lo_dicho_queda_en_resultados_resumen_ni_registros(bench, caplog):
    caplog.set_level(logging.DEBUG)
    engine = bench.engine(FIRST, SECOND, FIRST, FIRST, ModelError("Sin saldo."))
    trials = [bench.run(yes), bench.run(no, step=3), bench.run(yes)]
    text = repr(trials[:2]) + str(trials[2]) + caplog.text + lab.summary(
        [*READY, *trials[:2]], engine, lab.STEPS, None, [(4, str(trials[2]))])
    for secret in ("noria", "freno", QUESTION, HEARD, FIRST, SECOND):
        assert secret not in text


def test_la_practica_no_conoce_la_ventana_ni_herramientas():
    tree = ast.parse(Path(lab.__file__).read_text(encoding="utf-8"))
    names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any(n in ("tkinter", "alfred.tools") or "practica" in n for n in names)
    session = lab.SesionDirigida(Provider())
    assert session.tools == () and not session.offers and set(session.assistant.agent.tools) == set()
    assert (lab.THINK, lab.DECIDE, lab.SENDS) == (60, 120, 2)


# Resumen

def trial(end, **more):
    cut = frase.Take(1., 11., {}, obs.Heard(5., ready=5.02, emitted=5.03, began=1.4, frames=300, expected=300,
                                            lag=(.002, .04, .004), queue=2), base.parada.Stop(5.04, .012, 3., .09), None, None,
                     frase.Phrase(2.4, .8, .62, frase.PAUSED, None, spent=1.8))
    quiet = replace(cut, heard=obs.Heard(None, began=1.4, frames=300, expected=300, lag=(.002, .04, .004), queue=2), stop=None,
                    phrase=None)
    return lab.Trial(end, None if end == lab.UNSPOKEN else quiet if end in (lab.SILENT, lab.DEAF) else cut, **more)


def test_el_resumen_distingue_modo_cortes_decisiones_y_tiempos():
    engine = SimpleNamespace(tally=lab.Counter({lab.CUTS: 2, lab.HEARD: 2, lab.SENT: 1, lab.DROPPED: 1}), odd=[],
                             gate=SimpleNamespace(sent=4, answered=4))
    done = [trial(lab.ANSWERED, edited=True, decided=4.2, thought=1.1, voiced=2.3), trial(lab.DISCARDED, decided=3.), trial(lab.SILENT)]
    text = lab.summary([*READY, *done], engine, lab.STEPS)
    for part in ("Modo: SIMULACIÓN", "3 · Interrumpir y confirmar · corte · confirmada y respondida", "corregiste el texto", "tu decisión 4.2",
                 "IA 1.1", "de confirmar a la voz de Serena 2.3", "cortes 2 · detecciones sin corte 0 · sin que hablaras 0",
                 "Textos mostrados 2 · confirmados 1 · descartados 1 · caducados 0", "5 · Sin hablar · nadie interrumpió",
                 "Interrupciones pedidas 2: cortaron la lectura 2, el texto acabó como se pidió en 2. Falsos cortes 0",
                 "Peticiones al proveedor simulado 4, respondidas 4. Herramientas disponibles 0", "3 de 3 ensayos salieron",
                 "no latencia"):
        assert part in text, part
    assert "Detecciones sin que hablaras" not in text and "OpenAI" not in text
    late = replace(done[1].take, stop=replace(done[1].take.stop, given=11.))
    engine.odd = [(4, replace(done[1].take, level=obs.Level(-6., .2, 3., -5.5, .3))), (4, late)]
    done[2] = trial(lab.DISCARDED, alone=True)
    text = lab.summary([*READY, *done], engine, lab.STEPS, None, [(3, "Sin saldo.")], [(2, "x")], unclosed=True, hung=True)
    assert "2 de 3 ensayos" in text and "En el 5, a 4.00 s de la voz de Serena. Nivel" in text and "no explican la causa" in text
    assert "de Serena, sin corte" in text
    assert "dijiste que no habías hablado" in text and "Falló el 4: Sin saldo." in text and "no confirmó el cierre" in text
    real = lab.summary([*READY, trial(lab.ANSWERED)], engine, lab.REAL_STEPS)
    assert "Modo: REAL" in real and "Peticiones a OpenAI 4" in real and "1 de 1 ensayo salió" in real
    assert "Prueba incompleta, 2 de 5 pasos" in lab.summary(READY, engine, lab.STEPS)


def test_cada_consigna_se_cumple_solo_con_su_final():
    ends = {name: {e for e in (lab.ANSWERED, lab.DISCARDED, lab.EXPIRED, lab.REFUSED, lab.SILENT, lab.DEAF, lab.UNSPOKEN)
                   if lab.met(name, trial(e))} for name in (CONFIRM, DISCARD, CONTROL, lab.REAL)}
    assert ends == {CONFIRM: {lab.ANSWERED}, DISCARD: {lab.DISCARDED}, CONTROL: {lab.SILENT}, lab.REAL: {lab.ANSWERED}}
