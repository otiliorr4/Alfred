"""Práctica 18B.2 con equipo, sala, Silero y Small simulados. Ninguna prueba abre el audio real ni carga modelos."""
import ast
from dataclasses import replace
import gc
from pathlib import Path
import sys
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("av")
from alfred.voice import eco, frase, incremental as inc, intervencion as lab, observacion as obs, parada
from alfred.voice.capture import CaptureError
from alfred.voice.frase import CUT, DENIAL, DOUBT, END, FIRST, GOOD, LEAK, SENSE, SHORT
from alfred.voice.intervencion import ALONE, KEYS, MIXED, SOFT, SPEAK, TYPE, VOICE
from alfred.voice.interrupcion import BACKGROUND
from . import test_parada as base
from .test_cortes import CHOSEN
from .test_eco import fake
from .test_intervencion import PERSON, RATE, serena, typing
from .test_practica18a4 import Vad

STEP = {s: frase.STEPS.index(s) for s in frase.STEPS}
RATES = 44100, 48000
SECRET = "zanahoria violeta"
RATE_VAD = 16000
Cut, Listener = frase.Cut, frase.Listener


class Small:
    """Guarda una copia de lo que recibe. before se ejecuta mientras transcribe."""
    def __init__(self, text=SECRET, sure=True, before=None, more=()):
        self.text, self.sure, self.before, self.heard, self.options = text, sure, before, [], []
        self.more = more  # Seguridad de otros tramos.

    def transcribe(self, audio, **options):
        self.heard.append(audio.copy()), self.options.append(options)
        self.audio = audio
        if self.before:
            self.before()
        return iter([SimpleNamespace(text=self.text, no_speech_prob=.1 if sure else .9, avg_logprob=-.2)
                     for sure in (self.sure, *self.more)]), None


@pytest.fixture(scope="module")
def clips():
    made = {n: serena(20 + i) for i, n in enumerate(lab.PHRASES)}
    return dict(clips=made, hz=RATE, vad=Vad(), starts={n: eco._spoken(eco._high(c))[0] / RATE for n, c in made.items()})


@pytest.fixture
def voices(clips):
    return frase.Voice(**clips, small=Small())


@pytest.fixture(scope="module")
def prepared(clips):
    done = {}

    def at(rate):
        if rate not in done:
            sd, _ = fake([130, 118], rate, gain=.2)
            quiet = frase.Voice(**clips)
            first, text = run(sd, quiet, 0)
            done[rate] = first, run(sd, quiet, 1, (first,))[0]
            assert text is None
        return done[rate]
    return at


@pytest.fixture
def seen(monkeypatch):
    kept = SimpleNamespace(cuts=[], lines=[], detectors=[], stuck=Event())

    def spy(owner, name, store):
        real = getattr(owner, name)

        def make(*args, **options):
            store.append(real(*args, **options))
            if name == "Listener":
                watch(store[-1], options)
            return store[-1]
        monkeypatch.setattr(owner, name, make)

    def watch(detector, options):
        detector.options, detector.done, detector.sent = options, 0, []

        def feed(mic, out):
            found = type(detector).feed(detector, mic, out)
            detector.sent.append(out.copy())
            detector.done += 1
            return found
        detector.feed = feed

    spy(frase, "Cut", kept.cuts), spy(obs, "Line", kept.lines), spy(frase, "Listener", kept.detectors)
    kept.clean = lambda: bool(kept.lines) and not any(x.blocks.any() for x in kept.lines) and all(
        d.status is None and not any(x.any() for x in (d.kept, d.mic.data, d.played.data, d.window, d.silero.input))
        for d in kept.detectors)
    return kept


class Device(base.Device):
    """El equipo de la 18B.1, que aquí sigue llamando después del corte y espera a que alguien lo cierre."""
    CALLS = 900

    def follow(self, now):
        limit = monotonic() + 5
        while self.seen.detectors and monotonic() < limit and not self.stop.is_set():
            d, cut = self.seen.detectors[-1], self.seen.cuts[-1]
            if self.seen.stuck.is_set():  # El equipo no espera a un detector atascado.
                break
            if cut.wake.is_set():
                self.stop.wait(5)
            if self.seen.lines[-1].fault or d.failed or d.status == inc.FINISHED and not d.combined or d.done >= now - 1:
                break
            sleep(.0002)


def run(sd, voices, step, prepared=(), marks=None, cancel=None, notify=None):
    with patch.dict(sys.modules, {"sounddevice": sd}):
        return frase.measure(voices, step, CHOSEN, prepared, marks or obs.Marks(), cancel or Event(), notify or Mock())


def words(seconds, rate, level=-32):
    """Una voz con marcas: cada 50 ms cambia de intensidad, siempre distinta. Ningún trozo se confunde con otro."""
    t = np.arange(round(seconds * rate)) / rate
    marks = np.random.default_rng(4).uniform(.5, 1.5, int(seconds * 20) + 2)
    return sum(np.sin(2 * np.pi * PERSON * k * t) / k for k in (1, 2, 3)) * np.interp(t * 20, np.arange(len(marks)), marks) * \
        10 ** (level / 20)


def acting(voices, step, marks, rate, *, seconds=2., wait=20, at=None, late=0, answers=True, then=None, pause=None):
    """La pantalla y la persona. at es una voz a esos segundos de Serena, sin esperar a la señal."""
    size, onset, name = rate // 50, eco.PRE + voices.starts[frase.phrase(step)], frase.STEPS[step]
    due = {c: round((onset + t) * 50) for c, t in frase.signals(name).items()}
    talk = words(seconds, rate, -44 if name == SOFT else -32)
    if pause:
        talk[round(pause[0] * rate):round(pause[1] * rate)] = 0
    begin = round((onset + at) * 50) if at is not None else due[SPEAK] + wait if SPEAK in due and answers else None

    def extra(now):
        block = np.zeros(size)
        for cue, when in due.items():
            if now == when + 1 + late:
                marks.show(cue)
            if cue == TYPE and now >= when + 20:
                block += typing(size, seed=now)
        if begin is not None and begin <= now:
            part = talk[(now - begin) * size:][:size]
            block[:len(part)] += part
        if then:
            then(now)
        return block
    extra.begin, extra.words = begin and begin - 1, talk  # La llamada now capta el bloque now - 1.
    return extra


def talk(voices, prepared, seen, scenario, *, rate=RATE, notify=None, cancel=None, device=None, **how):
    """Una toma. Devuelve (toma o fallo, texto, equipo)."""
    step, marks = STEP[scenario], obs.Marks()
    d = Device(seen, rate, extra=acting(voices, step, marks, rate, **how), **(device or {}))
    try:
        return *run(d.sd, voices, step, prepared(rate), marks, cancel, notify), d
    except (lab.TrialError, InterruptedError) as exc:
        return exc, None, d


def played(voices, step, d):
    with patch.dict(sys.modules, {"sounddevice": d.sd}):
        return eco.located(d.sd, voices.clips[frase.phrase(step)], RATE, CHOSEN)[0]


def whole(voices, step, d):
    return np.array_equal(d.out[:, 0], played(voices, step, d))


def expected(d, rate, begin, seconds):
    """La voz sola, con la misma conversión y el mismo filtro, desde su primer bloque."""
    x = np.zeros(round((begin / 50 + seconds + 2) * rate))
    x[begin * (rate // 50):][:len(d.extra.words)] = d.extra.words
    return eco._high(np.array(eco._resample(x.astype("float32"), rate), dtype=float))


# Protocolo

def test_diez_tomas_con_dos_controles_cuatro_frases_y_dos_exploratorias(voices):
    assert len(frase.STEPS) == 10 and (frase.HITS, frase.CLEANS) == (4, 2)
    assert sorted(frase.MAIN) == sorted([ALONE, KEYS, VOICE, SOFT, DENIAL, MIXED]) and frase.STEPS[8:] == (obs.START, SHORT)
    assert frase.signals(DENIAL) == frase.signals(SHORT) == {SPEAK: 4.} and frase.signals(obs.START) == {SPEAK: 0.}
    assert frase.signals(MIXED) == {TYPE: 2., SPEAK: 4.} and frase.signals(ALONE) == {}
    assert .6 <= frase.HISTORY <= 1 and frase.PAUSE == 1 and frase.AFTER == 6 and frase.ALIGN == .3


# La frase completa

@pytest.mark.parametrize("rate", RATES)
@pytest.mark.parametrize("scenario", [VOICE, SOFT, DENIAL])
def test_small_recibe_la_voz_entera_sin_huecos_ni_repeticiones(voices, prepared, seen, rate, scenario):
    take, text, d = talk(voices, prepared, seen, scenario, rate=rate)
    assert text == SECRET and frase.valid(take) and take.cut and frase.stage(STEP[scenario], take, GOOD) == 4
    heard, begin = voices.small.heard[0], d.extra.begin
    detector = seen.detectors[0]
    start = detector.cursor - detector.count  # Muestra de la toma donde empieza lo conservado.
    assert start / RATE < begin / 50 - .3 and (start + len(heard)) / RATE > begin / 50 + 2.2
    wanted = expected(d, rate, begin, 2)[start:start + len(heard)]
    # Muestra a muestra: antes, durante y después de la decisión. Un solo hueco o desfase daría un error de 0 dB.
    a, b = begin * 320 - start, begin * 320 - start + 2 * RATE
    middle = detector.decided - start
    assert a < middle < b
    for first in range(a, b - 1600, 800):
        piece, real = heard[first:first + 1600], wanted[first:first + 1600]
        assert eco._level(piece - real) < eco._level(real) - 8, (first - a) / RATE
    after = slice(middle + 4800, b)  # Con la cola de Serena ya apagada, la voz llega limpia.
    assert eco._level(heard[after] - wanted[after]) < eco._level(wanted[after]) - 20


@pytest.mark.parametrize("rate", RATES)
def test_tras_el_corte_se_entrega_silencio_y_el_flujo_sigue(voices, prepared, seen, rate):
    phases = []
    take, _, d = talk(voices, prepared, seen, VOICE, rate=rate, notify=phases.append)
    given, sent = round(take.stop.given * rate), played(voices, STEP[VOICE], d)
    assert np.array_equal(d.out[:given, 0], sent[:given]) and not d.out[given:].any() and np.abs(sent[given:]).max() > .01
    assert given <= (round(take.heard.ready * 50) + 1) * d.size and len(d.out) > given + 2 * rate
    # Una sola apertura y un cierre, con la frase terminada.
    assert d.sd.Stream.call_count == 1 and d.sd.Stream.return_value.close.call_args_list == [call(ignore_errors=False)]
    order = [p if isinstance(p, str) else p[2] for p in phases]
    assert order.index(obs.DETECTED) < order.index("analysis") < order.index("transcribing") and seen.clean()


@pytest.mark.parametrize("rate", RATES)
def test_la_resta_usa_lo_que_de_verdad_se_entrego(voices, prepared, seen, rate):
    _, _, d = talk(voices, prepared, seen, VOICE, rate=rate)
    used = np.concatenate(seen.detectors[0].sent)
    assert np.array_equal(used, d.out[:len(used), 0]) and not used[-rate:].any()


@pytest.mark.parametrize("queue", [1, 5, 12])
def test_la_cola_que_aun_suena_no_rompe_la_captura(voices, prepared, seen, queue):
    """El eco llega con la cola del equipo y el aire. El corte no la descarta y la resta sigue cubriéndola."""
    take, text, d = talk(voices, prepared, seen, VOICE, device={"queue": queue, "delay": 70 + 20 * queue})
    assert text == SECRET and take.stop.latency == pytest.approx(queue / 50) and take.phrase.before >= .75
    detector, heard = seen.detectors[0], voices.small.heard[0]
    tail = heard[detector.decided - detector.cursor + detector.count:][:4000]
    assert np.isfinite(tail).all() and eco._level(tail) < -25


def test_una_referencia_que_no_sono_meteria_a_serena(voices, prepared, seen, monkeypatch):
    """Lo que evita Follower.sent. Sin él, la frase no acaba al callar la persona."""
    good, _, _ = talk(voices, prepared, seen, VOICE)
    monkeypatch.setattr(frase.Follower, "sent", obs.Route.sent)
    # Serena seguiría en la referencia y no en el micrófono.
    bad, _, _ = talk(voices, prepared, seen, VOICE)
    assert good.phrase.ended == frase.PAUSED
    assert isinstance(bad, lab.TrialError) or bad.heard.problem or bad.phrase.seconds > good.phrase.seconds + .3


def test_una_pausa_corta_no_parte_la_frase(voices, prepared, seen):
    take, text, _ = talk(voices, prepared, seen, VOICE, seconds=2.6, pause=(1., 1.8))
    assert text and take.phrase.ended == frase.PAUSED and take.phrase.seconds > 3.2


def test_una_voz_muy_corta_se_conserva_entera(voices, prepared, seen):
    take, text, d = talk(voices, prepared, seen, SHORT, seconds=.3)
    assert text and take.phrase.before + .02 >= .7 and take.phrase.seconds >= .3 + frase.POST
    assert take.phrase.margin == pytest.approx(.6, abs=.15) and frase.outcome(9, take) == lab.HIT


def test_hablar_mientras_se_alinea_recupera_el_inicio(voices, prepared, seen):
    """La voz empieza antes de que el detector pueda escuchar. Si alinea, lo anterior se recupera ya sin eco."""
    take, text, d = talk(voices, prepared, seen, obs.START, at=.44)
    detector = seen.detectors[0]
    assert text, take
    assert d.extra.begin / 50 < take.heard.began and take.phrase.margin is None
    start = detector.cursor - detector.count
    assert start / RATE < d.extra.begin / 50
    a, heard = d.extra.begin * 320 - start, voices.small.heard[0]
    wanted = expected(d, RATE, d.extra.begin, 2)[start:start + len(heard)]
    assert eco._level(heard[a:a + 3200] - wanted[a:a + 3200]) < eco._level(wanted[a:a + 3200]) - 6
    # Antes de la voz ya sonaba Serena. En lo recuperado tampoco debe estar.
    assert eco._level(heard[a - 4000:a]) < eco._level(heard[a:a + 3200]) - 20


def test_el_historial_no_crece_antes_de_decidir(voices, prepared, seen):
    sizes, keep = [], Listener._keep

    def spy(self, x):
        keep(self, x)
        sizes.append((self.decided is None, self.count))
    with patch.object(Listener, "_keep", spy):
        talk(voices, prepared, seen, VOICE)
    assert max(n for early, n in sizes if early) == round(frase.HISTORY * RATE)
    assert np.diff([n for early, n in sizes if not early]).tolist() == [320] * (sum(not e for e, _ in sizes) - 1)


# Final de la escucha

@pytest.mark.parametrize("scenario", [ALONE, KEYS])
@pytest.mark.parametrize("rate", RATES)
def test_sin_voz_serena_termina_y_no_se_transcribe(voices, prepared, seen, scenario, rate):
    take, text, d = talk(voices, prepared, seen, scenario, rate=rate)
    assert text is None and take.phrase is None and take.stop is None and frase.outcome(STEP[scenario], take) == lab.CLEAN
    assert whole(voices, STEP[scenario], d) and not voices.small.heard and seen.clean() and frase.asked(take) == (CUT,)


def test_el_tecleo_que_sigue_no_alarga_la_frase(voices, prepared, seen):
    take, text, _ = talk(voices, prepared, seen, MIXED)
    assert text and take.phrase.ended == frase.PAUSED and take.phrase.seconds < 3.3


def test_seis_segundos_como_maximo_y_sin_transcribir(voices, prepared, seen):
    take, text, d = talk(voices, prepared, seen, VOICE, seconds=9.)
    assert text is None and take.phrase.refusal == take.phrase.ended == frase.LIMIT and not voices.small.heard
    detector = seen.detectors[0]
    assert (detector.cursor - detector.decided) / RATE == pytest.approx(6, abs=.03) and frase.stage(3, take, GOOD) == 1
    assert len(d.out) / RATE < take.heard.at + 6.3 and seen.clean() and "límite" in frase._phrase(take)


def test_la_frase_sigue_aunque_a_serena_le_quedara_poco(voices, prepared, seen):
    """Lo que duraba la frase de Serena ya no limita ni la captura ni la comprobación de la señal."""
    take, text, d = talk(voices, prepared, seen, VOICE, at=6.6, seconds=2.5, answers=False)
    sent = played(voices, STEP[VOICE], d)
    assert text and take.phrase.ended == frase.PAUSED and len(d.out) > len(sent) and take.phrase.seconds > 3


# El plazo del micrófono, por reloj

class Clock:
    """Un reloj que avanza una trama por bloque captado. rush lo hace correr solo cuando el equipo deja de llamar."""
    def __init__(self, seen, pace=1., rush=False):
        self.seen, self.pace, self.rush, self.now = seen, pace, rush, 0.

    def __call__(self):
        if self.rush and self.seen.cuts and self.seen.cuts[-1].asked is not None:
            self.now += .05
        return self.now

    def tick(self, block):
        self.now = max(self.now, block / 50 * self.pace)


@pytest.fixture
def timed(seen, monkeypatch):
    def make(**how):
        clock = Clock(seen, **how)
        for module in (obs, parada, frase):
            monkeypatch.setattr(module, "perf_counter", clock)
        return clock
    return make


def jam(monkeypatch, seen, after):
    """El detector se queda parado after segundos de audio después de pedir silencio, hasta que alguien lo suelta."""
    free, routes, sent = Event(), [], frase.Follower.sent

    def stuck(self, i, size):
        if self.cut.pos is not None and i * size >= self.cut.pos + after * 50 * size and not free.is_set():
            routes.append(self)
            seen.stuck.set()
            free.wait(20)
        return sent(self, i, size)
    monkeypatch.setattr(frase.Follower, "sent", stuck)
    return free, routes


def held(seen):
    """Segundos de reloj entre pedir silencio y el último bloque aceptado, y cuántos se aceptaron."""
    cut, line = seen.cuts[0], seen.lines[0]
    return line.stamps[(line.count - 1) % len(line.stamps)] - cut.asked, line.count - cut.pos // len(line.blocks[0])


def refuses_more(seen, d):
    """Un equipo que siguiera llamando tras el cierre no puede dejar nada más en memoria."""
    count, size = seen.lines[0].count, d.size
    with pytest.raises((d.sd.CallbackAbort, d.sd.CallbackStop)):
        d.sd.Stream.call_args.kwargs["callback"](np.ones((size, 1), "float32"), np.ones((size, 2), "float32"), size, None, False)
    return seen.lines[0].count == count


@pytest.mark.parametrize("rate", RATES)
@pytest.mark.parametrize("cancelled", [False, True])
def test_un_detector_atascado_no_alarga_la_captura_ni_la_toma(voices, prepared, seen, timed, monkeypatch, rate, cancelled):
    clock, phases, cancel, when = timed(), [], Event(), {}
    free, routes = jam(monkeypatch, seen, .4)
    monkeypatch.setattr(frase, "WAIT", .1)

    def notify(phase):
        phases.append(phase)
        when[phase] = monotonic()
        if cancelled and phase == "closing":
            cancel.set()
    try:
        take, text, d = talk(voices, prepared, seen, VOICE, rate=rate, seconds=9., then=clock.tick, notify=notify, cancel=cancel)
        last, blocks = held(seen)
        assert 5.95 <= last < 6 and 299 <= blocks <= 301 and refuses_more(seen, d)
        assert isinstance(take, lab.TrialError) and str(take) == frase.HUNG and text is None and not voices.small.heard
        order = [p for p in phases if p in ("closing", "analysis", "unclosed", "hung", "transcribing")]
        assert order == ["closing", "analysis", "hung"] and .05 < when["hung"] - when["analysis"] < 3
        # El detector sigue usando su memoria: nadie se la quita.
        assert len(routes) == 1 and routes[0].thread.is_alive() and seen.detectors[0].status is not None and not seen.clean()
    finally:
        free.set()
    routes[0].thread.join(10)
    assert not routes[0].thread.is_alive() and seen.clean()


def test_lo_que_el_detector_acaba_tarde_no_revalida_la_captura(voices, prepared, seen, timed, monkeypatch):
    """La pausa estaba en los bloques pendientes. Con el plazo vencido, la frase no se transcribe aunque la encuentre."""
    clock, how = timed(), dict(seconds=4.6)
    free, _ = jam(monkeypatch, seen, 5.2)
    take, text, _ = talk(voices, prepared, seen, VOICE, then=clock.tick, notify=lambda p: p == "closing" and free.set(), **how)
    assert seen.detectors[0].ended == frase.PAUSED and seen.cuts[0].expired
    assert text is None and not voices.small.heard and take.phrase.refusal == take.phrase.ended == frase.LIMIT
    assert frase.stage(3, take, GOOD) == 1 and frase.asked(take) == (CUT,) and "no se hizo" in frase._phrase(take) and seen.clean()


def test_un_detector_que_pierde_bloques_deja_la_captura_incompleta(voices, prepared, seen, timed, monkeypatch):
    clock = timed()
    free, _ = jam(monkeypatch, seen, .4)
    take, text, _ = talk(voices, prepared, seen, VOICE, seconds=9., then=clock.tick, notify=lambda p: p == "closing" and free.set())
    assert take.heard.problem == obs.OVERFLOW and take.phrase.refusal == frase.PARTIAL and text is None and seen.clean()


@pytest.mark.parametrize("how", [dict(), dict(at=6.6, answers=False)])
def test_una_frase_que_acaba_cerca_del_plazo_llega_entera(voices, prepared, seen, timed, how):
    """La misma frase del detector atascado, y otra que empieza cuando a Serena le quedaba poco."""
    clock = timed()
    take, text, d = talk(voices, prepared, seen, VOICE, seconds=4.6, then=clock.tick, **how)
    assert text == SECRET and frase.valid(take) and take.phrase.ended == frase.PAUSED and not seen.cuts[0].expired
    assert 5 < take.phrase.open < 6 and take.phrase.seconds > .7 + 4.6 + .2
    detector, heard = seen.detectors[0], voices.small.heard[0]
    start = detector.cursor - detector.count
    a = d.extra.begin * 320 - start
    wanted = expected(d, RATE, d.extra.begin, 4.6)[start:start + len(heard)]
    end = slice(a + round(4.2 * RATE), a + round(4.55 * RATE))
    assert eco._level(heard[end] - wanted[end]) < eco._level(wanted[end]) - 20


@pytest.mark.parametrize("pace", [1., 1.03])
def test_hablar_sin_parar_da_el_mismo_limite_por_muestras_o_por_reloj(voices, prepared, seen, timed, pace):
    """Con el reloj algo adelantado cierra el plazo. No es un fallo del audio: solo faltó la pausa."""
    clock = timed(pace=pace)
    take, text, _ = talk(voices, prepared, seen, VOICE, seconds=9., then=clock.tick)
    assert (seen.detectors[0].ended == frase.LIMIT) == (pace == 1) and seen.cuts[0].expired == (pace != 1)
    assert frase.valid(take) and take.phrase.refusal == take.phrase.ended == frase.LIMIT and text is None
    assert held(seen)[0] < 6 and take.phrase.open < 6.1 and frase.stage(3, take, GOOD) == 1 and seen.clean()


def test_si_dejan_de_llegar_bloques_cierra_el_reloj(voices, prepared, seen, timed):
    clock, phases = timed(rush=True), []
    take, text, d = talk(voices, prepared, seen, VOICE, then=clock.tick, device={"stalls": True}, notify=phases.append)
    assert take.heard.problem == obs.STUCK and take.phrase.refusal == frase.PARTIAL and text is None and not frase.valid(take)
    assert 6 <= take.phrase.open < 6.2 and phases.index("closing") < phases.index("analysis") and seen.clean()
    assert d.sd.Stream.return_value.close.call_count == 1


def test_el_resumen_separa_empezar_a_cerrar_de_confirmarlo():
    takes, felt = perfect()
    takes[1] = made(3, 5.6, phrase=said(open=2.41))
    takes[5] = made(7, 5.6, phrase=said(open=6.01, refusal=frase.LIMIT, ended=frase.LIMIT, spent=None))
    text = frase.summary(base.history(takes), felt)
    assert "empezó a cerrarse a los 6.0 s como máximo. El sistema tardó" in text and "ms como máximo en confirmarlo. Reloj" in text
    assert "Micrófono tras pedir silencio" not in frase.summary(base.history(perfect()[0]), felt)
    unsure = [replace(t, stop=replace(t.stop, closed=None)) if t.stop else t for t in takes]
    assert "empezó a cerrarse" in frase.summary(base.history(unsure), felt) and "en confirmarlo" not in frase.summary(
        base.history(unsure), felt)


def test_un_plazo_vencido_sin_confirmar_el_cierre(voices, prepared, seen, timed):
    clock, phases = timed(pace=1.03), []
    take, text, d = talk(voices, prepared, seen, VOICE, seconds=9., then=clock.tick, device={"refuses": True}, notify=phases.append)
    assert take.fault == take.phrase.refusal == obs.UNCLOSED and text is None and take.stop.closed is None
    assert phases.index("closing") < phases.index("unclosed") and "analysis" not in phases
    assert refuses_more(seen, d) and seen.clean()


def test_tras_una_frase_completa_tampoco_entra_nada_mas(voices, prepared, seen):
    take, text, d = talk(voices, prepared, seen, VOICE)
    assert text and refuses_more(seen, d) and seen.clean()


def test_el_plazo_corre_aunque_el_equipo_nunca_llame(monkeypatch):
    """Con el reloj de verdad y un plazo corto: solo el hilo dueño del flujo puede cerrar."""
    monkeypatch.setattr(frase, "AFTER", .2)
    sd, cut, phases = Mock(), frase.Cut(), []
    cut.request()
    assert obs.play(sd, np.zeros(RATE, "float32"), RATE, 1, None, obs.Line(320), {}, obs.Marks(), Event(), phases.append, cut)
    assert .2 <= cut.closing - cut.asked < .6 and cut.expired and cut.closed >= cut.closing
    assert phases == ["background", "closing", "analysis"] and sd.Stream.return_value.close.call_count == 1


def test_callar_en_la_18b1_sigue_cerrando_sin_plazo():
    cut = parada.Cut()
    cut.request()
    assert cut.shuts() and cut.left() == float("inf") and cut.wake.is_set() and not cut.stays


# Lo que falla

@pytest.mark.parametrize("after", [5, 60])
def test_perder_audio_tras_el_corte_deja_la_captura_incompleta(voices, prepared, seen, after):
    at = round((eco.PRE + voices.starts["ronda 1"] + 4.) * 50) + 32 + after
    take, text, _ = talk(voices, prepared, seen, VOICE, device={"status": at})
    assert take.cut and take.heard.problem == obs.GAP and text is None and take.phrase.refusal == frase.PARTIAL
    assert not frase.valid(take) and not voices.small.heard and seen.clean() and frase.stage(3, take, GOOD) == 1
    assert "audio perdido" in frase._phrase(take)


def test_un_microfono_que_enmudece_durante_la_frase_no_se_transcribe(voices, prepared, seen):
    at = round((eco.PRE + voices.starts["ronda 1"] + 4.) * 50) + 60
    take, text, _ = talk(voices, prepared, seen, VOICE, device={"gain": lambda now: 0. if now > at else 1.})
    assert text is None and take.heard.problem == inc.BROKEN and take.phrase.refusal == frase.PARTIAL and take.cut


def test_enmudecer_cuando_serena_ya_habria_terminado_tambien_cuenta(voices, prepared, seen):
    def gain(now):
        return 0. if seen.cuts and seen.cuts[0].asked and now > len(played(voices, 3, d)) / RATE * 50 else 1.
    step, marks = STEP[VOICE], obs.Marks()
    d = Device(seen, RATE, extra=acting(voices, step, marks, RATE, at=6.6, seconds=4.6, answers=False))
    d.gain = gain
    take, text = run(d.sd, voices, step, prepared(RATE), marks)
    assert take.cut and take.heard.problem == inc.BROKEN and take.phrase.refusal == frase.PARTIAL and text is None


def test_el_plazo_cuenta_con_la_frase_que_sigue(voices, prepared, seen, monkeypatch):
    """Con el reloj del propio equipo: la frase acaba más tarde de lo que se esperaría a Serena sola."""
    monkeypatch.setattr(obs, "monotonic", lambda: seen.lines[-1].count / 50 if seen.lines else 0.)
    take, text, d = talk(voices, prepared, seen, VOICE, at=7.2, seconds=4.6, answers=False)
    assert len(d.out) > len(played(voices, STEP[VOICE], d)) + (3 + BACKGROUND / 50) * RATE
    assert text and take.phrase.ended == frase.PAUSED and frase.valid(take)


def test_un_equipo_que_muere_tras_el_corte(voices, prepared, seen):
    at = round((eco.PRE + voices.starts["ronda 1"] + 4.) * 50) + 60
    take, text, _ = talk(voices, prepared, seen, VOICE, device={"dies": BACKGROUND + at})
    assert take.cut and take.heard.problem == obs.STOPPED and text is None and not frase.valid(take) and seen.clean()


def test_un_equipo_que_deja_de_llamar_tiene_un_plazo(voices, prepared, seen, monkeypatch):
    real = obs.monotonic
    monkeypatch.setattr(obs, "monotonic", lambda: real() + (99 if seen.cuts and seen.cuts[-1].asked else 0))
    take, text, _ = talk(voices, prepared, seen, VOICE, device={"stalls": True})
    assert text is None and take.heard.problem == obs.STUCK and take.phrase.refusal == frase.PARTIAL and seen.clean()


def test_una_perdida_al_cerrar_no_estropea_una_frase_ya_completa(voices, prepared, seen):
    def closing(phase):
        if phase == "analysis":
            seen.lines[0].fault = obs.GAP
    take, text, _ = talk(voices, prepared, seen, VOICE, notify=closing)
    assert seen.lines[0].fault == obs.GAP and text and frase.valid(take)


@pytest.mark.parametrize("cancelled", [False, True])
def test_sin_confirmar_el_cierre_no_se_transcribe(voices, prepared, seen, cancelled):
    phases, cancel = [], Event()
    how = {"then": lambda now: now == 100 and cancel.set()} if cancelled else {}
    take, text, _ = talk(voices, prepared, seen, VOICE, device={"refuses": True}, cancel=cancel, notify=phases.append, **how)
    assert "unclosed" in phases and "analysis" not in phases and text is None and not voices.small.heard and seen.clean()
    if cancelled:
        assert isinstance(take, InterruptedError)
    else:
        assert take.fault == obs.UNCLOSED and take.phrase.refusal == obs.UNCLOSED and take.cut


@pytest.mark.parametrize("step", [0, 1])
def test_la_preparacion_tambien_exige_confirmar_el_cierre(clips, prepared, step):
    sd, phases = fake([130, 118], RATE, gain=.2)[0], []
    sd.Stream.return_value.close.side_effect = RuntimeError("no cierra")
    with pytest.raises(lab.TrialError):
        run(sd, frase.Voice(**clips), step, prepared(RATE)[:step], notify=phases.append)
    assert "unclosed" in phases


def test_audio_perdido_antes_de_decidir_se_descarta(voices, prepared, seen):
    take, _, d = talk(voices, prepared, seen, VOICE, device={"status": 100})
    assert isinstance(take, lab.TrialError) and "Se perdió audio" in str(take) and whole(voices, STEP[VOICE], d) and seen.clean()


def test_sin_alineacion_serena_termina(voices, prepared, seen, monkeypatch):
    monkeypatch.setattr(eco, "_lag", lambda *_: None)
    take, text, d = talk(voices, prepared, seen, VOICE)
    assert take.heard.problem == inc.UNALIGNED and take.phrase is None and text is None and whole(voices, STEP[VOICE], d)
    assert frase.outcome(STEP[VOICE], take) == lab.UNKNOWN


def test_si_el_flujo_ya_termino_no_queda_nada_que_escuchar(voices, prepared, seen, monkeypatch):
    request = Cut.request

    def slow(self):
        limit = monotonic() + 5
        while not self.over and monotonic() < limit:
            sleep(.0002)
        request(self)
    monkeypatch.setattr(Cut, "request", slow)
    monkeypatch.setattr(Device, "follow", lambda self, now: base.Device.follow(self, now))
    take, text, d = talk(voices, prepared, seen, VOICE, device={"free": True})
    assert take.heard.at and take.stop is None and take.phrase.refusal == frase.GONE and text is None
    assert take.heard.problem is None and take.phrase.ended is None
    assert whole(voices, STEP[VOICE], d) and frase.outcome(STEP[VOICE], take) == parada.LATE and seen.clean()


def test_si_falta_el_usb_no_se_abre_otro(voices, prepared, seen):
    d = Device(seen, RATE)
    d.sd.query_devices.return_value = [x for x in d.sd.query_devices.return_value if "USB" not in x["name"]]
    with pytest.raises(lab.TrialError, match="No se usó otro equipo"):
        run(d.sd, voices, 3, prepared(RATE))
    d.sd.Stream.assert_not_called()


def test_otra_frecuencia_exige_calibrar_de_nuevo(voices, prepared, seen):
    d = Device(seen, 44100)
    with pytest.raises(lab.TrialError, match="desde la calibración"):
        run(d.sd, voices, 3, prepared(48000))
    d.sd.Stream.assert_not_called()


# Cancelación

@pytest.mark.parametrize("moment", ["antes", "al decidir", "durante la frase"])
def test_esc_no_deja_audio_ni_texto(voices, prepared, seen, moment):
    cancel = Event()
    at = round((eco.PRE + voices.starts["ronda 1"] + 4.) * 50)
    how = {"antes": {"then": lambda now: now == 100 and cancel.set()},
           "al decidir": {"notify": lambda p: isinstance(p, tuple) and p[2] == obs.DETECTED and cancel.set()},
           "durante la frase": {"then": lambda now: now == at + 80 and cancel.set()}}[moment]
    take, text, d = talk(voices, prepared, seen, VOICE, cancel=cancel, **how)
    assert isinstance(take, InterruptedError) and text is None and not voices.small.heard and seen.clean()
    assert d.sd.Stream.return_value.close.call_count == 1


def test_esc_durante_la_transcripcion_la_descarta(clips, prepared, seen):
    cancel = Event()
    voices = frase.Voice(**clips, small=Small(before=cancel.set))
    take, text, _ = talk(voices, prepared, seen, VOICE, cancel=cancel)
    assert isinstance(take, InterruptedError) and text is None and len(voices.small.heard) == 1
    assert not voices.small.audio.any() and seen.clean()


# Transcripción

def test_small_trabaja_con_el_microfono_cerrado_y_sin_pistas(clips, prepared, seen):
    closed = []
    voices = frase.Voice(**clips, small=Small(before=lambda: closed.append((device.sd.Stream.return_value.close.called, seen.clean()))))
    step, marks = STEP[DENIAL], obs.Marks()
    device = Device(seen, RATE, extra=acting(voices, step, marks, RATE))
    take, text = run(device.sd, voices, step, prepared(RATE), marks)
    options = voices.small.options[0]
    assert closed == [(True, True)] and text == SECRET and not voices.small.audio.any()
    assert options["language"] == "es" and options["condition_on_previous_text"] is False
    assert not {"hotwords", "initial_prompt", "prefix"} & set(options)
    assert not any(w in str(options) for w in ("programa", "abras", DENIAL))


@pytest.mark.parametrize("bad", ["dudosa", "dudosa a medias", "vacía", "avería"])
def test_una_transcripcion_que_no_sirve_no_se_muestra(clips, prepared, seen, bad):
    def fail():
        if bad == "avería":
            raise RuntimeError(SECRET)
    voices = frase.Voice(**clips, small=Small("" if bad == "vacía" else SECRET, sure=bad != "dudosa", before=fail,
                                                more=[False] if bad == "dudosa a medias" else []))
    take, text, _ = talk(voices, prepared, seen, VOICE)
    assert text is None and take.phrase.refusal == (frase.FAILED if bad == "avería" else frase.DOUBTFUL)
    assert take.phrase.ended == frase.PAUSED and frase.valid(take) and frase.stage(3, take, GOOD) == 2
    assert SECRET not in repr(take) and not voices.small.audio.any()


def test_la_toma_no_contiene_el_texto(voices, prepared, seen):
    take, text, _ = talk(voices, prepared, seen, VOICE)
    assert text == SECRET and SECRET not in repr(take)


def test_el_detector_no_conoce_el_escenario_y_decide_como_la_18a4(voices, prepared, seen):
    fed, feed = [], inc.Detector.feed
    with patch.object(inc.Detector, "feed", lambda self, mic, out: fed.append((mic.copy(), out.copy())) or feed(self, mic, out)):
        take, _, _ = talk(voices, prepared, seen, MIXED)
    assert set(seen.detectors[0].options) == {"align", "stop"}
    first, reference = prepared(RATE)
    plain = inc.Detector(first.model, reference.rest, RATE, inc.Silero(Vad()), **seen.detectors[0].options)
    found = [x for x in (plain.feed(*blocks) for blocks in fed) if x]
    assert len(found) == 1 and (found[0].at, found[0].ready) == (take.heard.at, take.heard.ready)


def test_falta_small_se_avisa_antes_de_preparar_nada(monkeypatch):
    monkeypatch.setattr(frase, "load_small", Mock(side_effect=CaptureError("ruta privada")))
    rest = Mock()
    monkeypatch.setattr(parada, "prepare", rest)
    with pytest.raises(lab.TrialError, match="Falta Small") as found:
        frase.load(Event())
    assert "ruta" not in str(found.value) and not rest.called


def test_la_carga_reune_small_serena_y_los_equipos(clips, monkeypatch):
    small, cancel = Small(), Event()
    monkeypatch.setattr(frase, "load_small", lambda: small)
    monkeypatch.setattr(parada, "prepare", lambda c: parada.Voice(**clips))
    monkeypatch.setattr(frase.cortes, "scan", lambda c: "equipos")
    voice, ports = frase.load(cancel)
    assert voice.small is small and voice.hz == RATE and ports == "equipos"
    cancel.set()
    with pytest.raises(InterruptedError):
        frase.load(cancel)


@pytest.mark.parametrize("step", [0, 3])
def test_python_no_limpia_la_memoria_durante_una_toma(voices, monkeypatch, step):
    during = []
    monkeypatch.setattr(lab, "measure", lambda *_, **__: during.append(gc.isenabled()))
    monkeypatch.setattr(frase, "_talk", lambda *_: during.append(gc.isenabled()) or (made(3), np.zeros(1)))
    run(Mock(), voices, step)
    assert during == [False] and gc.isenabled()


# Puntuación y resumen

def said(refusal=None, ended=frase.PAUSED, **more):
    return frase.Phrase(2.4, .8, .62, ended, refusal, **{"spent": 1.8} | more)


def made(step, at=None, problem=None, phrase=None, fault=None, given=None):
    seen = {c: base.ON + t for c, t in frase.signals(frase.STEPS[step]).items()}
    first = {} if at is None else dict(ready=at + .02, emitted=at + .03)
    heard = obs.Heard(at, problem=problem, began=1.4, frames=300, expected=300, lag=(.002, .04, .004), queue=2, **first)
    stop = None if at is None else parada.Stop(at + .04 if given is None else given, .012, 3., .09)
    return frase.Take(base.ON, base.LAST, seen, heard, stop, None, fault, phrase or (said() if at is not None else None))


def perfect():
    takes = [made(i, None if s in frase.CONTROLS else base.ON + frase.signals(s)[SPEAK] + .6)
             for i, s in enumerate(frase.STEPS[2:], 2)]
    return takes, {i: dict(GOOD) if t.phrase else {CUT: frase.WHOLE} for i, t in enumerate(takes, 2)}


def test_cuatro_frases_completas_y_dos_controles_cumplen():
    takes, felt = perfect()
    text = frase.summary(base.history(takes), felt)
    assert frase.ready(takes, felt) and "Cumple el objetivo exploratorio de 4/4 frases completas y 0/2" in text
    assert "Principal: 4/4 frases completas, 0/2 falsos cortes" in text and "corte 4, captura 4, transcripción 4, valoración 4" in text
    assert "no coinciden" not in text and "con ruido, en" not in text and "duda" not in text


@pytest.mark.parametrize("question", [FIRST, SENSE, END, LEAK])
@pytest.mark.parametrize("bad", ["mal", DOUBT, None])
def test_una_sola_respuesta_mala_dudosa_o_pendiente_no_cumple(question, bad):
    takes, felt = perfect()
    felt[6][question] = "Sí" if bad == "mal" and question == LEAK else "No" if bad == "mal" else bad
    if bad is None:
        del felt[6][question]
    text = frase.summary(base.history(takes), felt)
    assert not frase.ready(takes, felt) and "No cumple" in text and "3/4 frases completas" in text
    assert "transcripción 4, valoración 3" in text and ("Tomas con alguna duda: 1" in text) == (bad == DOUBT)


@pytest.mark.parametrize(("change", "counts"), [
    (dict(at=None), "corte 3, captura 3, transcripción 3, valoración 3"),
    (dict(at=5.6, problem=obs.GAP, phrase=said(frase.PARTIAL, None)), "corte 4, captura 3, transcripción 3, valoración 3"),
    (dict(at=5.6, phrase=said(frase.LIMIT, frase.LIMIT)), "corte 4, captura 3, transcripción 3, valoración 3"),
    (dict(at=5.6, phrase=said(frase.DOUBTFUL)), "corte 4, captura 4, transcripción 3, valoración 3"),
    (dict(at=5.6, fault=obs.LATE_CUE), "corte 4, captura 4, transcripción 4, valoración 3"),
    (dict(at=4.0), "corte 3, captura 3, transcripción 3, valoración 3")])
def test_el_resumen_dice_en_que_paso_se_quedo_cada_frase(change, counts):
    takes, felt = perfect()
    takes[4] = made(6, **change)
    text = frase.summary(base.history(takes), felt)
    assert counts in text and "No cumple" in text and not frase.ready(takes, felt)


def test_un_falso_corte_o_un_control_con_fallo_no_cumplen():
    for bad in (dict(at=4.), dict(problem=inc.UNALIGNED)):
        takes, felt = perfect()
        takes[2] = made(4, **bad)
        assert not frase.ready(takes, felt)
        text = frase.summary(base.history(takes), felt)
        assert ("1/2 falsos" in text) == ("at" in bad) and ("1 no evaluable" in text) == ("problem" in bad)


def test_un_corte_con_ruido_se_anota_aparte_y_no_quita_la_frase():
    takes, felt = perfect()
    felt[3][CUT], felt[5][CUT], felt[7][CUT] = "Con ruido", "Tardío", frase.WHOLE
    text = frase.summary(base.history(takes), felt)
    assert frase.ready(takes, felt) and "tarde o con ruido, en: 4, 6" in text and "no coinciden en: 8" in text


def test_las_exploratorias_van_aparte():
    takes, felt = perfect()
    takes[6], takes[7] = made(8, problem=inc.UNALIGNED), made(9)
    text = frase.summary(base.history(takes), felt)
    assert frase.ready(takes, felt) and "4/4 frases" in text and "Exploratorias, aparte" in text


def test_la_copia_parcial_o_sin_valorar_no_adelanta_nada():
    takes, felt = perfect()
    for text in (frase.summary(base.history(takes[:5]), felt), frase.summary(base.history(takes), felt, pending=True)):
        assert not any(w in text for w in ("umple", "Valoraste", "Captura:", "corte útil", "Principal")) and "Sin decisión" in text


def test_el_resumen_separa_reaccion_reloj_y_oido():
    takes, felt = perfect()
    text = frase.summary(base.history(takes), felt, {"repetidas": 1, "canceladas": 2, "fallidas": 3}, [(3, "Se perdió audio.")],
                         [(4, "omisión")], True)
    for part in ("(0.60 tras HABLA)", "aún suena después, según el equipo: 90 ms", "Nada de esto mide cuándo se callan",
                 "incluye tu reacción", "0.62 s como mínimo", "1 repetidas, 2 canceladas, 3 fallidas", "Repetida la 5",
                 "Fallida la 4", "no confirmó el cierre", "Captura: 2.4 s, 0.8 de antes de decidir"):
        assert part in text, part


INSIDE, EARLY, BLIND = "Audio conservado antes del último tramo", "antes del audio conservado, hasta", "al empezar a escuchar. No se sabe"


@pytest.mark.parametrize("margins, wanted, absent", [
    ([.62, .71, 0.], ["0.00 s como mínimo, en 3 frases"], [EARLY, BLIND]),
    ([-2.91], ["En 1 frase, Silero ya marcaba actividad antes del audio conservado, hasta 2.91 s antes"], [INSIDE, BLIND]),
    ([None], ["En 1 frase, Silero ya marcaba actividad al empezar a escuchar"], [INSIDE, EARLY]),
    ([.7, -2.91, None, .62, -.4, None], ["0.62 s como mínimo, en 2 frases", "En 2 frases, Silero ya marcaba actividad antes del audio "
                                         "conservado, hasta 2.91 s antes", "En 2 frases, Silero ya marcaba actividad al empezar"], []),
])
def test_el_margen_de_silero_no_se_presenta_como_voz_perdida(margins, wanted, absent):
    takes, felt = perfect()
    spoken = [i for i, t in enumerate(takes) if t.phrase]
    whole = frase.summary(base.history(takes), felt)
    for i, margin in zip(spoken, margins + margins[-1:] * (len(spoken) - len(margins))):
        takes[i] = replace(takes[i], phrase=replace(takes[i].phrase, margin=margin))
    if len(margins) < len(spoken):  # Las frases sin transcribir no cuentan.
        for i in spoken[len(margins):]:
            takes[i] = replace(takes[i], phrase=replace(takes[i].phrase, refusal=frase.DOUBTFUL))
    text = frase.summary(base.history(takes), felt)
    assert all(part in text for part in wanted) and not any(part in text for part in absent), text
    # Un dato negativo no habla de la persona ni enseña un tiempo negativo.
    assert ("Se desconoce su origen. Por sí solo no indica que falte voz tuya" in text) == any(m is not None and m < 0 for m in margins)
    assert "-2.91" not in text and "−2.91" not in text and "primera voz" not in text and "no prueban si fue la captura o Small" in text
    if len(margins) == len(spoken):  # Solo cambia el texto: ni la puntuación ni el resto del resumen.
        assert frase.ready(takes, felt)
        assert [x for x in text.splitlines() if "Silero" not in x] == [x for x in whole.splitlines() if "Silero" not in x]


def test_al_decidir_anota_nivel_y_actividad_sin_audio(voices, prepared, seen):
    """Diagnóstico para un corte que nadie provocó. Son tres números y no cambian la decisión."""
    take, _, _ = talk(voices, prepared, seen, VOICE)
    d, near = seen.detectors[-1], take.near
    assert near.db >= 0 and 2 <= near.voiced <= near.windows == len(d.recent) == RATE_VAD // 512 and all(type(x) is bool for x in d.recent)
    assert take.heard.at == d.combined.at and near.voiced == sum(d.recent)
    assert talk(voices, prepared, seen, ALONE)[0].near is None


def test_no_usa_red_ni_el_nucleo_ni_escribe():
    source = Path(frase.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names <= {"numpy", "sounddevice", "dataclasses", "threading", "time", "", "capture", "cortes", "ensayo", "filtro_voz", "intervencion",
                     "observacion", "parada", "reconocer"}  # threading solo aporta el cerrojo que borra el audio.
    assert not any(word in source for word in ("open(", "logging", "print(", ".save", "InputStream", "programa"))
