"""Práctica 18A.5 con flujo, sala y Silero simulados. Ninguna prueba abre el audio real ni carga modelos."""
import ast
from functools import partial
import gc
from pathlib import Path
import sys
from threading import Event
from time import monotonic, perf_counter, sleep
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("av")
from alfred.voice import eco, incremental as inc, intervencion as lab, observacion as obs
from alfred.voice.intervencion import ALONE, KEYS, MIXED, SOFT, SPEAK, TYPE, VOICE
from alfred.voice.interrupcion import BACKGROUND
from .test_cortes import CHOSEN
from .test_eco import fake
from .test_incremental import Session
from .test_intervencion import RATE, losing, person, serena, typing
from .test_practica18a4 import Vad

FAST, REAL = obs.ROUTES
RealLine = obs.Line
STEP = {s: obs.STEPS.index(s) for s in obs.STEPS}


@pytest.fixture(scope="module")
def voices():
    clips = {n: serena(20 + i) for i, n in enumerate(lab.PHRASES)}
    return obs.Voice(clips, RATE, Vad(), {n: eco._spoken(eco._high(c))[0] / RATE for n, c in clips.items()})


class Roomy(RealLine):
    """El flujo simulado entrega más deprisa que un equipo real. Aquí cabe toda la toma y la espera no cuenta."""
    def __init__(self, size):
        super().__init__(size, 700)

    def get(self, i):
        return super().get(i)[0], perf_counter()


@pytest.fixture(autouse=True)
def roomy(monkeypatch):
    monkeypatch.setattr(obs, "Line", Roomy)


def run(sd, voices, step, prepared=(), marks=None, cancel=None, notify=None):
    with patch.dict(sys.modules, {"sounddevice": sd}):
        return obs.measure(voices, step, CHOSEN, prepared, marks or obs.Marks(), cancel or Event(), notify or Mock())


@pytest.fixture(scope="module")
def prepared(voices):
    """La calibración y la referencia de cada frecuencia, hechas una vez."""
    done = {}

    def at(rate):
        if rate not in done:
            sd, _ = fake([130, 118], rate, gain=.2)
            first = run(sd, voices, 0)
            done[rate] = first, run(sd, voices, 1, (first,))
        return done[rate]
    return at


def acting(voices, step, marks, rate=RATE, *, wait=20, late=0, answers=True, then=None):
    """La pantalla y la persona dentro del flujo. Responde wait tramas después de ver la señal."""
    size, onset = rate // 50, eco.PRE + voices.starts[obs.phrase(step)]
    due = {c: round((onset + t) * 50) for c, t in obs.cues(step).items()}
    words = person(size * 50) if rate == RATE else np.interp(np.arange(size * 50) / rate, np.arange(RATE) / RATE, person(RATE))
    if obs.STEPS[step] == SOFT:
        words = words * 10 ** (-12 / 20)

    def extra(i):
        now, block = i - BACKGROUND + 1, np.zeros(size)
        for cue, at in due.items():
            if now == at + 1 + late:
                marks.show(cue)
            if not answers or now < at + wait:
                continue
            if cue == TYPE:
                block += typing(size, seed=now)
            elif now < at + wait + 50:
                block += words[(now - at - wait) * size:][:size]
        if then:
            then(now)
        return block
    return extra


def observe(voices, prepared, scenario, *, rate=RATE, sd=None, notify=None, cancel=None, delay=121, spoil=None, **how):
    """Una toma y su flujo simulado. Devuelve (toma, sd, salidas)."""
    step, marks = STEP[scenario], obs.Marks()
    sd, out = fake([delay], rate, gain=.2, extra=acting(voices, step, marks, rate, **how), **(sd or {}))
    if spoil:
        spoil(sd)
    return run(sd, voices, step, prepared(rate), marks, cancel, partial(lit, marks, notify)), sd, out


def lit(marks, notify, phase):
    """La ventana, que anota cada detección cuando la pinta."""
    if isinstance(phase, tuple) and phase[2] == obs.DETECTED:
        marks.light(phase[1])
    if notify:
        notify(phase)


@pytest.fixture
def kept(monkeypatch):
    """Los búferes y detectores de cada toma, para comprobar que se borran."""
    lines, detectors, line = [], [], obs.Line

    def spy(*args, **options):
        lines.append(line(*args, **options))
        return lines[-1]

    class Spy(obs.Watched):
        def __init__(self, *args, **options):
            detectors.append(self)
            self.options, self.fed = options, []
            super().__init__(*args, **options)

        def feed(self, mic, out):
            self.fed.append((mic.copy(), out.copy()))
            return super().feed(mic, out)

    monkeypatch.setattr(obs, "Line", spy)
    monkeypatch.setattr(obs, "Watched", Spy)

    def clean():
        return bool(lines) and not any(x.blocks.any() for x in lines) and all(
            d.status is None and not any(x.any() for x in (d.mic.data, d.played.data, d.window, d.inputs[1].past, d.silero.input,
                                                           *(m for m in d.silero.memory if m.flags.writeable)))
            for d in detectors)
    return SimpleNamespace(lines=lines, detectors=detectors, clean=clean)


# Protocolo

def test_catorce_tomas_con_dos_rondas_y_dos_tempranas(voices):
    assert len(obs.STEPS) == 14 and len(obs.MAIN) == 10 and (obs.HITS, obs.CLEANS) == (6, 4)
    assert all(sorted(r) == sorted(obs.ROUNDS[0]) for r in obs.ROUNDS) and obs.ROUNDS[0] != obs.ROUNDS[1]
    assert all(a != b for a, b in zip(obs.STEPS, obs.STEPS[1:]))
    phrases = [obs.phrase(i) for i in range(14)]
    assert phrases[:2] == ["calibración", "referencia"]
    assert all(len(set(phrases[a:b])) == 1 for a, b in ((2, 7), (7, 12), (12, 14)))
    assert len(set(phrases)) == 5
    assert obs.cues(STEP[obs.START]) == {SPEAK: 0.} and obs.cues(STEP[obs.LATER]) == {SPEAK: .7}
    assert obs.cues(STEP[MIXED]) == {TYPE: 2., SPEAK: 4.} and obs.cues(STEP[ALONE]) == {}
    assert voices.seconds(13) == pytest.approx(eco.PRE + 7.4 + eco.TAIL)
    assert obs.ROUTES == {FAST: .3, REAL: 1.5} and obs.CANDIDATE == FAST


# La toma

@pytest.fixture(scope="module")
def main(voices, prepared):
    """Los cinco escenarios principales, una vez."""
    with patch.object(obs, "Line", Roomy):
        return {s: observe(voices, prepared, s)[0] for s in obs.ROUNDS[0]}


@pytest.mark.parametrize("scenario", obs.ROUNDS[0])
def test_las_dos_rutas_evaluan_la_frase_completa(main, scenario):
    take = main[scenario]
    expected = obs.CLEAN if scenario in obs.CONTROLS else obs.HIT
    for name, heard in take.routes.items():
        assert obs.outcome(STEP[scenario], take, name) == expected, name
        assert heard.problem is None and heard.frames == heard.expected > 200
        if heard.at:
            assert heard.at < heard.ready <= heard.emitted <= heard.shown and heard.ready - heard.at < .05
    assert take.routes[FAST].expected == take.routes[REAL].expected + 60
    assert take.routes[REAL].began - take.routes[FAST].began == pytest.approx(1.2)
    assert obs.valid(take) and set(take.seen) == set(obs.cues(STEP[scenario]))


def test_el_nivel_no_incluye_lo_que_hace_la_persona(main):
    for scenario, take in main.items():
        until = min(take.seen.values(), default=None)
        expected = take.routes[FAST].frames / 50 if until is None else until - take.routes[FAST].began
        assert take.level.seconds == pytest.approx(expected, abs=.021) and take.level.db == pytest.approx(0, abs=.3), scenario


@pytest.mark.parametrize("rate", [44100, 48000])
def test_reciben_los_mismos_bloques_y_serena_suena_entera(voices, prepared, kept, rate):
    take, sd, (out,) = observe(voices, prepared, VOICE, rate=rate)
    assert all(h.at and h.problem is None for h in take.routes.values())
    with patch.dict(sys.modules, {"sounddevice": sd}):
        played, *_ = eco.located(sd, voices.clips["ronda 1"], RATE, CHOSEN)
    a = BACKGROUND * (rate // 50)
    assert not out[:a].any() and np.array_equal(out[a:a + len(played), 0], played) and np.array_equal(out[:, 0], out[:, 1])
    fast, real = kept.detectors
    assert len(fast.fed) == len(real.fed)
    for (m1, o1), (m2, o2) in zip(fast.fed, real.fed):
        assert np.array_equal(m1, m2) and np.array_equal(o1, o2)
    assert np.array_equal(np.concatenate([o for _, o in fast.fed]), played[:sum(len(o) for _, o in fast.fed)])
    assert fast.silero is not real.silero and sd.Stream.call_count == 1


@pytest.mark.parametrize("scenario", [VOICE, MIXED])
def test_decide_como_el_detector_de_la_18a4(voices, prepared, kept, scenario):
    """Anotar el nivel no cambia nada, y el detector solo recibe cuándo acaba la frase."""
    take, *_ = observe(voices, prepared, scenario)
    first, reference = prepared(RATE)
    for watched, (name, heard) in zip(kept.detectors, take.routes.items()):
        assert set(watched.options) == {"align", "stop"}
        plain = inc.Detector(first.model, reference.rest, RATE, inc.Silero(Vad()), **watched.options)
        for mic, out in watched.fed:
            plain.feed(mic, out)
        assert (heard.at, heard.ready, heard.frames) == (plain.combined.at, plain.combined.ready, plain.frames)


def test_la_deteccion_se_avisa_mientras_sigue_llegando_audio(voices, prepared):
    """El flujo espera los dos avisos a mitad de la frase. Si solo salieran al final, nunca llegarían."""
    both, order = Event(), []

    def notify(phase):
        order.append(phase)
        both.set() if sum(p[2] == obs.DETECTED for p in order if isinstance(p, tuple)) == 2 else None

    def then(now):
        if now == 300:
            order.append(both.wait(10))
        elif now == 301:
            order.append("sigue")

    take, sd, _ = observe(voices, prepared, VOICE, notify=notify, then=then)
    assert order.index(True) < order.index("sigue") < order.index("analysis")
    for name in obs.ROUTES:
        states = [p[2] for p in order if isinstance(p, tuple) and p[1] == name]
        assert states == [obs.ALIGNING, obs.LISTENING, obs.DETECTED]
    assert sd.Stream.return_value.close.call_count == 1


@pytest.mark.parametrize("scenario", [obs.START, obs.LATER])
def test_hablar_al_principio_se_anota_sin_reintentar(voices, prepared, scenario):
    states = []
    take, *_ = observe(voices, prepared, scenario, wait=10, notify=lambda p: isinstance(p, tuple) and states.append(p[1:]))
    kinds = {obs.outcome(STEP[scenario], take, name) for name in obs.ROUTES}
    assert kinds <= {obs.HIT, obs.UNSURE, obs.MISSED, obs.UNKNOWN}
    for name, heard in take.routes.items():
        assert heard.problem in (None, inc.UNALIGNED)
        if heard.problem:
            assert heard.frames == 0 < heard.expected and (name, "Sin alineación") in states
    assert take.level is None or scenario == obs.LATER


def test_una_alineacion_imposible_no_es_una_omision(voices, prepared, monkeypatch):
    monkeypatch.setattr(eco, "_lag", lambda *_: None)
    take, *_ = observe(voices, prepared, VOICE)
    assert {h.problem for h in take.routes.values()} == {inc.UNALIGNED} and take.level is None
    assert {obs.outcome(STEP[VOICE], take, n) for n in obs.ROUTES} == {obs.UNKNOWN}


# Fallos

def whole(out):
    """La salida llegó hasta el final de la frase."""
    return np.flatnonzero(out[:, 0])[-1] > (BACKGROUND + 30 + 360) * RATE // 50


@pytest.mark.parametrize("bad", ["excepción", "Silero"])
def test_el_fallo_de_una_ruta_no_alcanza_a_la_otra(voices, prepared, monkeypatch, bad):
    feed = inc.Detector.feed

    def broken(self, mic, out):
        if self.prefix == round(.3 * RATE) and self.blocks == 150:
            if bad == "excepción":
                raise MemoryError
            self.silero.session = SimpleNamespace(run=lambda *_: [np.array([np.nan]), *self.silero.memory])
        return feed(self, mic, out)

    monkeypatch.setattr(obs.Watched, "feed", broken)
    states = []
    take, _, (out,) = observe(voices, prepared, VOICE, notify=states.append)
    problem = obs.CRASHED if bad == "excepción" else inc.UNHEARD
    assert take.routes[FAST].problem == problem and take.routes[FAST].at is None
    assert ("route", FAST, problem.capitalize()) in states
    assert obs.outcome(STEP[VOICE], take, REAL) == obs.HIT and take.routes[REAL].problem is None and whole(out)
    assert obs.outcome(STEP[VOICE], take, FAST) == obs.UNKNOWN and not obs.valid(take)


@pytest.mark.parametrize("slow", [(FAST,), (FAST, REAL)])
def test_una_cola_desbordada_se_anota_y_no_detiene_la_captura(voices, prepared, monkeypatch, slow):
    """La ruta que se queda parada pierde bloques. Lo sabe, no los sustituye y Serena sigue."""
    stuck, feed = Event(), inc.Detector.feed
    monkeypatch.setattr(obs, "Line", partial(RealLine, slots=50))
    turn = {}

    def held(self, mic, out):
        name = FAST if self.prefix == round(.3 * RATE) else REAL
        if name in slow and self.blocks == 100:
            stuck.wait(10)
        turn[name] = self
        return feed(self, mic, out)

    def then(now):
        """El flujo espera a la ruta sana, como haría un reloj real."""
        limit = monotonic() + 5
        while REAL not in slow and now > 5 and monotonic() < limit and not (
                REAL in turn and (turn[REAL].blocks >= now - 5 or turn[REAL].status in (inc.FINISHED, None))):
            sleep(.001)
        if now == 420:
            stuck.set()

    monkeypatch.setattr(obs.Watched, "feed", held)
    if REAL in slow:
        with pytest.raises(lab.TrialError, match="no siguió el ritmo"):
            observe(voices, prepared, ALONE, then=then)
        return
    take, _, (out,) = observe(voices, prepared, ALONE, then=then)
    assert take.routes[FAST].problem == obs.OVERFLOW and obs.outcome(STEP[ALONE], take, FAST) == obs.UNKNOWN
    assert obs.outcome(STEP[ALONE], take, REAL) == obs.CLEAN and whole(out)


def test_la_cola_guarda_lo_ultimo_y_avisa_de_lo_perdido():
    line = RealLine(4, slots=5)
    for i in range(7):
        line.put(np.full(4, float(i)))
    assert line.get(0) is None and line.get(2) is None  # El siguiente en sobrescribirse tampoco es seguro.
    assert [line.get(i)[0][0] for i in (3, 6)] == [3., 6.]
    copy = line.get(6)[0]
    line.blocks.fill(0)
    assert copy.all()


def test_la_hora_del_aviso_suma_la_espera_el_calculo_y_la_pantalla(monkeypatch):
    """Tres bloques que llegaron cada 20 ms y cuestan 50 ms cada uno. El tercero decide y se pinta 7 ms después."""
    now = [100.]
    monkeypatch.setattr(obs, "perf_counter", lambda: now[0])
    line = RealLine(4)
    for _ in range(3):
        now[0] += .02
        line.put(np.zeros(4))
    detector = SimpleNamespace(combined=None, begin=0, cursor=0, wait=0, stop=960, frames=3, clipped=0, failed=False,
                               status=inc.LISTENING)

    def feed(mic, out):
        now[0] += .05
        detector.fed = getattr(detector, "fed", 0) + 1
        if detector.fed == 3:
            detector.combined, detector.status = inc.Decision(.03, 2), inc.FINISHED
            return detector.combined

    detector.feed = feed
    route = obs.Route(FAST, detector, line, np.zeros(12), Event(), Mock())
    assert route.attend() is None
    found = route.result(now[0] + .007)
    assert (found.at, found.ready) == (.03, .06) and found.queue == 2
    assert found.emitted == pytest.approx(.06 + .15) and found.shown == pytest.approx(.06 + .157)
    assert found.lag == pytest.approx((.12, .15, .15)) and not found.settled
    assert route.result(None).shown is None


def test_el_margen_cubre_varias_veces_la_espera_medida():
    assert obs.SLOTS / 50 >= 1.


@pytest.mark.parametrize(("options", "message"), [
    (dict(sd={"status": 200}), "Se perdió audio"), (dict(sd={"stop": 200}), "se detuvo antes"),
    (dict(spoil=partial(losing, start=2.5, stop=3.)), "Se perdió la señal"),
    (dict(spoil=partial(losing, start=2.5, stop=3., value=np.nan)), "datos no válidos"),
    (dict(spoil=partial(losing, start=2.5, stop=3., value=1.)), "se saturó"),
    (dict(late=16), "mostró tarde"), (dict(late=9999), "mostró tarde")],
    ids=["bloques", "parada", "ceros", "no finitos", "saturación", "señal tardía", "señal ausente"])
def test_sin_decision_un_fallo_del_audio_descarta_la_toma(voices, prepared, kept, options, message):
    with pytest.raises(lab.TrialError, match=message):
        observe(voices, prepared, VOICE, answers=False, **options)
    assert kept.clean()


@pytest.mark.parametrize(("options", "problem"), [
    (dict(sd={"status": 340}), obs.GAP), (dict(sd={"stop": 340}), obs.STOPPED),
    (dict(spoil=partial(losing, start=5.9, stop=6.5)), inc.BROKEN)], ids=["bloques", "parada", "ceros"])
def test_una_primera_decision_se_conserva_con_su_fallo_posterior(voices, prepared, options, problem):
    take, _, (out,) = observe(voices, prepared, VOICE, **options)
    for name, heard in take.routes.items():
        assert heard.at and heard.problem == problem and obs.outcome(STEP[VOICE], take, name) == obs.HIT
        assert f"y después {problem}" in obs._result(STEP[VOICE], take, name)
    assert not obs.valid(take)
    if problem != obs.STOPPED:
        assert whole(out)  # Perder la entrada no calla a Serena.


def test_perder_un_bloque_no_reanuda_los_detectores(voices, prepared, kept):
    observe(voices, prepared, VOICE, sd={"status": 340})
    assert [len(d.fed) for d in kept.detectors] == [340 - BACKGROUND] * 2


def test_un_fallo_tras_la_frase_no_la_invalida(voices, prepared):
    take, *_ = observe(voices, prepared, ALONE, sd={"status": BACKGROUND + round((eco.PRE + 7.4 + eco.TAIL) * 50) - 3})
    assert obs.valid(take) and {obs.outcome(STEP[ALONE], take, n) for n in obs.ROUTES} == {obs.CLEAN}


def test_un_flujo_que_no_responde_vence(voices, prepared, monkeypatch, kept):
    clock = iter(range(0, 10 ** 6, 5))
    monkeypatch.setattr(obs, "monotonic", lambda: next(clock))

    def silent(sd):
        sd.Stream.return_value.start.side_effect = None
    with pytest.raises(lab.TrialError, match="no respondió"):
        observe(voices, prepared, ALONE, spoil=silent)
    assert kept.clean()


def refusing(sd):
    """Como sounddevice: el fallo al cerrar solo se conoce si se pide."""
    def close(ignore_errors=True):
        if not ignore_errors:
            raise sd.PortAudioError
    sd.Stream.return_value.close.side_effect = close
    return sd


@pytest.fixture
def recorded(monkeypatch, prepared):
    """El micrófono de las dos preparaciones, que guardan la toma completa hasta analizarla."""
    prepared(44100), prepared(48000)  # Antes de anotar, para no contar las suyas.
    kept, stream = [], lab.eco.live._stream

    def spy(*args, **options):
        kept.append(args[7])
        return stream(*args, **options)
    monkeypatch.setattr(lab.eco.live, "_stream", spy)
    return lambda: len(kept) == 1 and not kept[0].any()


@pytest.mark.parametrize("rate", [44100, 48000])
@pytest.mark.parametrize("step", [0, 1])
@pytest.mark.parametrize("case", ["normal", "fallo", "cancelada", "sin respuesta"])
def test_las_preparaciones_confirman_el_cierre(voices, prepared, recorded, monkeypatch, rate, step, case):
    before, phases, cancel = prepared(rate)[:step], [], Event()
    sd, _ = fake([130], rate, gain=.2, cancel=(200, cancel) if case == "cancelada" else None)
    if case != "normal":
        refusing(sd)
    if case == "sin respuesta":
        clock = iter(range(0, 10 ** 6, 5))
        monkeypatch.setattr(lab.eco.live, "monotonic", lambda: next(clock))
        sd.Stream.return_value.start.side_effect = None
    expected = {"fallo": pytest.raises(lab.TrialError, match="no confirmó el cierre"), "sin respuesta": pytest.raises(TimeoutError),
                "cancelada": pytest.raises(InterruptedError)}.get(case)
    if expected:
        with expected:
            run(sd, voices, step, before, cancel=cancel, notify=phases.append)
    else:
        assert run(sd, voices, step, before, notify=phases.append)
    assert ("unclosed" in phases, "analysis" in phases) == ((False, True) if case == "normal" else (True, False))
    assert sd.Stream.return_value.close.call_args_list == [call(ignore_errors=False)]
    assert recorded()


def test_un_flujo_que_sigue_vivo_tras_un_cierre_fallido_no_guarda_audio(voices, recorded, monkeypatch):
    clock, sd = iter(range(0, 10 ** 6, 5)), refusing(fake([130], RATE)[0])
    monkeypatch.setattr(lab.eco.live, "monotonic", lambda: next(clock))
    callback, block = [], np.full((RATE // 50, 1), .1, "float32")

    def begin():
        callback.append(sd.Stream.call_args.kwargs["callback"])
        for _ in range(BACKGROUND + 5):
            callback[0](block + np.random.default_rng(1).normal(size=block.shape) * .01, np.zeros((len(block), 2)), len(block),
                        None, 0)
    sd.Stream.return_value.start.side_effect = begin
    with pytest.raises(TimeoutError):
        run(sd, voices, 0)
    with pytest.raises(sd.CallbackAbort):
        callback[0](block, np.zeros((len(block), 2)), len(block), None, 0)
    assert recorded()


def test_las_practicas_anteriores_cierran_como_siempre(voices, prepared):
    """La 18A.3 no recibe avisos nuevos ni cambia de resultado."""
    phases, sd = [], refusing(fake([130], RATE, gain=.2)[0])
    with patch.dict(sys.modules, {"sounddevice": sd}):
        assert lab.measure(voices, 0, CHOSEN, (), lab.Marks(), Event(), phases.append)
    assert sd.Stream.return_value.close.call_args_list == [call()] and phases[-1] == "analysis" and "unclosed" not in phases


@pytest.mark.parametrize("scenario", [VOICE, obs.LATER])
def test_cancelar_una_evaluacion_con_cierre_fallido_tambien_avisa(voices, prepared, kept, scenario):
    phases, cancel = [], Event()
    with pytest.raises(InterruptedError):
        observe(voices, prepared, scenario, sd={"cancel": (300, cancel)}, cancel=cancel, spoil=refusing, notify=phases.append)
    assert "unclosed" in phases and "analysis" not in phases and kept.clean()


def test_cancelar_no_espera_a_un_flujo_que_no_responde(voices, prepared, kept):
    cancel, _, start = Event(), prepared(RATE), monotonic()

    def silent(sd):
        sd.Stream.return_value.start.side_effect = None
    with pytest.raises(InterruptedError):
        observe(voices, prepared, ALONE, spoil=silent, cancel=cancel, notify=lambda p: p == "background" and cancel.set())
    assert monotonic() - start < 2 and kept.clean()


@pytest.mark.parametrize("scenario", [ALONE, VOICE])
def test_un_cierre_fallido_se_dice_y_no_da_un_control_correcto(voices, prepared, scenario):
    phases = []

    def stubborn(sd):
        sd.Stream.return_value.close.side_effect = RuntimeError
    if scenario == ALONE:
        with pytest.raises(lab.TrialError, match="no confirmó el cierre"):
            observe(voices, prepared, scenario, spoil=stubborn, notify=phases.append)
    else:
        take, sd, _ = observe(voices, prepared, scenario, spoil=stubborn, notify=phases.append)
        assert take.fault == obs.UNCLOSED and take.routes[FAST].at and not obs.valid(take)
        assert sd.Stream.return_value.close.call_args.kwargs == {"ignore_errors": False}
    assert "unclosed" in phases and "analysis" not in phases


@pytest.mark.parametrize("at", [10, 60, 130, 300, 420])
def test_cancelar_en_cualquier_momento_descarta_y_borra(voices, prepared, kept, at):
    cancel = Event()
    with pytest.raises(InterruptedError):
        observe(voices, prepared, VOICE, sd={"cancel": (at, cancel)}, cancel=cancel)
    assert kept.clean()


def test_no_se_borra_un_detector_que_aun_trabaja(voices, prepared, monkeypatch, kept):
    """Al cancelar con el flujo abierto se espera a su hilo. Si no, el bloque en curso volvería a dejar audio."""
    cancel, order, spy = Event(), [], obs.Watched

    class Busy(spy):
        def feed(self, mic, out):
            slow = self.prefix == round(.3 * RATE) and self.blocks == 150
            if slow:
                cancel.set()
                sleep(.3)
            try:
                return super().feed(mic, out)
            finally:
                if slow:
                    order.append("bloque")

        def close(self):
            order.append("borrado")
            super().close()

    def endless(sd):
        play = sd.Stream.return_value.start.side_effect

        def begin():
            sd.Stream.call_args.kwargs["finished_callback"] = lambda: None
            play()
        sd.Stream.return_value.start.side_effect = begin

    monkeypatch.setattr(obs, "Watched", Busy)
    with pytest.raises(InterruptedError):
        observe(voices, prepared, ALONE, cancel=cancel, spoil=endless)
    assert order == ["bloque", "borrado", "borrado"] and kept.clean()


def test_cancelar_al_cerrar_o_antes_de_abrir(voices, prepared, kept):
    cancel = Event()
    with pytest.raises(InterruptedError):
        observe(voices, prepared, VOICE, cancel=cancel, notify=lambda p: p == "analysis" and cancel.set())
    assert kept.clean()
    sd, _ = fake([130], RATE)
    with pytest.raises(InterruptedError):
        run(sd, voices, 3, prepared(RATE), cancel=cancel)
    sd.Stream.assert_not_called()


@pytest.mark.parametrize("step", [0, 3])
def test_python_no_limpia_la_memoria_durante_una_toma(voices, prepared, monkeypatch, step):
    """Detendría la función de audio más de un bloque. Se reanuda siempre, también tras un fallo."""
    during = []
    monkeypatch.setattr(lab, "measure", lambda *_, **__: during.append(gc.isenabled()))
    monkeypatch.setattr(obs, "_observe", lambda *_: during.append(gc.isenabled()) or 1 / 0)
    assert gc.isenabled()
    try:
        run(Mock(), voices, step)
    except ZeroDivisionError:
        assert step
    assert during == [False] and gc.isenabled()


def test_al_terminar_no_queda_audio(voices, prepared, kept):
    observe(voices, prepared, VOICE)
    assert kept.clean() and len(kept.detectors) == 2


def test_un_error_al_abrir_no_deja_hilos_ni_audio(voices, prepared, kept):
    with pytest.raises(OSError):
        observe(voices, prepared, VOICE, spoil=lambda sd: setattr(sd.Stream, "side_effect", OSError))
    assert kept.clean()


def test_equipos_o_formato_distintos_no_abren_nada(voices, prepared):
    sd, _ = fake([130], 48000)
    with pytest.raises(lab.TrialError, match="Reinicia la serie"):
        run(sd, voices, 3, prepared(RATE))
    sd, _ = fake([130], RATE)
    sd.query_devices.return_value = sd.query_devices.return_value[:2]
    with pytest.raises(lab.TrialError, match="No se usó otro equipo"):
        run(sd, voices, 3, prepared(RATE))
    sd.Stream.assert_not_called()


@pytest.mark.parametrize("case", ["vacía", "una muestra", "corta", "silencio", "no finita", "sin tramo"])
@pytest.mark.parametrize("rate", [44100, 48000])
def test_una_salida_sin_voz_se_rechaza_antes_de_buscarla(prepared, rate, case):
    noise = np.random.default_rng(1).normal(size=rate * 9).astype("float32") * .05
    played = {"vacía": noise[:0], "una muestra": noise[:1], "corta": noise[:rate // 2], "silencio": noise * 0,
              "no finita": np.where(np.arange(len(noise)) == 900, np.nan, noise), "sin tramo": noise[:rate]}[case]
    with pytest.raises(lab.TrialError, match="no se preparó bien"):
        obs.timeline(played, rate, prepared(RATE)[0].model)


# Nivel

def matched(gain, frames=400, noise=.02, seed=3):
    """Lo que anota el detector con un eco gain veces el previsto. gain puede cambiar por trama."""
    rng = np.random.default_rng(seed)
    power = rng.uniform(.1, 1, frames)
    return np.stack([gain * power + rng.normal(size=frames) * noise * power ** .5, power], 1).tolist()


@pytest.mark.parametrize("db", [0., -3., -6., 2.])
def test_estima_el_nivel_del_eco_con_su_margen(db):
    found = obs.level(matched(10 ** (db / 20)), 1., 60.)
    assert found.db == pytest.approx(db, abs=.1) and abs(found.db - db) <= found.error < .2
    assert abs(found.change) < .3 and found.seconds == 8
    assert obs.level(matched(1., noise=.2), 1., 60.).error > 3 * found.error


def test_un_cambio_a_mitad_aparece_como_un_segundo_distinto():
    gain = np.where(np.arange(400) < 330, 1., 10 ** (-6 / 20))
    found = obs.level(matched(gain), 1., 60.)
    assert found.change < -4 and abs(found.db) < 1.5


def test_el_nivel_solo_usa_lo_anterior_a_la_primera_senal():
    gain = np.where(np.arange(400) < 100, 1., 3.)
    assert obs.level(matched(gain), 1., 3.).db == pytest.approx(0, abs=.1)
    assert obs.level(matched(gain), 1., 1.4) is None and obs.level([], 1., 3.) is None
    assert obs.level(matched(1.), 3., 1.) is None
    assert obs.level(matched(-1.), 1., 60.) is None and obs.level([(0., 0.)] * 100, 1., 60.) is None


@pytest.mark.parametrize("db", [0., -3., -6.])
def test_un_cambio_de_nivel_en_vivo_queda_a_la_vista(voices, prepared, db):
    """Desde la mitad de la frase. No se afirma que parezca o no una voz: eso lo dicen las rutas."""
    def turned(sd):
        play = sd.Stream.return_value.start.side_effect

        def begin():
            options = sd.Stream.call_args.kwargs
            callback, count = options["callback"], iter(range(10 ** 6))
            options["callback"] = lambda data, *a: callback(data * (10 ** (db / 20) if next(count) > 260 else 1), *a)
            play()
        sd.Stream.return_value.start.side_effect = begin
    take, *_ = observe(voices, prepared, ALONE, spoil=turned)
    assert obs.valid(take) and take.level.seconds > 5
    assert take.level.change == pytest.approx(0, abs=.6) if db == 0 else abs(take.level.change) > 1
    assert take.level.db <= .5


# Puntuación

ON, LAST = .6, 8.


def heard(at=None, problem=None, *, emitted=None, **more):
    first = {} if at is None else dict(ready=at + .02, emitted=emitted or at + .03, shown=(emitted or at + .03) + .02)
    return obs.Heard(at, problem=problem, began=1.1, frames=300, expected=300, lag=(.002, .08, .004), queue=3, **first | more)


def made(step, fast=None, real=None, fault=None, level=None):
    """Una toma con las decisiones dadas. Los números sueltos son segundos."""
    seen = {cue: ON + at for cue, at in obs.cues(step).items()}
    route = [x if isinstance(x, obs.Heard) else heard(x) for x in (fast, real)]
    return obs.Take(ON, LAST, seen, dict(zip(obs.ROUTES, route)), level, fault)


def perfect():
    return [made(i, *[None if s in obs.CONTROLS else ON + obs.cues(i)[SPEAK] + .5] * 2)
            for i, s in enumerate(obs.STEPS[2:], 2)]


@pytest.mark.parametrize(("scenario", "route", "expected"), [
    (ALONE, None, obs.CLEAN), (ALONE, 3., obs.FALSE), (KEYS, 1., obs.FALSE), (VOICE, None, obs.MISSED), (VOICE, 5., obs.HIT),
    (VOICE, 4., obs.EARLY), (VOICE, 4.8, obs.UNSURE), (MIXED, 3.5, obs.TYPING), (MIXED, 2., obs.EARLY),
    (VOICE, heard(7.9, emitted=8.1), obs.TARDY), (VOICE, heard(7.9, emitted=7.99), obs.HIT),
    (ALONE, heard(None, inc.UNALIGNED), obs.UNKNOWN), (ALONE, heard(None, obs.OVERFLOW), obs.UNKNOWN),
    (VOICE, heard(None, obs.CRASHED), obs.UNKNOWN), (VOICE, heard(5., inc.BROKEN), obs.HIT),
    (ALONE, heard(3., inc.BROKEN), obs.FALSE), (obs.START, 1.5, obs.HIT), (obs.LATER, None, obs.MISSED)])
def test_puntua_como_la_18a3_y_exige_avisar_a_tiempo(scenario, route, expected):
    step = STEP[scenario]
    assert obs.outcome(step, made(step, route), FAST) == expected


def test_un_fallo_comun_no_deja_controles_correctos():
    for fault in (obs.UNCLOSED, obs.LATE_CUE):
        assert obs.outcome(2, made(2, None, 3., fault), FAST) == obs.UNKNOWN
        assert obs.outcome(2, made(2, None, 3., fault), REAL) == obs.FALSE


def test_el_objetivo_exige_las_diez_tomas_validas():
    takes = perfect()
    assert obs.ready(takes, FAST) and obs.ready(takes, REAL) and obs.ready(takes[:10], FAST) and not obs.ready(takes[:9], FAST)
    early = [*takes[:10], made(12, heard(None, inc.UNALIGNED)), made(13)]
    assert obs.ready(early, FAST)  # Las tempranas van aparte.
    for i, worse in ((0, made(2, 3.)), (1, made(3, None, 5.)), (1, made(3, heard(5., inc.BROKEN), 5.)),
                     (1, made(3, 5., 5., obs.UNCLOSED)), (1, made(3, heard(7.9, emitted=8.2), 5.)),
                     (0, made(2, heard(None, inc.UNALIGNED)))):
        spoiled = [*takes]
        spoiled[i] = worse
        assert not obs.ready(spoiled, FAST), worse
    assert "300 ms: cumple" in obs._verdict(takes) and "1.5 s: cumple" in obs._verdict(takes)
    assert "incompleta" in obs._verdict(takes[:11])


# Resumen

def history(takes):
    c = eco.Calibration(eco.Model(np.zeros(1), 2000, 0.), -70., -50., 15.)
    return [lab.Fitted(c, 48000), lab.Reference(-46., -62., 15.2), *takes]


def mixed():
    takes = perfect()
    takes[0] = made(2, 3.6, level=obs.Level(-.2, .1, 6., -3.1, .4))
    takes[1] = made(3, None, heard(7.9, emitted=8.3))
    takes[2] = made(4, heard(None, inc.UNALIGNED), level=obs.Level(.3, .2, 1.))
    takes[4] = made(6, heard(5.1, inc.BROKEN), 3.4)
    takes[10] = made(12, heard(None, inc.UNALIGNED), 2.)
    return takes


def test_el_resumen_dice_que_falto_confirmar_el_cierre():
    for n in (0, 1, 5, 14):
        text = obs.summary(history(perfect())[:n], unclosed=True)
        assert "no confirmó el cierre del micrófono" in text and "no confirmó" not in obs.summary(history(perfect())[:n])


def test_el_resumen_completo_separa_rutas_escenarios_y_tiempos():
    text = obs.summary(history(mixed()), {"repetidas": 1, "canceladas": 2, "fallidas": 1}, [(4, "Se perdió audio.")],
                       [(3, "300 ms, omisión; 1.5 s, acierto")])
    for part in (
            "Preparación (no cuenta): Serena 20.0 dB sobre el fondo, la resta quita 15.2 dB",
            "300 ms (candidato): voz normal 1/2, voz suave 2/2, teclado y voz 2/2, Serena sola 1/2 falsos, teclado 0/2 falsos",
            "omisiones 1, no evaluables 1", "por teclado previo 1, tardías 1", "3 · Serena sola · 300 ms: falso corte a 3.00 s",
            "4 · Voz normal · 300 ms: omisión · 1.5 s: aviso tardío a 7.30 s (3.30 tras HABLA)",
            "acierto a 4.50 s (0.50 tras HABLA), y después captura perdida", "no evaluable, sin alineación",
            "Hablar al principio, aparte del objetivo:\n13 · Voz al comienzo · 300 ms: no evaluable, sin alineación · 1.5 s: acierto a",
            "TECLEA de 2.00 a 2.00 s, HABLA de 4.00 a 4.00 s", "muestras listas a 20 ms", "emitido a 30 ms", "pintado a 50 ms",
            "atraso mediano 2 ms, máximo 80. Cola máxima 3 de 50 bloques. Al día al final en 9 de 9 terminadas",
            "Toma 7, teclado y voz: 300 ms, captura perdida",
            "Toma 3, Serena sola: -0.2 dB (±0.1)", "se aparta -3.1 dB (±0.4)",
            "Repetida la 4, voz normal: había dado 300 ms, omisión", "Fallida la 5: Se perdió audio.", "2 canceladas",
            "300 ms: no cumple el objetivo exploratorio de 6/6 con voz y 0/4 falsos cortes. 2 de 10 tomas", "Avisos tardíos: 1",
            "El tiempo desde HABLA incluye tu reacción"):
        assert part in text, part
    assert "\n1 ·" not in text and "\n2 ·" not in text


@pytest.mark.parametrize("n", [0, 1, 2, 7, 13])
def test_la_copia_parcial_diagnostica_sin_adelantar_resultados(n):
    text = obs.summary(history(mixed())[:n], {"repetidas": 1, "canceladas": 2, "fallidas": 1}, [(1, "Se perdió audio.")],
                       [(3, "300 ms, omisión; 1.5 s, acierto")])
    for part in (f"Copia parcial, {n} de 14 tomas", "Serie incompleta. Sin decisión.", "Repetida la 4, voz normal\n"):
        assert part in text, part
    assert ("Ritmo de cada detector" in text) == (n > 2) and ("Toma 5, teclado: 300 ms, sin alineación" in text) == (n > 4)
    for word in ("candidato", "acierto", "corte ", "omisión", "cumple", "HABLA", "/2 falsos", "emitido", "tardí", "Nivel"):
        assert word not in text, word


def test_un_margen_no_se_redondea_a_la_baja():
    assert [obs._up(x) for x in (0., .01, .1, .11)] == ["0.0", "0.1", "0.1", "0.2"]
    assert obs._signed(-.04) == "+0.0" and obs._signed(-.06) == "-0.1"


def test_lo_que_aparece_en_la_copia_parcial_no_depende_de_haber_detectado():
    silent, busy = perfect()[:5], [made(i, 3., 3.) for i in range(2, 7)]
    assert obs.summary(history(silent)) == obs.summary(history(busy))


def test_no_importa_el_nucleo_ni_el_reconocedor_ni_escribe():
    source = Path(obs.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names <= {"numpy", "sounddevice", "gc", "collections", "contextlib", "dataclasses", "threading", "time", "", "capture",
                     "cortes", "interrupcion", "intervencion"}
    assert not any(word in source for word in ("open(", "logging", "print(", ".save"))
