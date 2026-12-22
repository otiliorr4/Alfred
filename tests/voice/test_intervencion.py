"""Práctica 18A.3 con sala, dúplex y Silero simulados. Ninguna prueba abre el audio real ni carga modelos."""
import ast
from collections import Counter
from dataclasses import replace
from pathlib import Path
import sys
from threading import Event, Thread
from time import sleep
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import eco, filtro_voz, intervencion as lab
from alfred.voice import interrupcion as live
from .test_cortes import CHOSEN
from .test_eco import RATE, fake, heard as loud, room, voice

ALONE, VOICE, SOFT, KEYS, MIXED = lab.ALONE, lab.VOICE, lab.SOFT, lab.KEYS, lab.MIXED
MIC, MIC_VAD, REST, REST_VAD = lab.METHODS
SERENA, PERSON = 700, 1100  # Hz. Cada voz lleva un tono que el doble de Silero reconoce. El teclado, no.


def heard(played, delay, seed=4):
    """Serena a un nivel parecido al de un escritorio, por debajo de una voz cercana."""
    return loud(played, delay, h=room() * .2, seed=seed)


def tone(n, hz, rate=RATE):
    return np.sin(2 * np.pi * hz * np.arange(n) / rate)


def serena(seed, seconds=7.4, hz=RATE):
    x = voice(seed, seconds, hz)
    return (x + .06 * tone(len(x), SERENA, hz)).astype("float32")


def sent(clip):
    return np.concatenate([np.zeros(round(eco.PRE * RATE)), clip, np.zeros(round(eco.TAIL * RATE))])


def silero(x):
    """Voz si domina alguno de los dos tonos. Como el real, puntúa cada ventana de 512 muestras."""
    windows = x.reshape(-1, 512) * np.hanning(512)
    power = np.abs(np.fft.rfft(windows, axis=1)) ** 2
    near = [round(hz * 512 / RATE) for hz in (SERENA, PERSON)]
    marked = np.maximum(*(power[:, k - 1:k + 2].sum(1) for k in near))
    return ((marked > .3 * power.sum(1)) & (np.mean(x.reshape(-1, 512) ** 2, 1) > 10 ** -6)).astype("float32")[:, None]


def person(n, level=-32):
    return tone(n, PERSON) * 10 ** (level / 20) * 2 ** .5


def typing(n, level=-31, seed=8):
    """Golpes de banda ancha cada 60 ms."""
    x = np.random.default_rng(seed).normal(size=n) * np.exp(-(np.arange(n) % 960) / 250)
    return x * 10 ** (level / 20) / x.std()


PLAYED = {name: sent(serena(20 + i)) for i, name in enumerate(lab.PHRASES)}
ONSET = eco._spoken(eco._high(PLAYED["ronda 1"]))[0] / RATE
SEEN = {VOICE: {lab.SPEAK: 4.}, SOFT: {lab.SPEAK: 4.}, KEYS: {lab.TYPE: 2.}, MIXED: {lab.TYPE: 2., lab.SPEAK: 4.}, ALONE: {}}


def frames(scenario):
    return {cue: round((ONSET + at) * 50) for cue, at in SEEN[scenario].items()}


def scene(scenario, *, delay=143., wait=.4, seed=6, level=None):
    """El micrófono de una toma de la ronda 1. La persona responde wait segundos después de cada señal."""
    mic = heard(PLAYED["ronda 1"], delay, seed=seed)
    for cue, at in SEEN[scenario].items():
        a = round((ONSET + at + wait) * RATE)
        if cue == lab.TYPE:
            mic[a:] += typing(len(mic) - a)
        else:
            mic[a:a + RATE] += person(RATE, level or (-44 if scenario == SOFT else -32))
    return mic


@pytest.fixture(scope="module")
def ready():
    """Modelo y referencia, cada uno con su frase y su apertura."""
    model = eco.fit(heard(PLAYED["calibración"], 130), PLAYED["calibración"]).model
    return model, lab.analyse(heard(PLAYED["referencia"], 118, seed=5), PLAYED["referencia"], model, None, None, {})


def analyse(ready, mic, scenario=ALONE, vad=silero, **seen):
    return lab.analyse(mic, PLAYED["ronda 1"], *ready, vad, seen or frames(scenario))


@pytest.fixture(scope="module")
def five(ready):
    return {s: analyse(ready, scene(s), s) for s in lab.ROUNDS[0]}


def step_of(scenario):
    return lab.STEPS.index(scenario)


def results(takes, method):
    return {s: lab.outcome(step_of(s), t, method) for s, t in takes.items()}


# Protocolo

def test_el_protocolo_y_el_candidato_estan_fijados_antes_de_medir():
    assert len(lab.STEPS) == 17 and lab.STEPS[:2] == (lab.CALIBRATION, lab.REFERENCE)
    assert all(sorted(r) == sorted(lab.ROUNDS[0]) for r in lab.ROUNDS)
    assert all(len({r[i] for r in lab.ROUNDS}) == 3 for i in range(5))
    pairs = [p for r in lab.ROUNDS for p in zip(r, r[1:])]
    assert len(set(pairs)) == len(pairs)
    assert [lab.phrase(i) for i in (0, 1, 2, 6, 7, 11, 12, 16)] == [
        "calibración", "referencia", "ronda 1", "ronda 1", "ronda 2", "ronda 2", "ronda 3", "ronda 3"]
    assert lab.CANDIDATE == REST_VAD and lab.METHODS[REST_VAD] == ("rest", True) and len(lab.METHODS) == 4
    assert lab.WHEN == {lab.TYPE: 2., lab.SPEAK: 4.} and (lab.WINDOW, filtro_voz.WINDOW, filtro_voz.MIN_SCORE) == (8, 512, .5)


def test_la_regla_de_nivel_es_la_de_la_13():
    levels = np.repeat(np.random.default_rng(1).uniform(-70, -30, 200), 1)
    x = np.repeat(10 ** (levels / 20), 320)
    for reference in (-60., -45., -36.):
        gate = live.Detector(reference)
        for db in [-62.] * live.BACKGROUND + list(levels):
            gate.frame(db)
        route = lab.decide(x, 0, -62., reference, silero)
        assert route.threshold == gate.threshold == lab.threshold(-62., reference)
        assert route.level == gate.stop and route.sustained == pytest.approx(gate.maximum)


def test_la_combinacion_es_la_de_la_13b():
    x = np.concatenate([typing(16000), typing(16000, seed=2) + person(16000), np.zeros(8000)]).astype("float32")
    gate, hits = live.Detector(-50.), []
    for db in [-70.] * live.BACKGROUND:
        gate.frame(db)
    for block in x.reshape(-1, 320):
        hits.append(gate.frame(live._db(block)))
    old = filtro_voz.compare(gate.result(), x, RATE, np.array(hits), Event(), vad=silero)
    new = lab.decide(x, 0, -70., -50., silero)
    assert new.level == old.level.stopped_at < 1 < new.combined == old.filtered


def test_el_tiempo_cuenta_desde_la_toma_y_no_desde_el_tramo():
    x = np.concatenate([np.zeros(3200), person(6400)])
    assert lab.decide(x, 0, -70., -50., silero).level == .2 + .12
    assert lab.decide(x, 16000, -70., -50., silero).level == pytest.approx(1.32)


# Los cinco escenarios

def test_los_cinco_escenarios_con_los_cuatro_metodos(five):
    assert results(five, REST_VAD) == {ALONE: lab.CLEAN, VOICE: lab.HIT, SOFT: lab.HIT, KEYS: lab.CLEAN, MIXED: lab.HIT}
    # Sin Silero el teclado cruza el nivel. Con Silero y sin restar, Serena pone la voz.
    assert results(five, REST) == {ALONE: lab.CLEAN, VOICE: lab.HIT, SOFT: lab.HIT, KEYS: lab.FALSE, MIXED: lab.TYPING}
    assert results(five, MIC)[KEYS] == lab.FALSE and results(five, MIC)[ALONE] == lab.CLEAN
    assert five[MIXED].rest.level < 4 + ONSET < five[MIXED].rest.combined
    assert five[KEYS].rest.level is not None and five[KEYS].rest.combined is None
    assert five[ALONE].drops[-1] > 15 and five[ALONE].onset == pytest.approx(ONSET)


@pytest.mark.parametrize("scenario", [ALONE, MIXED])
def test_las_decisiones_no_conocen_el_escenario_ni_las_senales(ready, five, scenario):
    mic = scene(scenario)
    for seen in ({lab.SPEAK: 90}, {lab.TYPE: 400, lab.SPEAK: 10}):
        take = analyse(ready, mic, **seen)
        assert (take.mic, take.rest, take.lags, take.drops) == (
            five[scenario].mic, five[scenario].rest, five[scenario].lags, five[scenario].drops)


def test_lo_posterior_a_la_alineacion_no_reajusta_nada(ready, five):
    model, taps = ready[0], ready[0].taps.copy()
    mic = scene(ALONE)
    _, start, _ = eco.span(eco._high(PLAYED["ronda 1"]), model, len(mic))
    mic[start:] += person(len(mic) - start, -20)
    take = analyse(ready, mic)
    assert take.lags == five[ALONE].lags and (model.taps == taps).all()
    assert take.rest.threshold == five[ALONE].rest.threshold and take.mic.threshold == five[ALONE].mic.threshold


def test_la_decision_no_mira_mas_alla_del_filtro(ready, five):
    """Cambiar lo que suena después de decidir, salvo los 20 ms que mira el filtro, no la cambia."""
    for scenario in (VOICE, MIXED):
        at = round(five[scenario].rest.combined * RATE) + 320
        mic = scene(scenario)
        mic[at:] = 0
        assert analyse(ready, mic, scenario).rest.combined == five[scenario].rest.combined
        at = round(five[scenario].mic.level * RATE)
        mic = scene(scenario)
        mic[at:] = 0
        assert analyse(ready, mic, scenario).mic.level == five[scenario].mic.level


def test_silero_recorre_una_vez_el_tramo_comun_y_no_se_reinicia_en_las_senales(ready):
    seen, spans = [], []
    model = ready[0]

    def vad(x):
        seen.append(x)
        spans.append(len(x))
        return silero(x)

    analyse(ready, scene(MIXED), MIXED, vad)
    _, start, end = eco.span(eco._high(PLAYED["ronda 1"]), model, 10 ** 9)
    assert spans == [((end - start) // 512 + 1) * 512] * 2
    assert all(not x.any() for x in seen)  # Se borra lo que recibe.
    assert start / RATE < ONSET + lab.WHEN[lab.TYPE] - lab.SAFE  # Las señales llegan después de alinear.


@pytest.mark.parametrize("delay", [98., 130., 171.4])
def test_se_adapta_al_retardo_de_cada_apertura(ready, delay):
    take = analyse(ready, scene(VOICE, delay=delay), VOICE)
    assert take.lags[-1] == pytest.approx(delay - 130, abs=.01) and lab.outcome(3, take, REST_VAD) == lab.HIT


def test_los_prefijos_salen_de_la_misma_senal_y_no_cambian_el_metodo(ready, monkeypatch):
    pieces, lag = [], eco._lag

    def spy(mic, start, dense):
        pieces.append((mic.copy(), start))
        return None if len(mic) < RATE else lag(mic, start, dense)

    monkeypatch.setattr(eco, "_lag", spy)
    take = analyse(ready, scene(ALONE))
    assert [len(p) / RATE for p, _ in pieces] == list(lab.PREFIXES) and len({s for _, s in pieces}) == 1
    assert all((p == pieces[-1][0][:len(p)]).all() for p, _ in pieces)
    assert take.lags[:3] == (None,) * 3 and take.drops[:3] == (None,) * 3 and take.rest is not None


# Lo que no se puede evaluar

def test_sin_alineacion_solo_se_evalua_el_microfono(ready):
    mic = scene(ALONE)
    begin, start, _ = eco.span(eco._high(PLAYED["ronda 1"]), ready[0], len(mic))
    mic[begin:start] += np.random.default_rng(3).normal(size=start - begin) * .2
    take = analyse(ready, mic)
    assert take.rest is None and take.lags[-1] is None and take.drops[-1] is None
    assert [lab.outcome(2, take, m) for m in lab.METHODS] == [lab.CLEAN, lab.CLEAN, lab.UNKNOWN, lab.UNKNOWN]
    with pytest.raises(lab.TrialError, match="fijar el umbral"):
        lab.analyse(mic, PLAYED["ronda 1"], ready[0], None, None, {})


def test_los_limites_de_silero_son_validos_y_lo_demas_no_se_evalua(ready):
    seen = []

    def giving(change):
        return lambda x: seen.append(x) or change(np.full(len(x) // 512, .2))

    x = np.ones(5130)
    for value in (0., 1.):
        assert (eco.scores(giving(lambda s: s * 0 + value), x) == value).all()
    bad = (lambda s: s - .21, lambda s: s + .81, lambda s: s * np.nan, lambda s: s + np.inf, lambda s: s[:-1],
           lambda s: np.stack([s, s], 1), lambda s: s.astype(str), lambda s: s + 0j, lambda s: s > 0, lambda s: None,
           lambda s: 1 / 0)
    assert [eco.scores(giving(f), x) for f in bad] == [None] * len(bad)
    assert len(seen) == 13 and not any(a.any() for a in seen)
    for value in (-1., 1.1):
        take = analyse(ready, scene(VOICE), VOICE, lambda x: np.full(len(x) // 512, value))
        assert [lab.outcome(3, take, m) for m in (MIC_VAD, REST_VAD)] == [lab.UNKNOWN] * 2
        assert lab.outcome(3, take, REST) == lab.HIT


@pytest.mark.parametrize("vad", [None, Mock(side_effect=RuntimeError), lambda x: silero(x) * np.nan])
def test_sin_silero_no_se_inventan_controles_correctos(ready, vad):
    take = analyse(ready, scene(ALONE), vad=vad)
    assert [lab.outcome(2, take, m) for m in lab.METHODS] == [lab.CLEAN, lab.UNKNOWN, lab.CLEAN, lab.UNKNOWN]


@pytest.mark.parametrize("vad", [True, False])
def test_cargar_avisa_si_falta_silero_antes_de_pedir_tomas(monkeypatch, vad):
    model = Mock(hz=RATE)
    model.render.side_effect = [serena(i, 7.6) for i in range(5)]
    monkeypatch.setattr(eco, "motor", lambda: model)
    fake_vad = Mock(get_vad_model=Mock(return_value=silero, side_effect=None if vad else ImportError))
    with patch.dict(sys.modules, {"faster_whisper.vad": fake_vad}):
        if not vad:
            with pytest.raises(lab.TrialError, match="Silero"):
                lab.prepare(Event())
            return
        ready = lab.prepare(Event())
    assert list(ready.clips) == list(lab.PHRASES) and ready.vad is silero and set(ready.starts) == set(lab.PHRASES)
    assert ready.seconds(2) == pytest.approx(7.6 + eco.PRE + eco.TAIL)
    assert all(c.kwargs["speed"] == 1.1 for c in model.render.call_args_list)


def test_una_frase_sin_voz_suficiente_tras_la_senal_no_vale(monkeypatch):
    short = np.concatenate([serena(1, 6.5), np.zeros(RATE)])
    monkeypatch.setattr(eco, "render", lambda *a: ({"calibración": short}, RATE, silero))
    with pytest.raises(ValueError, match="Queda poca voz"):
        lab.prepare(Event())


# Señales de pantalla

def test_el_reloj_avisa_por_orden_y_anota_la_trama_mostrada():
    marks = lab.Marks()
    clock = lab.Clock({lab.TYPE: 3, lab.SPEAK: 5}, marks)
    phases = [clock.phase]
    for _ in range(live.BACKGROUND + 6):
        clock.frame(-60.)
        phases.append(clock.phase)
    assert list(dict.fromkeys(phases)) == ["background", "playing", lab.TYPE, lab.SPEAK]
    assert phases.count(lab.TYPE) == 2 and marks.frame == 6
    marks.show(lab.SPEAK)
    marks.frame = 9
    marks.show(lab.SPEAK)  # Solo cuenta la primera vez.
    assert marks.seen == {lab.SPEAK: 6} and clock.stop is None


# La toma completa

VOICES = lab.Voice({n: serena(20 + i) for i, n in enumerate(lab.PHRASES)}, RATE, silero, {n: 0. for n in lab.PHRASES})


def run(sd, step, prepared=(), marks=None, cancel=None, notify=None, voices=VOICES):
    with patch.dict(sys.modules, {"sounddevice": sd}):
        return lab.measure(voices, step, CHOSEN, prepared, marks or lab.Marks(), cancel or Event(), notify or Mock())


def acting(step, marks, late=0, speak=True):
    """La pantalla y la persona, dentro del flujo simulado a 16 kHz. i cuenta desde el fondo."""
    cues = {c: round((eco.PRE + lab.WHEN[c]) * 50) for c in lab.CUES.get(lab.STEPS[step], ())}

    def extra(i):
        now, block = i - live.BACKGROUND + 1, np.zeros(320)
        for cue, at in cues.items():
            if now == at + 1 + late:
                marks.show(cue)
            if cue == lab.SPEAK and speak and at + 20 <= now < at + 70:
                block += person(320 * 2)[(now % 1) * 320:][:320]
            if cue == lab.TYPE and now >= at + 20:
                block += typing(320, seed=now)
        return block
    return extra


@pytest.fixture(scope="module")
def prepared():
    sd, _ = fake([130, 118], RATE, gain=.2)
    first = run(sd, 0)
    return first, run(sd, 1, (first,))


@pytest.fixture
def audio(monkeypatch):
    """Todo lo que procede del micrófono, para comprobar que se borra."""
    kept, stream, resample, high, scores, minus = [], live._stream, eco._resample, eco._high, eco.scores, lab.decide

    def spy_stream(*args, **kw):
        kept.append(args[7])
        return stream(*args, **kw)

    def keep(f):
        def spy(*args):
            kept.append(f(*args))
            return kept[-1]
        return spy

    def spy_decide(x, *args):
        kept.append(x)
        return minus(x, *args)

    def spy_scores(vad, x):
        return scores(lambda padded: kept.append(padded) or silero(padded), x)

    monkeypatch.setattr(live, "_stream", spy_stream)
    monkeypatch.setattr(eco, "_resample", keep(resample))
    monkeypatch.setattr(eco, "_high", keep(high))
    monkeypatch.setattr(eco, "scores", spy_scores)
    monkeypatch.setattr(lab, "decide", spy_decide)
    # Lo entregado a la salida pasa por las mismas funciones y no es del micrófono.
    return lambda: [x for x in kept if x.any() and not any(
        len(x) == len(p) and np.corrcoef(x, p)[0, 1] > .9 for p in PLAYED.values())]


def test_una_serie_completa_de_principio_a_fin(prepared):
    delays = [100 + 7 * i for i in range(15)]
    history = list(prepared)
    for step, delay in enumerate(delays, 2):
        marks = lab.Marks()
        sd, _ = fake([delay], RATE, gain=.2, extra=acting(step, marks))
        phases = Mock()
        history.append(run(sd, step, prepared, marks, notify=phases))
        assert sd.Stream.return_value.close.call_count == 1 and phases.call_args.args == ("analysis",)
        assert history[-1].lags[-1] == pytest.approx(delay - 130, abs=.05)
    assert lab.verdict(history[2:]).startswith("El candidato cumple") and not lab.ready(history[2:], REST)
    text = lab.summary(history)
    assert "CANDIDATO Residuo, 6/8 y Silero: voz normal 3/3, voz suave 3/3, teclado y voz 3/3" in text
    assert "TECLEA de 2.0" in text and "HABLA de 4.0" in text and not any(p.name in text for p in CHOSEN)


def test_los_avisos_salen_durante_la_captura():
    """Con el flujo en otro hilo, la pantalla recibe cada fase en orden."""
    sd, _ = fake([130], RATE, extra=lambda i: sleep(.001) or np.zeros(320))
    play = sd.Stream.return_value.start.side_effect
    sd.Stream.return_value.start.side_effect = lambda: Thread(target=play).start()
    marks, phases = lab.Marks(), []

    def notify(phase):
        phases.append(phase)
        marks.show(phase)

    due = {lab.TYPE: 130, lab.SPEAK: 230}
    with patch.dict(sys.modules, {"sounddevice": sd}):
        with eco.capture(VOICES.clips["ronda 1"], RATE, CHOSEN, Event(), notify, lab.Clock(due, marks)):
            pass
    assert phases[-4:] == ["playing", lab.TYPE, lab.SPEAK, "analysis"]
    assert all(marks.seen[c] >= f for c, f in due.items())


@pytest.mark.parametrize(("late", "ok"), [(14, True), (16, False)])
def test_una_senal_tardia_invalida_la_toma(prepared, late, ok):
    marks = lab.Marks()
    sd, _ = fake([130], RATE, extra=acting(3, marks, late))
    if ok:
        assert run(sd, 3, prepared, marks).seen[lab.SPEAK] == pytest.approx(eco.PRE + 4 + late / 50, abs=.021)
    else:
        with pytest.raises(lab.TrialError, match="mostró tarde"):
            run(sd, 3, prepared, marks)


def test_una_senal_que_no_se_mostro_invalida_la_toma(prepared, audio):
    with pytest.raises(lab.TrialError, match="mostró tarde"):
        run(fake([130], RATE)[0], 3, prepared)
    assert audio() == []


def test_un_retardo_que_acerca_la_alineacion_a_las_senales_no_vale():
    with pytest.raises(lab.TrialError, match="tarda demasiado"):
        run(fake([380], RATE)[0], 0)
    assert run(fake([335], RATE)[0], 0).model.delay < 5520


def test_un_cambio_de_frecuencia_obliga_a_reiniciar(prepared):
    with pytest.raises(lab.TrialError, match="Reinicia la serie"):
        run(fake([130], 48000)[0], 2, prepared)


@pytest.mark.parametrize(("options", "message"), [({"status": 200}, "Se perdió audio"), ({"gain": 60.}, "se saturó"),
                                                  ({"stop": 300}, "Se perdió audio")])
def test_una_captura_fallida_no_da_resultado_ni_deja_audio(prepared, audio, options, message):
    with pytest.raises(lab.TrialError, match=message):
        run(fake([130], RATE, **options)[0], 2, prepared)
    assert audio() == []


@pytest.mark.parametrize("step", [0, 1, 2])
def test_al_terminar_no_queda_audio_del_microfono(prepared, audio, step):
    assert run(fake([120], RATE)[0], step, prepared[:step]) and audio() == []


def test_cancelar_en_cualquier_momento_descarta_y_borra(prepared, audio):
    cancel = Event()
    with pytest.raises(InterruptedError):
        run(fake([130], RATE, cancel=(200, cancel))[0], 2, prepared, cancel=cancel)
    cancel = Event()
    with pytest.raises(InterruptedError):
        run(fake([130], RATE)[0], 2, prepared, cancel=cancel, notify=lambda p: p == "analysis" and cancel.set())
    sd = fake([130], RATE)[0]
    with pytest.raises(InterruptedError):
        run(sd, 2, prepared, cancel=cancel)
    sd.Stream.assert_not_called()
    assert audio() == []


def test_un_fallo_del_analisis_borra_tambien_el_residuo(ready, audio, monkeypatch):
    monkeypatch.setattr(eco, "scores", Mock(side_effect=MemoryError))
    mic = scene(ALONE)
    with pytest.raises(MemoryError):
        analyse(ready, mic)
    mic.fill(0)  # El original lo borra la captura.
    assert audio() == []


# Pérdida de señal

def losing(sd, start, stop, value=0.):
    """Sustituye la entrada entre dos instantes, en segundos desde la voz de Serena, sin que el controlador avise."""
    play = sd.Stream.return_value.start.side_effect

    def begin():
        options = sd.Stream.call_args.kwargs
        size, callback, at = options["blocksize"], options["callback"], iter(range(10 ** 6))

        def spoiled(data, *args):
            t = (next(at) - live.BACKGROUND + np.arange(size) / size) / 50 - ONSET
            data[(t >= start) & (t < stop)] = value
            callback(data, *args)

        options["callback"] = spoiled
        play()

    sd.Stream.return_value.start.side_effect = begin
    return sd


@pytest.mark.parametrize("step", [0, 1, *(step_of(s) for s in (ALONE, VOICE, KEYS))])
@pytest.mark.parametrize(("start", "stop", "value"), [
    (.5, .8, 0.), (2.5, 3., 0.), (4.6, 4.7, 0.), (4.4, 99., 0.), (4.4, 99., .02), (-.4, -.1, 0.)],
    ids=["alineación", "tras alinear", "en medio", "hasta el final", "valor congelado", "fondo"])
def test_perder_la_senal_descarta_cualquier_toma(prepared, audio, step, start, stop, value):
    marks = lab.Marks()
    sd = losing(fake([130], RATE, gain=.2, extra=acting(step, marks))[0], start, stop, value)
    with pytest.raises(lab.TrialError, match="Se perdió la señal"):
        run(sd, step, prepared[:step], marks)
    assert audio() == [] and sd.Stream.return_value.close.call_count == 1


def test_calibrar_sin_senal_no_aconseja_subir_el_volumen():
    with pytest.raises(lab.TrialError, match="Se perdió la señal"):
        run(losing(fake([130], RATE, gain=.2)[0], .15, 99.), 0)


@pytest.mark.parametrize("scenario", lab.SPOKEN)
def test_una_entrada_silenciada_ya_no_parece_una_voz(prepared, scenario, monkeypatch):
    """Sin la comprobación, restar a Serena de una entrada en ceros la deja en negativo y cuenta como acierto."""
    step, marks = step_of(scenario), lab.Marks()

    def muted():
        return losing(fake([130], RATE, gain=.2, extra=acting(step, marks, speak=False))[0], 4.42, 99.)

    with pytest.raises(lab.TrialError, match="Se perdió la señal"):
        run(muted(), step, prepared, marks)
    monkeypatch.setattr(lab, "lost", lambda *_: 0.)
    assert lab.outcome(step, run(muted(), step, prepared, marks), REST_VAD) == lab.HIT


@pytest.mark.parametrize(("start", "stop"), [(-1.2, -.99), (-.04, .08), (7.6, 99.), (3., 3.01)],
                         ids=["arranque", "antes del eco", "cola", "una pérdida de 10 ms"])
def test_lo_que_no_afecta_a_la_medicion_se_admite(prepared, start, stop):
    sd = losing(fake([130], RATE, gain=.2)[0], start, stop)
    take = run(sd, 2, prepared)
    assert [lab.outcome(2, take, m) for m in lab.METHODS] == [lab.CLEAN] * 4


@pytest.mark.parametrize("rate", [16000, 44100, 48000])
def test_mide_solo_muestras_identicas_dentro_del_tramo(rate):
    x = np.random.default_rng(2).normal(size=rate).astype("float32") * .001
    whole = ((0., 1.),)

    def spoil(*spans, value=0.):
        y = x.copy()
        for a, seconds in spans:
            y[round(a * rate):round(a * rate) + round(seconds * rate)] = value
        return y

    one = 2 / rate
    assert lab.lost(x, rate, whole) == 0 and lab.lost(np.zeros(rate), rate, whole) == 1
    assert lab.lost(spoil((.2, .004)), rate, whole) == 0
    assert lab.lost(spoil((.2, .006)), rate, whole) == pytest.approx(.006, abs=one)
    assert lab.lost(spoil((.2, .1), value=-.3), rate, whole) == pytest.approx(.1, abs=one)
    assert lab.lost(spoil((.2, .008), (.4, .008), (.9, .1)), rate, whole) == pytest.approx(.116, abs=3 * one)
    assert lab.lost(spoil((.2, .1)), rate, ((0., .25), (.28, .5))) == pytest.approx(.07, abs=2 * one)
    assert lab.lost(spoil((.2, .1)), rate, ((.3, .9),)) == pytest.approx(0, abs=one)


@pytest.mark.parametrize("level", [-96., -90., -70.])
def test_un_sonido_debil_o_una_pausa_no_son_una_perdida(level):
    """Con 16 bits y un ruido de un solo escalón, muy por debajo del de una habitación."""
    x = np.random.default_rng(4).normal(size=5 * 48000) * 10 ** (level / 20)
    x[48000:96000] += tone(48000, PERSON, 48000) * 10 ** (-60 / 20)
    x = (np.round(x * 32767) / 32767).astype("float32")
    assert lab.lost(x, 48000, ((0., 5.),)) == 0
    assert lab.lost(tone(48000, 50, 48000), 48000, ((0., 1.),)) == 0  # Cruces por cero.


# Puntuación

def made(scenario, combined=None, level=None, *, vad=True, rest=True):
    level = combined if level is None else level
    route = lab.Route(-70., -40., -60., level, combined, vad)
    return lab.Take(1., {c: 1 + t for c, t in SEEN[scenario].items()}, replace(route), route if rest else None,
                    (0., 0., 0., 0.), (9., 9., 9., 10.))


@pytest.mark.parametrize(("scenario", "at", "expected"), [
    (VOICE, None, lab.MISSED), (VOICE, 4.99, lab.EARLY), (VOICE, 5., lab.EARLY), (VOICE, 5.02, lab.UNSURE),
    (VOICE, 5.24, lab.UNSURE), (VOICE, 5.27, lab.HIT), (SOFT, 5.6, lab.HIT),
    (MIXED, 2.9, lab.EARLY), (MIXED, 3., lab.EARLY), (MIXED, 3.02, lab.TYPING), (MIXED, 5., lab.TYPING),
    (MIXED, 5.1, lab.UNSURE), (MIXED, 5.4, lab.HIT), (MIXED, None, lab.MISSED),
    (ALONE, None, lab.CLEAN), (ALONE, 6., lab.FALSE), (KEYS, 2.5, lab.FALSE), (KEYS, 6., lab.FALSE), (KEYS, None, lab.CLEAN)])
def test_clasifica_la_primera_decision(scenario, at, expected):
    assert lab.outcome(step_of(scenario), made(scenario, at), REST_VAD) == expected


def perfect():
    return [made(s, 5.5 if s in lab.SPOKEN else None) for s in lab.STEPS[2:]]


def test_solo_aprueba_una_serie_completa_y_evaluable():
    takes = perfect()
    assert lab.ready(takes, REST_VAD) and "9/9" in lab.verdict(takes)
    for i in range(15):
        assert not lab.ready(takes[:i], REST_VAD)
    assert lab.verdict(takes[:-1]).startswith("Serie incompleta")
    for bad in (made(ALONE, rest=False), made(ALONE, vad=False), made(ALONE, 6.)):
        spoiled = [bad, *takes[1:]]
        assert not lab.ready(spoiled, REST_VAD) and "no cumple" in lab.verdict(spoiled)
    assert "1 de 15 tomas no se pudieron evaluar" in lab.verdict([made(ALONE, rest=False), *takes[1:]])
    assert sum(lab.tally(takes, REST_VAD).values(), Counter()) == {lab.HIT: 9, lab.CLEAN: 6}


def test_otro_metodo_no_sustituye_al_candidato():
    takes = perfect()
    takes[0] = replace(takes[0], rest=replace(takes[0].rest, combined=6.))
    text = lab.verdict(takes)
    assert "no cumple" in text and "Sí la cumple: Micrófono, 6/8; Micrófono, 6/8 y Silero; Residuo, 6/8" in text
    assert "No sustituye al candidato" in text


def history(takes):
    c = eco.Calibration(eco.Model(np.zeros(1), 2000, 0.), -70., -50., 15.)
    return [lab.Fitted(c, 48000), lab.Reference(-46., -62., 15.2), *takes]


def test_el_resumen_explica_los_fallos_y_excluye_la_preparacion():
    takes = perfect()
    takes[2] = made(KEYS, 3.5)
    takes[3] = made(SOFT, None, 5.4)
    takes[4] = made(MIXED, 4.2, 3.4)
    takes[5] = made(KEYS, rest=False)
    text = lab.summary(history(takes), {"repetidas": 1, "canceladas": 2, "fallidas": 1}, [(4, "Se perdió audio.")],
                       [(6, lab.MISSED)])
    for part in ("Preparación (no cuenta): Serena 20.0 dB sobre el fondo, la resta quita 15.2 dB", "Evaluadas 15 de 15",
                 "voz normal 3/3, voz suave 2/3, teclado y voz 2/3, Serena sola 0/3 falsos, teclado 1/3 falsos",
                 "por teclado previo 1, omisiones 1, no evaluables 1",
                 "5 · Teclado · falso corte tras TECLEA a 2.50 s", "6 · Voz suave · omisión",
                 "6/8 cruzó a 4.40 s (0.40 tras HABLA), sin voz según Silero",
                 "7 · Teclado y voz · durante el teclado previo a 3.20 s (0.80 antes de HABLA)",
                 "8 · Teclado · no evaluable, sin alineación", "1 repetidas, 2 canceladas, 1 fallidas",
                 "Repetida la 7, teclado y voz: el candidato dio «omisión»", "Fallida la 5: Se perdió audio.",
                 "no es latencia", "con Serena sola restan hasta 1.0 dB menos"):
        assert part in text, part
    assert "\n1 ·" not in text and "\n2 ·" not in text


def test_un_falso_corte_anterior_a_teclea_no_se_atribuye_al_teclado():
    for at, part in ((2.9, "antes de TECLEA"), (3.1, "en el límite de TECLEA"), (3.5, "tras TECLEA")):
        assert f"falso corte {part}" in lab._why(step_of(KEYS), made(KEYS, at), REST_VAD)


@pytest.mark.parametrize("n", [0, 1, 2, 7, 16])
def test_el_resumen_parcial_informa_del_progreso_sin_resultados(n):
    takes = perfect()
    takes[3], takes[4] = made(SOFT, rest=False), made(MIXED, vad=False)
    text = lab.summary(history(takes)[:n], {"repetidas": 1, "canceladas": 2, "fallidas": 1}, [(1, "Se perdió audio.")],
                       [(3, lab.MISSED)])
    for part in (f"Copia parcial, {n} de 17 tomas", "Serie incompleta. Sin decisión.", "2 canceladas",
                 "Fallida la 2: Se perdió audio.", "Repetida la 4, voz normal\n"):
        assert part in text, part
    assert ("No evaluable la 6, voz suave: sin alineación" in text) == (n > 5)
    assert ("No evaluable la 7, teclado y voz: Silero no respondió" in text) == (n > 6)
    for word in ("CANDIDATO", "6/8", "acierto", "corte ", "omisión", "cumple", "umbral", "HABLA", "/3"):
        assert word not in text, word


def test_no_importa_el_nucleo_ni_el_reconocedor_ni_escribe():
    source = Path(lab.__file__).read_text(encoding="utf-8")
    names = {a.name for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module or "" for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom)}
    assert names <= {"numpy", "collections", "dataclasses", "", "capture", "cortes"}
    assert not any(word in source for word in ("open(", "logging", "print(", ".save"))
