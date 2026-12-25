"""Práctica 18B.1 con equipo, sala y Silero simulados. Ninguna prueba abre el audio real ni carga modelos."""
import ast
import gc
from pathlib import Path
import sys
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("av")
from alfred.voice import eco, incremental as inc, intervencion as lab, observacion as obs, parada
from alfred.voice.intervencion import ALONE, KEYS, MIXED, SOFT, SPEAK, TYPE, VOICE
from alfred.voice.interrupcion import BACKGROUND
from .test_cortes import CHOSEN
from .test_eco import fake
from .test_intervencion import RATE, person, serena, typing
from .test_practica18a4 import Vad

STEP = {s: parada.STEPS.index(s) for s in parada.STEPS}
RATES = 44100, 48000
ON, LAST = 1., 8.
Cut = parada.Cut


@pytest.fixture(scope="module")
def voices():
    clips = {n: serena(20 + i) for i, n in enumerate(lab.PHRASES)}
    return parada.Voice(clips, RATE, Vad(), {n: eco._spoken(eco._high(c))[0] / RATE for n, c in clips.items()})


def run(sd, voices, step, prepared=(), marks=None, cancel=None, notify=None):
    with patch.dict(sys.modules, {"sounddevice": sd}):
        return parada.measure(voices, step, CHOSEN, prepared, marks or obs.Marks(), cancel or Event(), notify or Mock())


@pytest.fixture(scope="module")
def prepared(voices):
    done = {}

    def at(rate):
        if rate not in done:
            sd, _ = fake([130, 118], rate, gain=.2)
            first = run(sd, voices, 0)
            done[rate] = first, run(sd, voices, 1, (first,))
        return done[rate]
    return at


@pytest.fixture
def seen(monkeypatch):
    """Lo que crea cada toma: petición, cola y detector."""
    kept = SimpleNamespace(cuts=[], lines=[], detectors=[])

    def spy(owner, name, store):
        real = getattr(owner, name)

        def make(*args, **options):
            store.append(real(*args, **options))
            if name == "Watched":
                watch(store[-1], options)
            return store[-1]
        monkeypatch.setattr(owner, name, make)

    def watch(detector, options):
        detector.options, detector.done = options, 0

        def feed(*blocks):
            found = type(detector).feed(detector, *blocks)
            detector.done += 1
            return found
        detector.feed = feed

    spy(parada, "Cut", kept.cuts), spy(obs, "Line", kept.lines), spy(obs, "Watched", kept.detectors)
    kept.clean = lambda: bool(kept.lines) and not any(x.blocks.any() for x in kept.lines) and all(
        d.status is None and not any(x.any() for x in (d.mic.data, d.played.data, d.window, d.inputs[1].past, d.silero.input))
        for d in kept.detectors)
    return kept


class Device:
    """Un equipo con hilo propio y cola de salida. Entrega cada bloque cuando el detector ya atendió el anterior.

    Como MME, al abortar desde la función de audio la cola sigue sonando hasta que alguien cierra. queue son los bloques
    entregados que aún no suenan. Con free no espera a que se pida el corte después de decidir.
    """
    CALLS = 600

    def __init__(self, seen, rate, *, queue=4, delay=121, extra=None, gain=None, status=None, dies=None, stalls=False,
                 refuses=False, free=False):
        self.sd, _ = fake([], rate)
        self.seen, self.rate, self.size, self.queue = seen, rate, rate // 50, queue
        self.late, self.extra, self.gain = round(delay * rate / 1000), extra, gain
        self.status, self.dies, self.stalls, self.refuses, self.free = status, dies, stalls, refuses, free
        self.given, self.sounded, self.calls = [], 0, 0
        self.stop, self.thread = Event(), Thread(target=self.work, daemon=True)
        self.sd.Stream.return_value = Mock(latency=(.03, queue / 50), start=self.thread.start, close=Mock(side_effect=self.close))

    def work(self):
        options, size = self.sd.Stream.call_args.kwargs, self.size
        assert options["blocksize"] == size
        out, rng = np.zeros((self.CALLS * size, 2), "float32"), np.random.default_rng(9)
        try:
            for i in range(self.CALLS):
                now = i - BACKGROUND + 1
                self.follow(now)
                if self.stop.is_set() or i == self.dies:
                    break
                if self.stalls and self.seen.cuts[-1].asked:
                    self.stop.wait(5)  # El equipo no vuelve a llamar: solo cerrar lo calla.
                    break
                a = i * size
                echo = out[max(0, a - self.late):max(0, a - self.late + size), 0]
                block = rng.normal(size=size) * .0005
                block[size - len(echo):] += .06 * echo
                if self.extra:
                    block += self.extra(now)
                if self.gain:
                    block *= self.gain(now)
                self.calls += 1
                try:
                    options["callback"](np.clip(block, -1, 1).astype("float32")[:, None], out[a:a + size], size, None,
                                        self.status == now)
                finally:
                    self.given.append(out[a:a + size].copy())
                    self.sounded = max(0, len(self.given) - self.queue)
        except self.sd.CallbackStop:
            self.sounded = len(self.given)
        except self.sd.CallbackAbort:
            pass
        options["finished_callback"]()

    def follow(self, now):
        """El ritmo real, sin esperas: el detector ya vio lo captado o ha terminado."""
        limit = monotonic() + 5
        while self.seen.detectors and monotonic() < limit and not self.stop.is_set():
            d = self.seen.detectors[-1]
            if d.combined and (self.free or self.seen.cuts[-1].asked) or self.seen.lines[-1].fault or d.failed or \
                    d.status in (inc.FINISHED, None) or not d.combined and d.done >= now - 1:
                break
            sleep(.0002)

    def close(self, ignore_errors=True):
        self.stop.set()
        self.thread.join()
        if self.refuses and not ignore_errors:
            raise self.sd.PortAudioError

    @property
    def out(self):
        return np.concatenate(self.given)[BACKGROUND * self.size:]


def acting(voices, step, marks, rate=RATE, *, wait=20, late=0, answers=True, burst=None, then=None):
    """La pantalla y la persona. Responde wait tramas tras la señal. burst es una voz a esos segundos de Serena."""
    size, onset = rate // 50, eco.PRE + voices.starts[parada.phrase(step)]
    due = {c: round((onset + t) * 50) for c, t in obs.signals(parada.STEPS[step]).items()}
    words = np.interp(np.arange(size * 50) / rate, np.arange(RATE) / RATE, person(RATE))
    if parada.STEPS[step] == SOFT:
        words = words * 10 ** (-12 / 20)

    def said(now, at):
        return words[(now - at) * size:][:size] if at <= now < at + 50 else np.zeros(size)

    def extra(now):
        block = np.zeros(size)
        for cue, at in due.items():
            if now == at + 1 + late:
                marks.show(cue)
            if cue == TYPE and now >= at + wait:
                block += typing(size, seed=now)
            elif cue == SPEAK and answers:
                block += said(now, at + wait)
        if burst is not None:
            block += said(now, round((onset + burst) * 50))
        if then:
            then(now)
        return block
    return extra


def talk(voices, prepared, seen, scenario, *, rate=RATE, notify=None, cancel=None, device=None, **how):
    """Una toma. Devuelve (toma o fallo, equipo)."""
    step, marks = STEP[scenario], obs.Marks()
    d = Device(seen, rate, extra=acting(voices, step, marks, rate, **how), **(device or {}))
    try:
        return run(d.sd, voices, step, prepared(rate), marks, cancel, notify), d
    except (lab.TrialError, InterruptedError) as exc:
        return exc, d


def phrase(voices, step, d):
    with patch.dict(sys.modules, {"sounddevice": d.sd}):
        return eco.located(d.sd, voices.clips[parada.phrase(step)], RATE, CHOSEN)[0]


def whole(voices, step, d):
    played = phrase(voices, step, d)
    return np.array_equal(d.out[:, 0], played) and np.array_equal(d.out[:, 0], d.out[:, 1])


# Protocolo

def test_diez_tomas_con_seis_principales_y_dos_tempranas(voices):
    assert len(parada.STEPS) == 10 and (parada.HITS, parada.CLEANS) == (3, 3)
    assert sorted(parada.MAIN) == sorted([ALONE, ALONE, KEYS, VOICE, SOFT, MIXED])
    assert all(a != b for a, b in zip(parada.STEPS, parada.STEPS[1:]))
    assert [parada.phrase(i) for i in range(2)] == ["calibración", "referencia"]
    assert len({parada.phrase(i) for i in range(10)}) == 5
    assert obs.signals(MIXED) == {TYPE: 2., SPEAK: 4.} and obs.signals(obs.START) == {SPEAK: 0.} and parada.ALIGN == .3
    assert voices.seconds(9) == pytest.approx(eco.PRE + 7.4 + eco.TAIL)


# El corte

@pytest.mark.parametrize("rate", RATES)
@pytest.mark.parametrize("scenario", [VOICE, SOFT, MIXED])
def test_una_voz_calla_a_serena_y_no_se_entrega_mas(voices, prepared, seen, rate, scenario):
    phases, step = [], STEP[scenario]
    take, d = talk(voices, prepared, seen, scenario, rate=rate, notify=phases.append)
    assert parada.outcome(step, take) == parada.HIT and parada.valid(take) and take.cut
    given, played = round(take.stop.given * rate), phrase(voices, step, d)
    # Se entregó el principio exacto de la frase. En la llamada que atiende el corte, silencio, y ninguna más.
    assert np.array_equal(d.out[:given, 0], played[:given]) and not d.out[given:].any() and len(d.out) <= given + d.size
    assert np.abs(played[given:]).max() > .01
    # El detector no recibió bloques posteriores: pidió el corte con el que decidió.
    assert given == round(take.heard.ready * 50) * d.size and take.heard.at < take.stop.given < take.last - 1
    assert 0 <= take.stop.attended <= take.stop.closed and take.stop.latency == pytest.approx(.08)
    assert d.sd.Stream.return_value.close.call_args_list == [call(ignore_errors=False)] and d.sd.Stream.call_count == 1
    assert phases.count("analysis") == 1 and not {"unclosed", "closing"} & {p for p in phases if isinstance(p, str)} and seen.clean()


@pytest.mark.parametrize("rate", RATES)
@pytest.mark.parametrize("scenario", [ALONE, KEYS])
def test_sin_voz_serena_termina_intacta(voices, prepared, seen, rate, scenario):
    take, d = talk(voices, prepared, seen, scenario, rate=rate)
    assert parada.outcome(STEP[scenario], take) == parada.CLEAN and parada.valid(take) and take.stop is None and not take.cut
    assert whole(voices, STEP[scenario], d) and d.sounded == len(d.given)
    assert take.heard.frames == take.heard.expected > 200 and seen.clean() and seen.cuts[0].asked is None


@pytest.mark.parametrize("queue", [1, 5, 12])
def test_lo_que_estaba_en_cola_se_descarta(voices, prepared, seen, queue):
    take, d = talk(voices, prepared, seen, VOICE, device={"queue": queue})
    given = BACKGROUND + round(take.stop.given * 50)
    assert take.cut and d.sounded <= given + 1 - queue and len(d.given) <= given + 1


def test_el_corte_no_espera_a_otra_llamada_del_equipo(voices, prepared, seen):
    """El hilo de audio cierra aunque la función de audio no vuelva a ejecutarse."""
    take, d = talk(voices, prepared, seen, VOICE, device={"stalls": True})
    assert take.cut and parada.valid(take) and parada.outcome(STEP[VOICE], take) == parada.HIT
    assert take.stop.closed < 1 and len(d.given) == BACKGROUND + round(take.stop.given * 50)


def test_pide_el_corte_una_vez_y_antes_de_avisar_a_la_pantalla(voices, prepared, seen, monkeypatch):
    asked, wake, request = [], [], Cut.request
    monkeypatch.setattr(Cut, "request", lambda self: wake.append(1) or request(self))
    talk(voices, prepared, seen, VOICE,
         notify=lambda p: isinstance(p, tuple) and p[2] == obs.DETECTED and asked.append(seen.cuts[0].asked))
    assert len(asked) == len(wake) == 1 and asked[0] is not None


def test_el_detector_no_conoce_el_escenario_y_decide_como_la_18a4(voices, prepared, seen):
    fed, feed = [], inc.Detector.feed
    with patch.object(inc.Detector, "feed", lambda self, mic, out: fed.append((mic.copy(), out.copy())) or feed(self, mic, out)):
        take, _ = talk(voices, prepared, seen, MIXED)
    assert set(seen.detectors[0].options) == {"align", "stop"}
    first, reference = prepared(RATE)
    plain = inc.Detector(first.model, reference.rest, RATE, inc.Silero(Vad()), **seen.detectors[0].options)
    found = [plain.feed(*blocks) for blocks in fed]
    assert not any(found[:-1]) and (found[-1].at, found[-1].ready) == (take.heard.at, take.heard.ready)


@pytest.mark.parametrize("scenario", [obs.START, obs.LATER])
@pytest.mark.parametrize("wait", [2, 20])
def test_hablar_al_principio_corta_o_queda_sin_evaluar(voices, prepared, seen, scenario, wait):
    take, d = talk(voices, prepared, seen, scenario, wait=wait)
    kind = parada.outcome(STEP[scenario], take)
    assert kind in (parada.HIT, parada.UNSURE, parada.MISSED, parada.UNKNOWN)
    assert take.cut or whole(voices, STEP[scenario], d)
    assert (kind == parada.UNKNOWN) == (take.heard.problem == inc.UNALIGNED)


# Lo que ocurre antes, en el límite y tarde

@pytest.mark.parametrize(("scenario", "burst", "expected"), [(VOICE, 2.5, parada.EARLY), (MIXED, 1., parada.EARLY),
                                                           (MIXED, 2.9, parada.TYPING), (KEYS, 3.5, parada.FALSE),
                                                           (ALONE, 3., parada.FALSE)])
def test_un_corte_previo_es_falso_y_no_exige_la_senal_que_faltaba(voices, prepared, seen, scenario, burst, expected):
    take, _ = talk(voices, prepared, seen, scenario, burst=burst)
    assert parada.outcome(STEP[scenario], take) == expected and take.cut and SPEAK not in take.seen
    assert parada.valid(take) and take.fault is None


def test_una_voz_en_el_limite_de_la_senal_es_ambigua(voices, prepared, seen):
    take, _ = talk(voices, prepared, seen, VOICE, wait=-3, late=0)
    assert SPEAK in take.seen and parada.outcome(STEP[VOICE], take) == parada.UNSURE and take.cut


@pytest.mark.parametrize("late", [10, 25])
def test_una_senal_tardia_se_descarta_o_consta(voices, prepared, seen, late):
    """Hasta 0.3 s vale. Con más, la toma se repite si nadie decidió y consta si hubo corte."""
    heard, _ = talk(voices, prepared, seen, VOICE, late=late, wait=40)
    silent, d = talk(voices, prepared, seen, VOICE, late=late, answers=False)
    if late == 10:
        assert parada.valid(heard) and parada.outcome(STEP[VOICE], silent) == parada.MISSED
    else:
        assert heard.cut and heard.fault == obs.LATE_CUE and not parada.valid(heard)
        assert isinstance(silent, lab.TrialError) and "tarde la señal" in str(silent)
    assert whole(voices, STEP[VOICE], d)


def test_la_senal_que_vencia_al_cortar_no_se_exige(voices, prepared, seen):
    """La pantalla tenía aún 0.3 s para mostrarla cuando Serena se calló."""
    take, _ = talk(voices, prepared, seen, VOICE, burst=3.95, late=15)
    assert take.cut and SPEAK not in take.seen and take.fault is None
    assert take.stop.given > eco.PRE + voices.starts["ronda 1"] + 4.02  # Ya había vencido.
    assert parada.outcome(STEP[VOICE], take) == parada.EARLY


def waiting(monkeypatch, until):
    """El detector ya decidió, pero no llega a pedir el corte hasta que se cumple until."""
    decided = parada.Cutter.decided

    def slow(self):
        limit = monotonic() + 5
        while not until(self) and monotonic() < limit:
            sleep(.0002)
        return decided(self)

    monkeypatch.setattr(parada.Cutter, "decided", slow)


def test_una_deteccion_tras_el_final_no_tiene_efecto(voices, prepared, seen, monkeypatch):
    waiting(monkeypatch, lambda route: route.cut.over)
    take, d = talk(voices, prepared, seen, VOICE, device={"free": True})
    assert take.heard.at and take.stop is None and not take.cut and whole(voices, STEP[VOICE], d)
    assert parada.outcome(STEP[VOICE], take) == parada.LATE and "sin nada que cortar" in parada.told(STEP[VOICE], take)


def test_un_corte_con_toda_la_voz_entregada_no_cuenta(voices, prepared, seen, monkeypatch):
    """La petición llega durante el silencio final. Se atiende, pero no había voz que callar."""
    waiting(monkeypatch, lambda route: route.line.count >= 408)
    take, d = talk(voices, prepared, seen, VOICE, device={"free": True}, then=lambda now: now > 408 and seen.cuts[0].wake.wait(5))
    assert take.stop and take.stop.given >= take.last and not take.cut
    assert parada.outcome(STEP[VOICE], take) == parada.LATE and not parada.ready([take] * 6)


# Cancelación

def test_esc_a_la_vez_que_el_corte_es_una_cancelacion(voices, prepared, seen):
    cancel, phases = Event(), []

    def notify(phase):
        phases.append(phase)
        if isinstance(phase, tuple) and phase[2] == obs.DETECTED:
            cancel.set()

    take, d = talk(voices, prepared, seen, VOICE, cancel=cancel, notify=notify)
    assert isinstance(take, InterruptedError) and seen.clean() and seen.cuts[0].asked
    assert d.sd.Stream.return_value.close.call_count == 1


def test_esc_antes_no_deja_pedir_ni_entregar(voices, prepared, seen):
    cancel = Event()
    take, d = talk(voices, prepared, seen, VOICE, cancel=cancel, then=lambda now: now == 100 and cancel.set())
    assert isinstance(take, InterruptedError) and seen.clean() and seen.cuts[0].asked is None
    assert d.out[98 * d.size:99 * d.size].any() and not d.out[99 * d.size:].any() and len(d.given) == BACKGROUND + 100


def test_una_peticion_atrasada_no_alcanza_a_la_toma_siguiente(voices, prepared, seen):
    first, _ = talk(voices, prepared, seen, VOICE)
    old = seen.cuts[0]

    def then(now):
        if now == 150:
            old.request(), old.wake.set(), old.finish()

    take, d = talk(voices, prepared, seen, ALONE, then=then)
    assert first.cut and take.stop is None and parada.outcome(STEP[ALONE], take) == parada.CLEAN
    assert whole(voices, STEP[ALONE], d) and seen.cuts[1] is not old  # Empieza en silencio y con su propia frase.


# Fallos

def test_sin_alineacion_serena_termina_y_no_se_evalua(voices, prepared, seen, monkeypatch):
    monkeypatch.setattr(eco, "_lag", lambda *_: None)
    take, d = talk(voices, prepared, seen, VOICE)
    assert take.heard.problem == inc.UNALIGNED and take.stop is None and whole(voices, STEP[VOICE], d)
    assert parada.outcome(STEP[VOICE], take) == parada.UNKNOWN and not parada.valid(take) and take.level is None
    assert "Serena terminó" in parada.told(STEP[VOICE], take)


@pytest.mark.parametrize("bad", ["excepción", "Silero"])
def test_un_detector_averiado_no_corta_ni_cuenta(voices, prepared, seen, monkeypatch, bad):
    feed = inc.Detector.feed

    def broken(self, mic, out):
        if self.blocks == 150:
            if bad == "excepción":
                self.status = inc.UNHEARD  # Para que el equipo simulado no lo espere.
                raise MemoryError
            self.silero.session = SimpleNamespace(run=lambda *_: [np.array([np.nan]), *self.silero.memory])
        return feed(self, mic, out)

    monkeypatch.setattr(inc.Detector, "feed", broken)
    take, d = talk(voices, prepared, seen, VOICE)
    assert take.heard.problem == (obs.CRASHED if bad == "excepción" else inc.UNHEARD)
    assert parada.outcome(STEP[VOICE], take) == parada.UNKNOWN and whole(voices, STEP[VOICE], d) and seen.clean()


def test_audio_perdido_antes_de_decidir_se_descarta(voices, prepared, seen):
    take, d = talk(voices, prepared, seen, VOICE, device={"status": 100})
    assert isinstance(take, lab.TrialError) and "Se perdió audio" in str(take) and seen.cuts[0].asked is None
    assert whole(voices, STEP[VOICE], d) and seen.clean()


def test_un_corte_con_audio_perdido_consta_y_no_vale(voices, prepared, seen, monkeypatch):
    """La pérdida llega después del bloque que decide y antes de atender el corte."""
    waiting(monkeypatch, lambda route: route.line.fault)
    at = round((eco.PRE + voices.starts["ronda 1"] + 4.) * 50) + 60
    take, _ = talk(voices, prepared, seen, VOICE, device={"status": at, "free": True},
                   then=lambda now: now > at and seen.cuts[0].wake.wait(5))
    assert take.cut and take.fault == obs.GAP and not parada.valid(take)
    assert parada.outcome(STEP[VOICE], take) == parada.HIT and "audio perdido" in parada.told(STEP[VOICE], take)


def test_un_equipo_que_se_para_no_es_un_corte(voices, prepared, seen):
    take, _ = talk(voices, prepared, seen, VOICE, device={"dies": 200})
    assert isinstance(take, lab.TrialError) and "se detuvo antes de tiempo" in str(take)
    assert seen.cuts[0].over and seen.cuts[0].attended is None and seen.clean()


def test_un_equipo_parado_con_deteccion_posterior_tampoco(voices, prepared, seen, monkeypatch):
    """El detector decide con lo último captado cuando el flujo ya había muerto."""
    waiting(monkeypatch, lambda route: route.cut.over)
    take, _ = talk(voices, prepared, seen, VOICE, device={"dies": BACKGROUND + 300, "free": True})
    assert take.stop is None and take.fault == obs.STOPPED and not take.cut and not parada.valid(take)
    assert parada.outcome(STEP[VOICE], take) == parada.LATE


@pytest.mark.parametrize("case", ["corte", "control", "cancelada"])
def test_un_cierre_sin_confirmar_consta_siempre(voices, prepared, seen, case):
    phases, cancel = [], Event()
    how = {"then": lambda now: now == 100 and cancel.set()} if case == "cancelada" else {}
    take, _ = talk(voices, prepared, seen, ALONE if case == "control" else VOICE, device={"refuses": True}, cancel=cancel,
                   notify=phases.append, **how)
    assert "unclosed" in phases and "analysis" not in phases and seen.clean()
    if case == "corte":
        assert take.cut and take.fault == obs.UNCLOSED and take.stop.closed is None and not parada.valid(take)
    else:
        assert isinstance(take, lab.TrialError if case == "control" else InterruptedError)


@pytest.mark.parametrize("step", [0, 1])
@pytest.mark.parametrize("cancelled", [False, True])
def test_las_preparaciones_no_cortan_y_confirman_el_cierre(voices, prepared, seen, step, cancelled):
    phases, cancel = [], Event()
    sd, _ = fake([130], RATE, gain=.2, cancel=(200, cancel) if cancelled else None)

    def close(ignore_errors=True):
        if not ignore_errors:
            raise sd.PortAudioError
    sd.Stream.return_value.close.side_effect = close
    with pytest.raises(InterruptedError if cancelled else lab.TrialError):
        run(sd, voices, step, prepared(RATE)[:step], cancel=cancel, notify=phases.append)
    assert "unclosed" in phases and "analysis" not in phases and not seen.cuts and not seen.detectors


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


@pytest.mark.parametrize("step", [0, 3])
def test_python_no_limpia_la_memoria_durante_una_toma(voices, monkeypatch, step):
    during = []
    monkeypatch.setattr(lab, "measure", lambda *_, **__: during.append(gc.isenabled()))
    monkeypatch.setattr(parada, "_talk", lambda *_: during.append(gc.isenabled()))
    run(Mock(), voices, step)
    assert during == [False] and gc.isenabled()


def test_un_cambio_de_ganancia_puede_cortar_sin_que_nadie_hable(voices, prepared, seen):
    """Riesgo conocido de la 18A.3, sin corregir. Al bajar la ganancia la resta deja a Serena en el residuo."""
    at = round((eco.PRE + voices.starts["ronda 1"] + 4.42) * 50)
    take, _ = talk(voices, prepared, seen, ALONE, device={"gain": lambda now: 10 ** (-6 / 20) if now >= at else 1.})
    assert parada.outcome(STEP[ALONE], take) == parada.FALSE and take.cut and take.heard.at > at / 50
    assert not parada.ready([take] * 6)


def test_la_18a5_sigue_sin_cortar(voices, prepared, monkeypatch):
    calls = []
    monkeypatch.setattr(obs, "play", lambda *args, **options: calls.append((args, options)) or True)
    sd, _ = fake([130], RATE)
    with patch.dict(sys.modules, {"sounddevice": sd}):
        with pytest.raises(lab.TrialError):
            obs.measure(obs.Voice(**vars(voices)), 2, CHOSEN, prepared(RATE), obs.Marks(), Event(), Mock())
    assert len(calls) == 1 and len(calls[0][0]) == 10 and not calls[0][1]


# La petición

def test_la_peticion_se_hace_una_vez_y_no_se_retira():
    cut = parada.Cut()
    assert not cut.attend(5) and cut.result(10) is None
    cut.request()
    first = cut.asked
    cut.request(), cut.finish()
    assert cut.asked == first and cut.wake.is_set() and not cut.over
    assert cut.attend(50) and cut.attend(90) and cut.pos == 50
    cut.shut(90, SimpleNamespace(latency=(.1, .2)), True)
    stop = cut.result(10)
    assert (stop.given, stop.latency) == (5., .2) and 0 <= stop.attended <= stop.closed


def test_si_el_flujo_muere_mientras_se_pide_no_es_un_corte():
    cut = parada.Cut()
    cut.request()
    cut.over = True  # finish miró justo antes de que se anotara la petición.
    assert not cut.attend(5) and cut.result(10) is None


def test_terminado_el_flujo_no_se_atiende_nada():
    cut = parada.Cut()
    cut.finish(), cut.request()
    cut.shut(100, SimpleNamespace(), True)
    assert cut.over and cut.asked is None and cut.result(10) is None and cut.latency is None


# Puntuación y resumen

def made(step, at=None, problem=None, *, fault=None, given=None, cues=None, level=None):
    shown = {c: ON + t for c, t in obs.signals(parada.STEPS[step]).items()} if cues is None else cues
    first = {} if at is None else dict(ready=at + .02, emitted=at + .03)
    heard = obs.Heard(at, problem=problem, began=1.4, frames=300, expected=300, lag=(.002, .04, .004), queue=2, **first)
    stop = None if at is None else parada.Stop(at + .04 if given is None else given, .004, .03, .09)
    return parada.Take(ON, LAST, shown, heard, stop, level, fault)


def perfect():
    return [made(i, None if s in lab.CONTROLS else ON + obs.signals(s)[SPEAK] + .6) for i, s in enumerate(parada.STEPS[2:], 2)]


def history(takes):
    c = eco.Calibration(eco.Model(np.zeros(1), 2000, 0.), -70., -50., 15.)
    return [lab.Fitted(c, 48000), lab.Reference(-46., -62., 15.2), *takes]


@pytest.mark.parametrize(("scenario", "take", "expected"), [
    (ALONE, {}, parada.CLEAN), (ALONE, dict(at=3.), parada.FALSE), (KEYS, dict(at=1.5), parada.FALSE),
    (VOICE, {}, parada.MISSED), (VOICE, dict(at=5.5), parada.HIT), (VOICE, dict(at=5.05), parada.UNSURE),
    (VOICE, dict(at=5.5, given=8.), parada.LATE), (VOICE, dict(at=5.5, given=7.99), parada.HIT),
    (VOICE, dict(at=4., cues={}), parada.EARLY), (MIXED, dict(at=4., cues={TYPE: 3.}), parada.TYPING),
    (MIXED, dict(at=2.5, cues={}), parada.EARLY), (ALONE, dict(problem=inc.UNALIGNED), parada.UNKNOWN),
    (ALONE, dict(at=7.9, given=8.2), parada.FALSE), (obs.START, dict(at=1.6), parada.HIT)])
def test_puntua_por_separado_deteccion_y_efecto(scenario, take, expected):
    assert parada.outcome(STEP[scenario], made(STEP[scenario], **take)) == expected


def test_el_objetivo_exige_tres_cortes_utiles_y_ningun_falso():
    assert parada.ready(perfect()) and not parada.ready(perfect()[:5]) and not parada.ready([])
    for i, bad in ((0, made(2, 4.)), (1, made(3)), (1, made(3, 5.6, given=8.)), (1, made(3, 5.6, fault=obs.UNCLOSED)),
                   (2, made(4, problem=inc.UNALIGNED)), (5, made(7, 4., cues={TYPE: 3.}))):
        takes = perfect()
        takes[i] = bad
        assert not parada.ready(takes) and "No cumple" in parada.summary(history(takes))
    takes = perfect()
    takes[6] = takes[7] = made(8)  # Las tempranas van aparte.
    assert parada.ready(takes)


def test_el_resumen_separa_lo_registrado_y_lo_oido():
    takes = perfect()
    takes[0] = made(2, 4., level=obs.Level(-3., .2, 2.))
    takes[3] = made(5, 5.7, given=8.1)
    takes[5] = made(7, 4., cues={TYPE: 3.})
    takes[6] = made(8, problem=inc.UNALIGNED)
    felt = {2: parada.CLICK, 3: parada.SMOOTH, 4: parada.WHOLE, 5: parada.SLOW, 7: parada.WHOLE, 8: parada.DOUBT}
    text = parada.summary(history(takes), felt, {"repetidas": 1}, [(4, "Se perdió audio.")], [(3, "omisión")])
    lines = text.split("\n")

    def after(start):
        i = next(i for i, x in enumerate(lines) if x.startswith(start))
        return lines[i], lines[i + 1].strip()

    assert "1/3 cortes útiles con voz, 1/3 falsos cortes en controles" in text
    assert after("3 ·") == ("3 · Serena sola · falso corte · detección a 3.00 s · quedaban 4.0 s de voz", "Oíste: con chasquido")
    assert after("4 ·")[0].startswith("4 · Voz normal · corte útil · detección a 4.60 s (0.60 tras HABLA)")
    assert "sin nada que cortar" in after("6 ·")[0] and "falso corte durante el teclado previo" in after("8 ·")[0]
    assert after("7 ·") == ("7 · Serena sola · sin corte, Serena terminó", "Oíste: sin respuesta")
    assert "no evaluable, sin alineación" in after("9 ·")[0]
    assert "no coinciden en: 6, 8" in text  # El 6 no cortó y se oyó un corte. El 8 cortó y no se oyó.
    assert "Repetida la 4, voz normal: había dado omisión" in text and "Fallida la 5: Se perdió audio." in text
    assert "Nada de esto mide cuándo se callan las bocinas" in text and "No cumple" in text and "-3.0" in text
    assert "Suma muestras y reloj" in text and "Cola de salida que anuncia el equipo: 90 ms" in text


def head(takes):
    lines = parada.summary(history(takes)).split("\n")
    return next(x for x in lines if x.startswith("Principal")), next(x for x in lines if "umple el objetivo" in x)


def test_la_cabecera_no_cuenta_un_corte_con_fallo():
    """Audio perdido tras detectar en la toma 4. La detección y el fallo constan, pero solo valen dos cortes."""
    takes = perfect()
    takes[1] = made(3, 5.6, fault=obs.GAP)
    top, verdict = head(takes)
    assert top == ("Principal, 6 tomas: 2/3 cortes útiles con voz, 0/3 falsos cortes en controles · 1 corte con un fallo, que no "
                   "cuenta")
    assert verdict.startswith("No cumple") and "1 de 6 tomas tuvo un fallo y no vale" in verdict
    line = next(x for x in parada.summary(history(takes)).split("\n") if x.startswith("4 ·"))
    assert "corte con un fallo" in line and "corte útil" not in line
    assert "detección a 4.60 s (0.60 tras HABLA)" in line and line.endswith("y además audio perdido")
    takes[3] = made(5, 5.6, fault=obs.UNCLOSED)
    top, verdict = head(takes)
    assert "1/3 cortes útiles" in top and "2 cortes con un fallo, que no cuentan" in top and "2 de 6 tomas tuvieron" in verdict


@pytest.mark.parametrize(("i", "bad", "good", "false"), [
    (2, dict(problem=inc.UNALIGNED), 3, 0), (0, dict(at=4.), 3, 1), (0, dict(at=4., fault=obs.GAP), 3, 1), (1, {}, 2, 0),
    (1, dict(problem=inc.UNALIGNED), 2, 0), (1, dict(at=5.05), 2, 0), (1, dict(at=5.6, given=8.), 2, 0),
    (1, dict(at=5.6, fault=obs.LATE_CUE), 2, 0), (None, {}, 3, 0)])
def test_la_cabecera_y_el_veredicto_no_se_contradicen(i, bad, good, false):
    takes = perfect()
    if i is not None:
        takes[i] = made(i + 2, **bad)
    top, verdict = head(takes)
    assert f"{good}/3 cortes útiles con voz, {false}/3 falsos" in top
    clean = top.endswith("3/3 cortes útiles con voz, 0/3 falsos cortes en controles")
    assert clean == verdict.startswith("Cumple") == parada.ready(takes) == (i is None)
    assert ("1 no evaluable" in top) == (bad.get("problem") is not None)


def test_un_fallo_en_las_tempranas_no_cambia_la_cabecera():
    takes = perfect()
    takes[7] = made(9, 2.4, fault=obs.GAP)
    top, verdict = head(takes)
    assert top.endswith("3/3 cortes útiles con voz, 0/3 falsos cortes en controles") and verdict.startswith("Cumple")


def test_sin_la_ultima_respuesta_no_hay_balance():
    takes = perfect()
    text = parada.summary(history(takes), {2: parada.CLICK}, None, (), [(4, "falso corte")], pending=True)
    assert "Copia parcial, 10 de 10" in text and "falta decir cómo sonó la última" in text
    assert not any(w in text for w in ("falso corte", "corte útil", "Oíste", "umple", "sin respuesta", "Tiempos de", "Nivel"))


def test_la_copia_parcial_no_adelanta_resultados():
    takes = perfect()[:4]
    takes[1] = made(3, problem=inc.UNALIGNED)
    text = parada.summary(history(takes), {2: parada.CLICK}, None, (), [(4, "falso corte")], unclosed=True)
    assert "Copia parcial, 6 de 10" in text and "Toma 4, voz normal, con un fallo: sin alineación" in text
    assert not any(w in text for w in ("falso corte", "corte útil", "Oíste", "chasquido", "omisión", "umple"))
    assert "no confirmó el cierre" in text and parada.summary([]).endswith("Sin decisión.")


def test_lo_oido_no_cambia_lo_registrado():
    for felt in parada.FELT:
        text = parada.summary(history(perfect()), dict.fromkeys(range(2, 10), felt))
        assert "Cumple el objetivo" in text and "3/3 cortes útiles con voz, 0/3" in text
    assert not any(parada.disagree(t, parada.DOUBT) for t in (made(3), made(3, 5.6)))
    assert not parada.disagree(made(3, 5.6), None) and not parada.disagree(made(3), parada.WHOLE)
    assert parada.disagree(made(3), parada.SMOOTH) and parada.disagree(made(3, 5.6), parada.WHOLE)


def test_no_importa_el_nucleo_ni_el_reconocedor_ni_escribe():
    source = Path(parada.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names <= {"dataclasses", "threading", "time", "numpy", "sounddevice", "", "capture", "cortes", "intervencion",
                     "observacion"}
    assert not any(w in source for w in ("open(", "print(", "logging", "write"))
