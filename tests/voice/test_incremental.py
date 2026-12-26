"""Práctica 18A.4 con sala y Silero simulados. Ninguna prueba abre el audio real ni carga modelos."""
import ast
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import eco, incremental as inc, intervencion as lab
from .test_eco import RATE, heard as loud, room
from .test_intervencion import ALONE, KEYS, MIXED, PLAYED, SOFT, VOICE, heard, person, ready, scene, silero  # noqa: F401

SIZE = RATE // 50
OUT = PLAYED["ronda 1"]
ONSET = eco._spoken(eco._high(OUT))[0] / RATE


class Session:
    """La interfaz de Silero: ventana con contexto y memoria de ida y vuelta."""
    def __init__(self, score=None):
        self.score, self.inputs, self.memory = score, [], []

    def run(self, names, feeds):
        x = feeds["input"]
        assert x.shape == (1, 576) and x.dtype == np.float32
        self.inputs.append(x.copy())
        self.memory.append((float(feeds["h"][0, 0, 0]), float(feeds["c"][0, 0, 0])))
        score = silero(x[0, 64:])[0, 0] if self.score is None else self.score(len(self.inputs))
        return np.array([score]), feeds["h"] + 1, feeds["c"] + 2


def detector(ready, *, score=None, **options):
    model, reference = ready
    return inc.Detector(model, reference.rest, RATE, inc.Silero(SimpleNamespace(session=Session(score))), **options)


def play(d, mic, out=OUT, blocks=None):
    """Entrega bloque a bloque. Devuelve lo que se sabía tras cada uno."""
    seen = []
    for i in range(blocks or min(len(mic), len(out)) // SIZE):
        found = d.feed(mic[i * SIZE:(i + 1) * SIZE], out[i * SIZE:(i + 1) * SIZE])
        seen.append((d.status, d.shift, d.level, d.combined, found))
    return seen


def offline(ready, mic, out=OUT):
    return lab.analyse(mic, out, *ready, silero, {}).rest


# Igual que la 18A.3

@pytest.mark.parametrize("scenario", lab.ROUNDS[0])
def test_decide_lo_mismo_que_la_toma_completa(ready, scenario):
    mic = scene(scenario)
    d, whole = detector(ready), offline(ready, mic)
    found = [s[-1] for s in play(d, mic) if s[-1]]
    assert d.status == inc.LISTENING and d.limit == pytest.approx(whole.threshold, abs=1e-6)
    for mine, theirs in ((d.level, whole.level), (d.combined, whole.combined)):
        assert (mine is None) == (theirs is None)
        assert mine is None or mine.at == pytest.approx(theirs, abs=1e-9)
    assert found == ([d.combined] if d.combined else [])  # Se anuncia una sola vez.
    assert (d.combined is not None) == (scenario in (VOICE, SOFT, MIXED))


def test_el_residuo_es_el_mismo_muestra_a_muestra(ready, monkeypatch):
    mic, model = scene(ALONE), ready[0]
    d, got, frame = detector(ready), [], inc.Detector._frame
    monkeypatch.setattr(inc.Detector, "_frame", lambda self, x, block: (got.append(x.copy()), frame(self, x, block)))
    play(d, mic)
    got = np.concatenate(got)
    where = np.arange(d.begin + d.wait, d.begin + d.wait + len(got))
    echo = eco._at(eco._dense(eco.predict(model, eco._high(OUT))), where - d.shift)
    expected = eco._high(mic)[where] - echo
    assert eco._level(got - expected) < eco._level(expected) - 40


@pytest.mark.parametrize("delay", (95., 118.3, 171.))
def test_el_retardo_de_cada_apertura_se_estima_igual(ready, delay):
    mic = scene(VOICE, delay=delay)
    take = lab.analyse(mic, OUT, *ready, silero, {})
    for align, expected in ((1.5, take.lags[-1]), (.3, take.lags[1])):
        d = detector(ready, align=align)
        play(d, mic)
        assert d.shift * 1000 / RATE == pytest.approx(expected, abs=.07)  # Un paso de búsqueda.
        assert d.combined is not None


def test_sigue_la_deriva_de_los_relojes():
    names = "calibración", "referencia", "ronda 1"
    mics = [loud(PLAYED[n], d, drift=150, h=room() * .2, seed=s) for n, d, s in zip(names, (130, 118, 143), (4, 5, 6))]
    model = eco.fit(mics[0], PLAYED[names[0]]).model
    prepared = model, lab.analyse(mics[1], PLAYED[names[1]], model, None, None, {})
    assert model.drift == pytest.approx(150, abs=5)
    d = detector(prepared)
    play(d, mics[2])
    assert d.combined is None and offline(prepared, mics[2]).combined is None
    a = round((ONSET + 5) * RATE)
    mics[2][a:a + RATE] += person(RATE)
    d = detector(prepared)
    play(d, mics[2])
    assert d.combined.at == pytest.approx(offline(prepared, mics[2]).combined, abs=1e-9)


def test_exige_ocho_tramas_aunque_alguien_ya_hable_al_empezar(ready):
    """Con seis bastaría si el historial vacío contara como silencio."""
    mic = heard(OUT, 143., seed=6)
    a = round((ONSET + 1.6) * RATE)
    mic[a:a + RATE] += person(RATE)
    d, whole = detector(ready), offline(ready, mic)
    play(d, mic)
    start = (d.begin + d.wait) / RATE
    assert d.level.at == pytest.approx(start + 8 / 50) and d.level.at == pytest.approx(whole.level)


# Solo el presente

@pytest.mark.parametrize("align", (1.5, .3))
@pytest.mark.parametrize("cut", (.5, 1., 2.4, 5.3))
def test_el_futuro_no_cambia_lo_ya_emitido(ready, align, cut):
    mic, blocks = scene(MIXED), round(cut * 50)
    other, out = mic.copy(), OUT.copy()
    rng = np.random.default_rng(1)
    other[blocks * SIZE:] = rng.normal(size=len(mic) - blocks * SIZE) * .2
    out[blocks * SIZE:] = rng.normal(size=len(out) - blocks * SIZE) * .2
    a = play(detector(ready, align=align), mic)
    b = play(detector(ready, align=align), other, out)
    assert a[:blocks] == b[:blocks]
    assert (a != b) == (a[blocks - 1][3] is None)  # Tras la primera decisión ya no hay nada que cambiar.


@pytest.mark.parametrize("scenario", (VOICE, MIXED))
def test_la_hora_de_emision_incluye_la_espera_del_filtro(ready, scenario):
    mic = scene(scenario)
    d = detector(ready)
    seen = play(d, mic)
    index = next(i for i, s in enumerate(seen) if s[-1])
    assert d.combined.block == index and d.combined.ready == (index + 1) / 50
    assert .02 <= d.combined.ready - d.combined.at <= .04 + 1e-9
    # Si el bloque anterior ya bastara, la hora sería falsa.
    short = detector(ready)
    play(short, mic, blocks=index)
    assert short.combined is None


def test_con_300_ms_escucha_antes_pero_no_decide_a_los_300_ms(ready):
    mic = heard(OUT, 143., seed=6)
    a = round((ONSET + .143 + .32) * RATE)
    mic[a:a + round(.5 * RATE)] += person(round(.5 * RATE))
    late, same, early = detector(ready), detector(ready, align=.3, listen=1.55), detector(ready, align=.3)
    for d in (late, same, early):
        play(d, mic)
    assert late.combined is None and same.combined is None
    assert early.combined.at >= early.begin / RATE + .3 + .05 + 8 / 50 - 1e-9
    assert early.combined.ready < late.begin / RATE + 1.5


def test_no_se_puede_escuchar_antes_de_alinear(ready):
    with pytest.raises(ValueError):
        detector(ready, align=.3, listen=.3)


# Estados

def test_distingue_no_haber_empezado_de_no_haber_alineado(ready):
    noise = np.random.default_rng(2).normal(size=len(OUT)) * .0005
    d = detector(ready)
    play(d, noise, np.zeros(len(OUT)))
    assert d.status == inc.STARTING and d.begin is None and not d.failed
    d = detector(ready)
    seen = play(d, noise)
    assert d.status == inc.UNALIGNED and d.failed and d.combined is None
    assert seen[round((ONSET + 1) * 50)][0] == inc.STARTING


@pytest.mark.parametrize("bad", (np.nan, -1., 1.1, np.inf, "falla"))
def test_una_puntuacion_no_valida_detiene_la_deteccion(ready, bad):
    def score(n):
        if n > 5:
            if bad == "falla":
                raise RuntimeError
            return bad
        return 0.
    d = detector(ready, score=score)
    seen = play(d, scene(VOICE))
    assert d.status == inc.UNHEARD and d.combined is None and not any(s[-1] for s in seen)
    assert len(d.silero.session.inputs) == 6


@pytest.mark.parametrize("value", (0., .49, .5, 1.))
def test_silero_confirma_desde_un_medio_y_los_extremos_son_validos(ready, value):
    d = detector(ready, score=lambda n: value)
    play(d, scene(VOICE))
    assert d.status == inc.LISTENING and (d.combined is not None) == (value >= .5)


@pytest.mark.parametrize("struck, active, decides", [(True, 3., True), (True, None, False), (True, 4., False), (False, 3., False)])
def test_un_impulso_breve_solo_decide_si_coincide_con_silero(ready, struck, active, decides):
    """Un golpe con la resonancia de una sala basta para el nivel, no para Silero. Si este ya reacciona al resto del eco, sí."""
    mic, at = scene(ALONE), 3 * RATE
    if struck:
        t = np.arange(RATE // 2) / RATE
        mic[at:at + len(t)] += .3 * np.random.default_rng(4).normal(size=len(t)) * np.exp(-t / .04) * np.where(t < .003, 1, .3)
    d = detector(ready, score=lambda n: .9 if active and abs((d.begin + d.wait) / RATE + n * .032 - active) < .3 else .1)
    play(d, np.clip(mic, -.98, .98))
    assert not d.failed and (d.level is not None) == struck and (d.combined is not None) == decides
    assert not decides or 3. < d.combined.at < 3.3


def test_la_saturacion_detiene_la_deteccion(ready):
    mic = scene(VOICE)
    mic[3 * RATE:3 * RATE + 3] = 1.
    d = detector(ready)
    play(d, mic)
    assert d.status == inc.BROKEN and d.combined is None


@pytest.mark.parametrize("score", (np.array([True]), np.array(["1"]), np.array([1., 0.]), np.array([]), np.array([1 + 2j]),
                                   np.array([.9], dtype=object), None))
def test_silero_exige_una_sola_puntuacion_real(ready, score):
    d = detector(ready)
    run = d.silero.session.run
    d.silero.session.run = lambda names, feeds: (score, *run(names, feeds)[1:])
    play(d, scene(KEYS))
    assert d.status == inc.UNHEARD and d.combined is None and len(d.silero.session.inputs) == 1
    d.close()
    assert not d.silero.input.any()


GOOD = np.ones((1, 1, 128), np.float32)


@pytest.mark.parametrize("memory", ((), (GOOD,), (GOOD, GOOD, GOOD), (GOOD, None), (GOOD, GOOD[0]), (GOOD, GOOD * np.nan),
                                    (GOOD.astype(float), GOOD)))
def test_silero_exige_una_memoria_compatible(ready, memory):
    d = detector(ready)
    d.silero.session.run = lambda names, feeds: (np.array([.9]), *memory)
    play(d, scene(VOICE))
    assert d.status == inc.UNHEARD and d.combined is None
    d.close()  # No conserva la memoria rechazada.
    assert all(x.shape == GOOD.shape and not x.any() for x in d.silero.memory)


# Bloques de 20 ms

@pytest.mark.parametrize("rate", (16000, 44100, 48000))
@pytest.mark.parametrize("side", (0, 1))
def test_un_bloque_irregular_termina_sin_avanzar(ready, rate, side):
    if rate != RATE:
        pytest.importorskip("av")
    size, rng = rate // 50, np.random.default_rng(1)
    good = rng.normal(size=size) * .001
    nan, inf = good.copy(), good.copy()
    nan[-1], inf[0] = np.nan, np.inf
    bad = [good[:0], good[:size // 2], good[:-1], np.append(good, 0.), np.tile(good, 2), good[:, None], nan, inf,
           (good * 1000).astype(np.int16), list(good), None]
    for x in bad:
        d = inc.Detector(ready[0], ready[1].rest, rate, inc.Silero(SimpleNamespace(session=Session())))
        assert d.feed(good, good) is None and d.status == inc.STARTING
        count = d.mic.count, d.played.count
        assert d.feed(*((x, good) if side == 0 else (good, x))) is None
        assert d.status == inc.IRREGULAR and d.failed and d.blocks == 1 and (d.mic.count, d.played.count) == count
        assert d.feed(good, good) is None and d.blocks == 1  # No se recupera solo.
        d.close()


def test_un_bloque_irregular_no_borra_ni_crea_decisiones(ready):
    mic = scene(VOICE)
    whole = detector(ready)
    play(whole, mic)
    for blocks, kept in ((whole.combined.block, None), (whole.combined.block + 1, whole.combined)):
        d = detector(ready)
        play(d, mic, blocks=blocks)
        assert d.feed(mic[:SIZE - 1], OUT[:SIZE]) is None
        play(d, mic[blocks * SIZE:], OUT[blocks * SIZE:])
        assert d.status == inc.IRREGULAR and d.combined == kept


def test_solo_admite_frecuencias_con_bloques_exactos(ready):
    with pytest.raises(ValueError):
        inc.Detector(ready[0], ready[1].rest, 11025, None)


# Final de la frase

def ending(ready):
    return eco.span(eco._high(OUT), ready[0], len(OUT))[2] / RATE


def test_termina_con_la_frase_y_no_antes_de_recibir_lo_que_pide_el_filtro(ready):
    mic, end = scene(ALONE), ending(ready)
    d = detector(ready, stop=end)
    states = [s[0] for s in play(d, mic)]
    first = states.index(inc.FINISHED)
    assert d.status == inc.FINISHED and not d.failed and d.blocks == first + 1
    assert end + .02 <= (first + 1) / 50 <= end + .06
    assert d.frames == int((round(end * RATE) - d.begin - d.wait) // SIZE)  # Las mismas tramas que la 18A.3.


@pytest.mark.parametrize("before", (.4, .3, .25, .2, .17, .12, .08))
def test_una_voz_al_final_da_lo_mismo_que_la_toma_completa(ready, before):
    mic, end = heard(OUT, 143., seed=6), ending(ready)
    a = round((end - before) * RATE)
    mic[a:] += person(len(mic) - a)
    d, whole = detector(ready, stop=end), offline(ready, mic)
    play(d, mic)
    assert d.status == inc.FINISHED
    assert (d.combined and d.combined.at) == (whole.combined and pytest.approx(whole.combined, abs=1e-9))
    assert (d.combined is None) == (before < .12)  # Seis tramas con voz.


@pytest.mark.parametrize("offset", (-.2, -.03, -.01, .005, .015, .025, .3))
def test_la_cola_de_la_frase_no_cuenta_como_perdida(ready, offset):
    """Ceros desde un poco antes o después del final. Manda la misma regla que en la 18A.3."""
    mic, end = scene(ALONE), ending(ready)
    begin = eco.span(eco._high(OUT), ready[0], len(OUT))[0] / RATE
    mic[round((end + offset) * RATE):] = 0
    lost = lab.lost(mic, RATE, (inc.QUIET, (begin, end))) >= lab.LOST
    d = detector(ready, stop=end)
    play(d, mic)
    assert lost == (offset < -.02) and d.status == (inc.BROKEN if lost else inc.FINISHED)


def test_lo_que_llega_despues_de_terminar_no_cambia_nada(ready):
    d, mic = detector(ready, stop=ending(ready)), scene(ALONE)
    play(d, mic)
    blocks = d.blocks
    assert d.feed(mic[:0], OUT[:0]) is None and d.feed(np.ones(SIZE), np.ones(SIZE)) is None
    assert d.status == inc.FINISHED and d.blocks == blocks and d.combined is None


def test_sin_ocho_tramas_el_tramo_es_insuficiente(ready):
    mic = scene(ALONE)
    d = detector(ready)
    play(d, mic)
    start = (d.begin + d.wait) / RATE
    for stop, status in ((start - .1, inc.UNCOVERED), (start + .15, inc.UNCOVERED), (start + .17, inc.FINISHED)):
        d = detector(ready, stop=stop)
        play(d, mic)
        assert d.status == status and d.failed == (status == inc.UNCOVERED)


def test_la_saturacion_se_acumula_entre_bloques(ready):
    mic = scene(ALONE)
    for at in (3., 3.5, 4.):
        mic[round(at * 50) * SIZE] = 1.
    d = detector(ready)
    seen = play(d, mic)
    assert seen[round(3.9 * 50)][0] == inc.LISTENING and d.status == inc.BROKEN


# Señal perdida

@pytest.mark.parametrize("rate", (16000, 44100, 48000))
def test_la_perdida_coincide_con_la_18a3_aunque_cruce_bloques(rate):
    rng, size = np.random.default_rng(3), rate // 50
    voice, verdicts = round(.9 * RATE), []
    for _ in range(60):
        x = rng.normal(size=2 * rate)
        for at in rng.uniform(0, 1.9, rng.integers(1, 5)):
            a = round(at * rate)
            x[a:a + round(rng.uniform(.002, .02) * rate)] = rng.choice([0., .01])
        loss = inc.Loss(rate)
        result = [loss.feed(x[i:i + size], voice) for i in range(0, len(x), size)]
        whole = lab.lost(x, rate, (inc.QUIET, (.9, 2.))) >= lab.LOST
        assert result[-1] == whole
        assert not whole or result == sorted(result)
        verdicts.append(whole)
    assert 10 < sum(verdicts) < 50


@pytest.mark.parametrize("offset", (0, 1, 160, 319))
def test_los_ceros_no_se_oyen_como_una_voz(ready, offset):
    mic = scene(ALONE)
    a = round(5 * RATE) + offset
    mic[a:a + round(.3 * RATE)] = 0
    d = detector(ready)
    seen = play(d, mic)
    assert d.status == inc.BROKEN and d.combined is None
    assert seen[round(5.06 * 50)][0] == inc.BROKEN


def test_una_perdida_posterior_no_borra_la_decision(ready):
    mic = scene(VOICE)
    reference = detector(ready)
    play(reference, mic)
    mic[round((reference.combined.ready + .1) * 50) * SIZE:] = 0
    d = detector(ready)
    play(d, mic)
    assert d.status == inc.BROKEN and d.combined == reference.combined


def test_un_silencio_con_ruido_es_valido(ready):
    mic = np.round(heard(OUT, 143., seed=6) * 32767) / 32767
    d = detector(ready)
    play(d, mic)
    assert d.status == inc.LISTENING and d.combined is None


# Memoria

def test_el_remuestreo_y_el_filtro_por_bloques_no_cambian_la_senal():
    pytest.importorskip("av")
    x = np.random.default_rng(4).normal(size=RATE) * .1
    high = inc.High()
    assert np.allclose(np.concatenate([high.feed(b) for b in np.split(x, 50)]), eco._high(x)[:RATE - 320], atol=1e-9)
    for rate in (44100, 48000):
        y = (np.random.default_rng(5).normal(size=rate) * .1).astype("float32")
        r = inc.Resampler(rate)
        parts = [r.feed(b) for b in np.split(y, 50)]
        joined = np.concatenate(parts)
        assert RATE - 20 <= len(joined) and np.allclose(joined, eco._resample(y, rate)[:len(joined)], atol=1e-6)
        assert all(sum(map(len, parts[:i + 1])) >= (i + 1) * 320 - 20 for i in range(50))


def test_silero_conserva_contexto_y_memoria():
    session = Session()
    s, x = inc.Silero(SimpleNamespace(session=session)), np.random.default_rng(6).normal(size=(4, 512)).astype("float32")
    for window in x:
        s.feed(window)
    assert session.memory == [(0, 0), (1, 2), (2, 4), (3, 6)]
    assert not session.inputs[0][0, :64].any()
    assert all(np.array_equal(session.inputs[i][0, :64], x[i - 1, -64:]) for i in (1, 2, 3))


def test_no_procesa_dos_veces_la_misma_ventana(ready):
    d = detector(ready)
    play(d, scene(ALONE))
    assert len(d.silero.session.inputs) == d.frames * SIZE // 512


@pytest.mark.parametrize("align", (1.5, .3))
def test_la_memoria_no_crece(ready, align):
    d = detector(ready, align=align)
    mic = scene(VOICE)
    play(d, mic, blocks=200)
    size = d.size
    for i in range(200, len(mic) // SIZE):
        d.feed(mic[i * SIZE:(i + 1) * SIZE], OUT[i * SIZE:(i + 1) * SIZE])
    assert d.size == size < 2 ** 20


def test_al_cerrar_se_borra_el_audio_y_quedan_los_tiempos(ready):
    d, mic = detector(ready), scene(VOICE)
    play(d, mic, blocks=270)
    kept = [d.mic.data, d.played.data, d.window, d.far, d.inputs[1].past, d.outputs[1].past, d.silero.input,
            *d.silero.memory]
    assert all(x.any() for x in kept)
    d.close()
    assert not any(x.any() for x in kept) and d.combined is not None
    with pytest.raises(RuntimeError):
        d.feed(mic[:SIZE], OUT[:SIZE])


def test_no_se_leen_muestras_ya_descartadas():
    tail = inc.Tail(10)
    for x in np.split(np.arange(1., 26.), 5):
        tail.push(x)
    assert tail.get(20, 28).tolist() == [21, 22, 23, 24, 25, 0, 0, 0]
    assert inc.Tail(10).get(-3, 2).tolist() == [0] * 5
    with pytest.raises(IndexError):
        tail.get(14, 20)


# Límites

def test_el_detector_no_conoce_escenarios_ni_equipos():
    path = Path(inc.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    assert not names & {"sounddevice", "tkinter", "wave", "open", "CUES", "STEPS", "WHEN", "ALONE", "VOICE", "SOFT", "KEYS",
                        "MIXED", "Marks", "tools", "Assistant"}
    assert "sounddevice" not in sys.modules
