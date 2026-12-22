"""El banco de la práctica 18A.4 con voces y Silero simulados, sin modelos ni equipos."""
from dataclasses import replace
import sys
from threading import Event
from types import SimpleNamespace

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


def test_a_ritmo_real_atiende_todos_los_bloques(studio, voice):
    short = replace(voice, clips={**voice.clips, "ronda 1": voice.clips["ronda 1"][:RATE]})
    quick = SimpleNamespace(voice=short, rate=48000, model=studio.model, reference=studio.reference)
    quick.heard = lambda scene, delay: [x[:48000] for x in studio.heard(scene, delay)[:2]] + [None]
    late, depth = bench.paced(quick, bench.scenes("ronda 1")[0], .13, (.3, None))
    assert len(late) == 50 and min(late) >= 0 and depth >= 0


def test_el_informe_separa_los_tres_tiempos(voice, monkeypatch, capsys):
    monkeypatch.setattr(bench, "voices", lambda cancel: (voice, [person(RATE).astype("float32")]))
    monkeypatch.setattr(bench, "scenes", lambda phrase, make=bench.scenes: make(phrase)[:2] if phrase == "ronda 1" else [])
    bench.main(["--parte", "comparar"])
    text = capsys.readouterr().out
    for piece in ("mismo resultado e instante que la toma completa en 2/2", "señal decisiva", "muestras disponibles", "emitida", "cola máxima",
                  "memoria del detector", "no puede avisar antes de", "costes medidos, no en vivo"):
        assert piece in text
    assert "sounddevice" not in sys.modules
