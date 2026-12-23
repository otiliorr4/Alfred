"""El banco de la práctica 18A.4 con voces y Silero simulados, sin modelos ni equipos."""
from dataclasses import replace
import sys
from threading import Event

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("av")
import practica18a4 as bench
from alfred.voice import eco, incremental as inc, intervencion as lab
from .test_incremental import Session
from .test_intervencion import RATE, person, serena, silero

PATHS = list(bench.PATHS)


class Vad:
    """Las dos formas de usar Silero: completa y ventana a ventana."""
    def __init__(self):
        self.session = Session()

    def __call__(self, x):
        return silero(x)


@pytest.fixture(scope="module")
def voice():
    clips = {name: serena(20 + i) for i, name in enumerate(lab.PHRASES)}
    starts = {n: eco._spoken(eco._high(c))[0] / RATE for n, c in clips.items()}
    return lab.Voice(clips, RATE, Vad(), starts)


@pytest.fixture(scope="module")
def studio(voice):
    s = bench.Studio(voice, [person(RATE).astype("float32")], 48000, 1)
    s.prepare()
    return s


def run(at=None, problem=None, **more):
    return bench.Run(at, at, problem, **more)


def test_prepara_la_serie_con_los_parametros_de_la_18a3(studio):
    assert studio.model.drift == pytest.approx(30, abs=5)
    assert studio.reference.drop > 10
    assert bench.PATHS[bench.SAME] == (1.5, None) and bench.PATHS[bench.EARLY] == (.3, None)


def test_los_recorridos_oyen_la_misma_toma_y_coinciden(studio):
    for scene in bench.scenes("ronda 1"):
        runs, onset = bench.play(studio, scene, .13)
        assert set(runs) == {bench.FULL, *PATHS} and (onset is None) == (scene.speaks is None)
        expected = lab.CLEAN if onset is None else lab.HIT
        assert {kind for kind, _ in runs.values()} == {expected}, scene
        whole, mine = runs[bench.FULL][1], runs[bench.SAME][1]
        assert (whole.at is None) == (mine.at is None) and mine.at == pytest.approx(whole.at, abs=1e-6)
        if mine.at:
            assert mine.at < mine.ready < mine.emitted


def test_una_voz_perdida_despues_se_conserva_solo_por_bloques(studio):
    scene = bench.faults("ronda 1")[-1]
    runs, _ = bench.play(studio, scene, .13)
    assert runs[bench.FULL][0] == lab.UNKNOWN and runs[bench.SAME][0] == lab.HIT
    assert runs[bench.SAME][1].problem == inc.BROKEN


def test_cancelar_borra_el_detector(studio, monkeypatch):
    mic, out, _ = studio.heard(bench.scenes("ronda 1")[0], .13)
    kept, close = [], inc.Detector.close
    monkeypatch.setattr(inc.Detector, "close", lambda self: (kept.append(self), close(self)))
    cancel = Event()
    feed = inc.Detector.feed

    def later(self, *blocks):
        if self.blocks == 200:
            cancel.set()
        return feed(self, *blocks)
    monkeypatch.setattr(inc.Detector, "feed", later)
    with pytest.raises(InterruptedError):
        studio.blocks(mic, out, 8., 1.5, None, cancel)
    assert kept[0].blocks == 201 and not kept[0].mic.data.any() and kept[0].status is None


def test_el_reloj_acumula_el_atraso_y_se_recupera():
    done = bench.clock([.001, .05, .001, .001, .001, .001])
    assert done == pytest.approx([.021, .09, .091, .092, .101, .121])
    assert bench.queued(done) == 2
    slow = bench.clock([.03] * 50)
    assert slow[-1] - 1 == pytest.approx(.52) and bench.queued(slow) > 10
    assert bench.queued(bench.clock([.001] * 50)) == 0


@pytest.mark.parametrize("scene, result, onset, kind", [
    (bench.Scene("x", "p"), run(), None, lab.CLEAN),
    (bench.Scene("x", "p"), run(problem=inc.BROKEN), None, lab.UNKNOWN),
    (bench.Scene("x", "p"), run(3., inc.BROKEN), None, lab.FALSE),  # Fallar después no la borra.
    (bench.Scene("x", "p", 4.), run(), 4.6, lab.MISSED),
    (bench.Scene("x", "p", 4.), run(problem=inc.UNALIGNED), 4.6, lab.UNKNOWN),
    (bench.Scene("x", "p", 4.), run(4.8), 4.6, lab.HIT),
    (bench.Scene("x", "p", 4.), run(4.6), 4.6, lab.EARLY),
    (bench.Scene("x", "p", 4., 2.), run(2.), 4.6, lab.EARLY),
    (bench.Scene("x", "p", 4., 2.), run(3.), 4.6, lab.TYPING)])
def test_clasifica_como_la_18a3(scene, result, onset, kind):
    assert bench.outcome(scene, result, onset, .6) == kind


def test_el_cambio_de_ganancia_y_los_ceros_son_exactos(voice):
    def take(**options):
        s = bench.Studio(voice, [person(RATE).astype("float32")], 48000, 7)
        return s.heard(bench.Scene("x", "ronda 1", **options), .13)[0]
    base, at = take(), round((eco.PRE + voice.starts["ronda 1"] + bench.CHANGE) * 48000)
    low, cut = take(gain=-6.), take(lost=(bench.CHANGE, bench.CHANGE + .3))
    assert np.array_equal(base[:at], low[:at]) and np.allclose(low[at:], base[at:] * 10 ** -.3, atol=4e-5)
    assert not cut[at:at + 14400].any() and np.array_equal(cut[at + 14400:], base[at + 14400:])


def quick(studio, voice, change=lambda mic, out: (mic, out)):
    """El mismo estudio con una frase de dos segundos."""
    short = replace(voice, clips={**voice.clips, "ronda 1": voice.clips["ronda 1"][:2 * RATE]})
    s = bench.Studio(short, studio.person, studio.rate, 3)
    s.room, s.model, s.reference, s.level = studio.room, studio.model, studio.reference, studio.level
    heard = s.heard
    s.heard = lambda scene, delay: (*change(*heard(scene, delay)[:2]), None)
    return s


def test_a_ritmo_real_evalua_la_frase_completa(studio, voice):
    pace = bench.paced(quick(studio, voice), bench.Scene("x", "ronda 1"), .13, (.3, None))
    assert pace.problem is None and pace.frames >= 50 and pace.decision is None
    assert len(pace.late) == pace.blocks and min(pace.late) >= 0


def silence(mic, out):
    mic[:] = 0
    return mic, out


@pytest.mark.parametrize("change, problem", [
    (silence, inc.BROKEN), (lambda mic, out: (mic[:48000], out), bench.INCOMPLETE),
    (lambda mic, out: (mic, out[:48000]), bench.INCOMPLETE),
    (lambda mic, out: (np.where(np.arange(len(mic)) == 30000, np.nan, mic), out), inc.IRREGULAR)])
def test_un_detector_parado_no_da_una_medicion_de_ritmo(studio, voice, change, problem):
    pace = bench.paced(quick(studio, voice, change), bench.Scene("x", "ronda 1"), .13, (.3, None))
    assert pace.problem == problem and pace.frames == 0
    assert len(pace.late) <= 100  # No sigue contando bloques sin trabajo.


def test_el_ritmo_no_valido_se_anuncia_y_falla(voice, monkeypatch, capsys):
    monkeypatch.setattr(bench, "voices", lambda cancel: (voice, [person(RATE).astype("float32")]))
    monkeypatch.setattr(bench.Studio, "blocks", lambda *a: run())
    monkeypatch.setattr(bench, "paced", lambda *a: bench.Pace([.001] * 50, 0, inc.BROKEN, 6, 0, None))
    assert bench.main(["--parte", "ritmo"]) == 1
    text = capsys.readouterr().out
    assert text.count("MEDICIÓN NO VÁLIDA, captura perdida tras 6 bloques y 0 tramas") == 2 and "cola máxima" not in text


@pytest.mark.parametrize("seconds", (0, .01, 1, 3, 8))
def test_una_toma_recortada_no_es_un_control_limpio(studio, seconds):
    scene = bench.scenes("ronda 1")[0]
    mic, out, _ = studio.heard(scene, .13)
    end = bench.ending(studio.model, studio._down(out))
    assert end > 8
    short = mic[:round(seconds * 48000)]
    for path in bench.PATHS.values():
        run = studio.blocks(short, out, end, *path)
        assert run.problem == bench.INCOMPLETE and bench.outcome(scene, run, None, 0) == lab.UNKNOWN
    if seconds:
        assert studio.full(short, out)[0].problem == bench.INCOMPLETE


def test_el_filtro_tambien_necesita_cobertura(studio):
    mic, out, _ = studio.heard(bench.scenes("ronda 1")[0], .13)
    end = bench.ending(studio.model, studio._down(out))
    assert studio.blocks(mic[:round((end + .01) * 48000)], out, end, 1.5, None).problem == bench.INCOMPLETE
    run = studio.blocks(mic[:round((end + .06) * 48000)], out, end, 1.5, None)
    assert run.problem is None and run.frames == int((end - run.heard) * 50 + 1e-6)


def test_los_costes_excluyen_las_tomas_que_no_terminaron():
    scene = bench.Scene("x", "ronda 1")
    good, bad = run(costs=(.002,) * 9), run(problem=inc.BROKEN, costs=(.5,) * 9)
    mixed = [(scene, {name: (lab.CLEAN, r) for name in PATHS}, None) for r in (good, bad)]
    assert all("1/2 tomas completas · por bloque 2.00/2.00/2.0 ms" in line for line in bench.load(mixed))
    assert all("sin medición de coste" in line for line in bench.load(mixed[1:]))


def test_un_fallo_posterior_a_la_decision_se_informa():
    runs = {name: (lab.FALSE, run(3., inc.BROKEN)) for name in (bench.FULL, *PATHS)}
    assert "falso corte y después captura perdida 1" in bench.compare([(bench.Scene("x", "p"), runs, None)])[1]


def test_el_informe_separa_los_tres_tiempos(voice, monkeypatch, capsys):
    monkeypatch.setattr(bench, "voices", lambda cancel: (voice, [person(RATE).astype("float32")]))
    monkeypatch.setattr(bench, "scenes", lambda phrase, make=bench.scenes: make(phrase)[:2] if phrase == "ronda 1" else [])
    bench.main(["--parte", "comparar"])
    text = capsys.readouterr().out
    for piece in ("mismo resultado e instante que la toma completa en 2/2", "señal decisiva", "muestras disponibles", "emitida", "cola máxima",
                  "memoria del detector", "2/2 tomas completas", "no puede avisar antes de", "costes medidos, no en vivo"):
        assert piece in text
    assert "sounddevice" not in sys.modules
