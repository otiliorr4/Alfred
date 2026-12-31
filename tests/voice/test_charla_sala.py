"""La 18B.4 con sus dos capturas de verdad y equipo, sala, Silero, Small y Serena simulados. Nada abre audio real, red ni claves."""
from collections import Counter
import sys
from threading import Event, Thread
from time import sleep
import traceback
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("av")
from alfred.voice import charla as lab, eco, escucha, frase, observacion as obs, redireccion
from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.charla import CALLED, CHAT, CUT_IN, FOLLOWED, Cue, Review, Said
from alfred.voice.cortes import TrialError
from .test_charla import A1, A2, A3, ONE, STEP, THREE, TWO, talked
from .test_cortes import CHOSEN, USB
from .test_eco import fake
from .test_frase import Device, clips, prepared, seen, words  # noqa: F401
from .test_intervencion import RATE, serena, typing
from .test_redireccion import READY, Provider, no, yes

SIZE = RATE // 50


def sound(*parts):
    """Lo que capta una escucha breve: segundos de silencio, o (segundos, nivel) de voz."""
    return np.concatenate([np.zeros(round(p * RATE)) if isinstance(p, float) else words(p[0], RATE, p[1]) for p in parts])


NAME = sound(1.6, (.6, -32), 1.3)
ASKED = sound(1., (1.8, -32), 1.3)
SILENT = sound(16.)


class World:
    """Un equipo que falla si se abren dos flujos a la vez. mics es lo que oye cada escucha breve, en orden.

    talks son los segundos de voz de Serena en que alguien habla en cada lectura con el micrófono abierto, o None."""
    def __init__(self, clips, seen, prepared, monkeypatch, texts, mics, talks=(), *, simulated=True, seconds=2., typed=()):
        self.seen, self.texts, self.mics, self.talks, self.seconds = seen, list(texts), list(mics), list(talks), seconds
        self.typed, self.prepared = typed, prepared
        self.open, self.log, self.notes, self.devices, self.queues, self.sounded = 0, [], [], [], [], []
        self.refuses, self.stubborn = None, "breve"  # Qué apertura de esa clase no confirma su cierre.
        self.sd, _ = fake([], RATE)
        self.plugged = self.sd.query_devices.return_value
        self.sd.query_devices.side_effect = lambda device=None: self.plugged if device is None else self.plugged[device]
        self.sd.Stream.side_effect = self.duplex
        self.sd.InputStream.side_effect = self.input
        self.sd.OutputStream.side_effect = self.output
        inner = lab.Charla._run

        def watched(talk):
            try:
                return inner(talk)
            except (TrialError, CaptureError, CaptureCancelled, InterruptedError):
                raise
            except Exception:
                traceback.print_exc()  # El motor no da detalles. Aquí ningún doble debería provocarlo.
                raise
        monkeypatch.setattr(lab.Charla, "_run", watched)
        monkeypatch.setattr(redireccion, "DECIDE", 1.)  # Una revisión que la prueba no espera no la detiene.
        real = escucha.Queue
        monkeypatch.setattr(escucha, "Queue", lambda **o: self.queues.append(real(**o)) or self.queues[-1])
        self.provider = Provider(A1, A2, A3)
        self.session = lab.SesionHilo(self.provider, 60 if simulated else lab.SENDS)
        self.rendered = []
        small = SimpleNamespace(transcribe=self.transcribe)
        reader = lab.Reader(SimpleNamespace(hz=RATE, render=self.render), small, serena(3, .7))
        self.engine = lab.Engine(frase.Voice(**clips, small=small), reader, self.session, simulated)

    def render(self, phrase, rng, *, cancel=None):
        self.rendered.append(phrase)
        return serena(40 + len(self.rendered), 6.)

    def transcribe(self, audio, **options):
        assert not self.open  # Nunca se transcribe con el micrófono abierto.
        self.log.append("small")
        self.lengths = getattr(self, "lengths", []) + [len(audio) / 16000]
        return iter([SimpleNamespace(text=self.texts.pop(0), no_speech_prob=.1, avg_logprob=-.2)]), None

    def enter(self, kind):
        assert not self.open, f"{kind} con otro flujo abierto"
        self.open += 1
        self.log.append(kind)

    def leave(self, kind):
        self.open -= 1
        if self.refuses == self.log.count(kind) and kind == self.stubborn:
            raise self.sd.PortAudioError("no cierra")

    def duplex(self, **options):
        assert options["device"] == (2, 1)
        self.enter("lectura")
        at = self.talks.pop(0) if self.talks else None
        begin, talk = round((eco.PRE + (at or 0)) * 50), words(self.seconds, RATE)

        def extra(now):
            block = np.zeros(SIZE)
            if at is not None and now >= begin:
                part = talk[(now - begin) * SIZE:][:SIZE]
                block[:len(part)] += part
            return block + (typing(SIZE, seed=now) if self.typed and now >= self.typed[0] * 50 else 0)

        d = Device(self.seen, RATE, extra=extra)
        stream, d.sd = d.sd.Stream.return_value, self.sd
        self.devices.append(d)
        close = stream.close.side_effect

        def shut(*args, **kwargs):
            try:
                return close(*args, **kwargs)
            finally:
                if self.log[-1] == "lectura" and self.open:
                    self.leave("lectura")
        stream.close.side_effect = shut
        return stream

    def input(self, **options):
        assert options["device"] == 2 and options["blocksize"] == SIZE
        self.enter("breve")
        audio, stop, q = self.mics.pop(0), Event(), self.queues[-1]

        def feed():
            rng = np.random.default_rng(5)
            for i in range(0, len(audio) - SIZE + 1, SIZE):
                while q.qsize() > 30 and not stop.is_set():
                    sleep(.0005)
                if stop.is_set():
                    return
                block = (audio[i:i + SIZE] + rng.normal(size=SIZE) * .0005).astype("float32")
                try:
                    options["callback"](block[:, None], SIZE, None, False)
                except (self.sd.CallbackStop, self.sd.CallbackAbort):
                    return
        thread = Thread(target=feed, daemon=True)

        def shut(**kwargs):
            stop.set(), thread.join()
            self.leave("breve")
        return Mock(start=thread.start, close=shut)

    def output(self, **options):
        assert options["device"] == 1
        self.enter("salida")
        size, heard = 441, []

        def start():
            try:
                while True:
                    out = np.ones((size, options["channels"]), "float32")
                    heard.append(out)
                    options["callback"](out, size, None, None)
            except (self.sd.CallbackStop, self.sd.CallbackAbort):
                options["finished_callback"]()
            self.sounded.append(sum(map(len, heard)) / options["samplerate"])
        return Mock(start=start, close=lambda **_: self.leave("salida"))

    def run(self, decide=None, *, on=None, follow=True):
        self.cancel = Event()

        def notify(value):
            self.notes.append(value)
            if on:
                on(value)
            if isinstance(value, Review):
                assert not self.open
                if decide:
                    decide(value)
        with patch.dict(sys.modules, {"sounddevice": self.sd}):
            try:
                return self.engine.talk(STEP, follow, Event(), CHOSEN, self.prepared(RATE), obs.Marks(), self.cancel, notify)
            except (TrialError, InterruptedError) as exc:
                return exc
            finally:
                assert not self.open and not any(isinstance(n, Cue) and n.kind == "level" and self.open for n in self.notes)

    @property
    def said(self):
        return [(n.who, n.text) for n in self.notes if isinstance(n, Said)]


@pytest.fixture
def world(clips, seen, prepared, monkeypatch):
    return lambda *args, **options: World(clips, seen, prepared, monkeypatch, *args, **options)


def test_la_conversacion_completa_abre_un_flujo_cada_vez(world):
    w = world(["Alfred", ONE, TWO, THREE], [NAME, ASKED, ASKED], [3., None])
    talk = w.run(yes)
    assert [(s.origin, s.end) for s in talk.steps] == [(CALLED, lab.ANSWERED), (CUT_IN, lab.ANSWERED), (FOLLOWED, lab.ANSWERED)]
    assert w.log == ["breve", "small", "salida", "breve", "small", "lectura", "small", "lectura", "breve", "small", "salida"]
    assert talk.steps[0].take.cut and talk.steps[1].take.phrase is None and talk.steps[2].take is None and lab.met(CHAT, talk)
    assert [t for r, t in talked(w.provider.requests[2]) if r != "app"] == [ONE, A1, TWO, A2, THREE]
    # La lectura se cerró y se confirmó antes de abrir el seguimiento.
    names = [n if isinstance(n, str) else n.kind for n in w.notes if isinstance(n, (str, Cue))]
    last = len(names) - 1 - names[::-1].index("analysis")
    assert names.index("seguimiento") > last and names[last + 1] == "opening" and w.engine.tally[lab.CLOSED] == 5
    assert .9 < talk.steps[2].begin < 1.1 and talk.steps[0].voiced > 0 and w.seen.clean() and not w.engine.tally[lab.UNCLOSED]
    assert w.sounded[-1] > 5 and "atraso" in lab.summary([*READY, talk], w.engine, lab.STEPS)


def test_el_orden_inverso_y_la_voz_cortada_no_vuelve(world):
    w = world(["Alfred", ONE, TWO, THREE], [NAME, ASKED, ASKED], [None, 3.])
    talk = w.run(yes)
    assert [s.origin for s in talk.steps] == [CALLED, FOLLOWED, CUT_IN] and lab.met(CHAT, talk)
    given = round(talk.steps[1].take.stop.given * RATE)
    assert np.abs(w.devices[1].out[:given]).max() > .01 and not w.devices[1].out[given:].any()
    assert len(w.rendered) == 3 and len(w.sounded) == 2  # El saludo y la última respuesta.


def test_en_silencio_se_cierra_sola(world):
    w = world(["Alfred", ONE], [NAME, ASKED, SILENT])
    talk = w.run()
    assert talk.end == lab.SILENCE and w.log[-2:] == ["lectura", "breve"] and len(w.provider.requests) == 1
    left = [n.value for n in w.notes if isinstance(n, Cue) and n.kind == "window"]
    assert left[0] > 5.5 and left[-1] < .3 and lab.met(lab.CONTROL, talk)


# La frontera entre la lectura y el seguimiento

@pytest.mark.parametrize("at", [6.1, 6.3, 6.6])
def test_una_frase_a_caballo_no_se_envia_a_medias(world, at):
    """Empieza cuando la lectura ya no decide y sigue al abrirse el seguimiento. Falta su principio."""
    w = world(["Alfred", ONE, "medio freno"], [NAME, ASKED, sound((1.2, -32), 1.5)], [at], seconds=3.)
    talk = w.run()
    assert talk.end == lab.EARLY and w.texts == ["medio freno"] and len(w.provider.requests) == 1 and ("Aviso", lab.TOO_SOON) in w.said
    assert talk.steps[0].take.phrase is None and w.log.count("breve") == 3


def test_una_frase_detectada_justo_al_final_se_procesa_una_vez(world):
    w = world(["Alfred", ONE, TWO], [NAME, ASKED, SILENT], [5.4])
    talk = w.run(yes)
    assert [s.origin for s in talk.steps] == [CALLED, CUT_IN] and w.log.count("small") == 3 and len(w.provider.requests) == 2
    assert [t for r, t in talked(w.provider.requests[1]) if r == "user"] == [ONE, TWO]


@pytest.mark.parametrize("tail, end", [((.1, -40), lab.SILENCE), ((.5, -40), lab.EARLY)])
def test_la_cola_de_la_sala_no_es_una_pregunta(world, tail, end):
    w = world(["Alfred", ONE], [NAME, ASKED, sound(tail, 16.)])
    assert w.run().end == end and len(w.provider.requests) == 1 and not w.texts


def test_teclear_no_interrumpe_ni_sigue(world):
    keys = np.concatenate([typing(SIZE, seed=i) for i in range(800)])
    w = world(["Alfred", ONE], [NAME, ASKED, keys * .3], typed=(3.,))
    talk = w.run()
    assert talk.end == lab.UNFINISHED and talk.steps[0].take.phrase is None and len(w.provider.requests) == 1
    assert w.log[-1] == "breve" and not lab.met(lab.CONTROL, talk)  # Un ruido sin final no es silencio, y no se escucha otra vez.


def test_descartar_no_vuelve_a_escuchar(world):
    w = world(["Alfred", ONE, TWO], [NAME, ASKED], [3.])
    talk = w.run(no)
    assert talk.end == lab.DISCARDED and w.log[-2:] == ["lectura", "small"] and len(w.provider.requests) == 1


# Fallos del equipo

def test_perder_el_usb_antes_del_seguimiento_no_abre_otro(world):
    w = world(["Alfred", ONE], [NAME, ASKED])

    def unplug(value):
        if value == "analysis":
            w.plugged = [d for d in w.plugged if d["name"] != USB]
    talk = w.run(on=unplug)
    assert talk.end == lab.FAILED and "No se usó otro equipo" in talk.why and w.log[-1] == "lectura" and w.sd.InputStream.call_count == 2


@pytest.mark.parametrize("which", [1, 2, 3])
def test_un_cierre_que_falla_detiene_la_conversacion(world, which):
    w = world(["Alfred", ONE, THREE], [NAME, ASKED, ASKED])
    w.refuses = which
    result = w.run()
    assert "unclosed" in w.notes and w.log.count("breve") == which and w.log[-1] == "breve" and w.engine.tally[lab.UNCLOSED] == 1
    assert "confirmar el cierre" in (result.why if which == 3 else str(result)) and len(w.provider.requests) == (which == 3)


@pytest.mark.parametrize("at", [None, 3.])
def test_una_lectura_que_no_cierra_impide_seguir(world, at):
    """Con o sin interrupción. La captura descarta la toma y aquí no se abre nada más."""
    w = world(["Alfred", ONE, TWO], [NAME, ASKED, ASKED], [at])
    w.refuses, w.stubborn = 1, "lectura"
    talk = w.run(yes)
    assert "unclosed" in w.notes and w.log[-1] == "lectura" and w.log.count("breve") == 2 and len(w.provider.requests) == 1
    assert talk.end == (lab.FAILED if at is None else lab.REFUSED) and (w.engine.tally[lab.CLOSED], w.engine.tally[lab.UNCLOSED]) == (2, 1)


@pytest.mark.parametrize("when", ["nombre", "pregunta", "playing", obs.DETECTED, "seguimiento"])
def test_cancelar_cierra_lo_que_haya_abierto(world, when):
    w = world(["Alfred", ONE, TWO, THREE], [NAME, ASKED, ASKED], [None if when == "seguimiento" else 3.])

    def on(value):
        if when in (value, getattr(value, "kind", None), value[2] if isinstance(value, tuple) else None):
            w.cancel.set()
    result = w.run(yes, on=on)
    count = Counter(w.log)
    sleep(.1)
    assert isinstance(result, InterruptedError) and Counter(w.log) == count and w.engine.gate.approved is None
    assert w.engine.tally[lab.CLOSED] == count["breve"] + count["lectura"] and not w.engine.tally[lab.UNCLOSED]
