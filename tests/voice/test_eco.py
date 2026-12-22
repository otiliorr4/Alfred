"""Práctica 18A.2 con sala y dúplex simulados. Ninguna prueba abre el audio real ni carga Serena o Silero."""
import ast
from dataclasses import replace
from pathlib import Path
import sys
from threading import Event
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import eco as lab
from .test_cortes import CHOSEN, SPEAKERS, USB, equipment, info

RATE = lab.RATE


def voice(seed, seconds=4., hz=RATE):
    """Ruido con sílabas y graves. Ocupa la banda de una voz sin ser ninguna."""
    rng = np.random.default_rng(seed)
    n = round(seconds * hz)
    spectrum = np.fft.rfft(rng.normal(size=n))
    f = np.fft.rfftfreq(n, 1 / hz)
    x = np.fft.irfft(spectrum * (f > 120) * (f < 6500) / (1 + f / 500), n)
    x *= np.interp(np.arange(n), np.linspace(0, n, round(seconds * 6)), rng.uniform(.1, 1, round(seconds * 6)))
    return (x * .09 / np.std(x)).astype("float32")


def sent(clip):
    return np.concatenate([np.zeros(round(lab.PRE * RATE)), clip, np.zeros(round(lab.TAIL * RATE))])


A, B = sent(voice(1)), sent(voice(2))


def room(seed=3):
    h = np.random.default_rng(seed).normal(size=900) * np.exp(-np.arange(900) / 150) * .03
    h[0] = .3
    return h


def heard(played, delay, drift=0., noise=.0005, h=None, seed=4):
    """Lo que oiría el micrófono, con delay en ms y drift en partes por millón. No usa las funciones de eco.py."""
    x = np.convolve(played, room() if h is None else h)[:len(played)]
    n = len(x)
    size = 2 ** max(17, n.bit_length())
    many = np.fft.irfft(np.fft.rfft(x, size), size * 16) * 16
    where = np.arange(n) * (1 - drift * 1e-6) - delay * RATE / 1000
    out = np.interp(where, np.arange(n * 16) / 16, many[:n * 16], left=0, right=0)
    return out + np.random.default_rng(seed).normal(size=n) * noise


@pytest.fixture(scope="module")
def model():
    return lab.fit(heard(A, 130), A).model


def reduction(take):
    return take.original - take.fixed, None if take.aligned is None else take.original - take.aligned


# Ajuste

def test_la_calibracion_encuentra_el_retardo_y_explica_el_eco():
    c = lab.fit(heard(A, 130), A)
    assert (c.model.delay + lab.LEAD) / 16 == pytest.approx(130, abs=.1) and c.model.drift == 0
    assert c.background == pytest.approx(20 * np.log10(.0005), abs=1)
    assert c.fitted == pytest.approx(c.original - c.background, abs=1) and c.fitted > 20


@pytest.mark.parametrize("drift", [-90., 30., 100.])
def test_mide_el_ritmo_de_los_relojes_y_lo_congela(drift):
    c = lab.fit(heard(A, 130, drift), A)
    assert c.model.drift == pytest.approx(drift, abs=4)
    take = lab.evaluate(heard(B, 95, drift), B, c.model)
    assert reduction(take)[1] > 15 and abs(take.final - take.shift) < .02
    still = lab.evaluate(heard(B, 95, drift), B, replace(c.model, drift=0.))
    assert reduction(still)[1] < reduction(take)[1] - 3


def test_un_rebote_mas_fuerte_que_el_sonido_directo_no_lo_deja_fuera():
    h = np.zeros(900)
    h[[0, 180]] = .2, -.35  # El rebote llega 11 ms después.
    c = lab.fit(heard(A, 130, h=h), A)
    assert (c.model.delay + lab.LEAD) / 16 == pytest.approx(130, abs=.2) and c.fitted > 25


def test_calibrar_exige_que_serena_se_oiga_y_se_parezca():
    for silent in (np.zeros(len(A)), heard(A, 130, h=np.array([1e-4]))):
        with pytest.raises(lab.TrialError, match="casi no llega"):
            lab.fit(silent, A)
    with pytest.raises(lab.TrialError, match="no se parece"):
        lab.fit(heard(B, 130), A)


# Evaluación

@pytest.mark.parametrize("shift", [-40.3, -1., 0., .0625, .25, 1.3, 60.])
@pytest.mark.parametrize("played", [A, B], ids="AB")
def test_realinea_en_los_dos_sentidos(model, played, shift):
    take = lab.evaluate(heard(played, 130 + shift, seed=5), played, model)
    fixed, aligned = reduction(take)
    assert take.shift == pytest.approx(shift, abs=.005) and take.final == pytest.approx(shift, abs=.005)
    assert aligned == pytest.approx(take.headroom, abs=2.5) and abs(take.gain) < .1
    assert lab.outcome(take) == "mejora"
    if abs(shift) >= .25:
        assert fixed < aligned - 8


EXACT = lab.Model(np.eye(1, lab.TAPS, lab.LEAD)[0], 1600 - lab.LEAD, 0.)  # Un eco idéntico, 100 ms después.


@pytest.mark.parametrize(("scale", "expected", "outcome"), [
    (.5, 6.0206, "mejora"), (1.1, 20., "mejora"), (.2, 1.938, "sin cambio claro"), (2.5, -3.522, "empeora")])
def test_los_decibelios_coinciden_con_una_reduccion_conocida(scale, expected, outcome):
    """Si el modelo predice scale veces el eco, queda |1 - scale| de la amplitud."""
    mic = np.concatenate([np.zeros(1600), A[:-1600]])
    take = lab.evaluate(mic, A, replace(EXACT, taps=EXACT.taps * scale))
    assert reduction(take) == (pytest.approx(expected, abs=.01), pytest.approx(expected, abs=.01))
    assert lab.outcome(take) == outcome and take.gain == pytest.approx(-20 * np.log10(scale), abs=.01)


def test_restar_un_eco_invertido_empeora_y_se_conserva_el_signo():
    mic = np.concatenate([np.zeros(1600), A[:-1600]])
    take = lab.evaluate(mic, A, replace(EXACT, taps=-EXACT.taps))
    assert reduction(take)[0] == pytest.approx(-6.02, abs=.01)


def test_los_tres_niveles_usan_las_mismas_muestras(model, monkeypatch):
    sizes, level = [], lab._level
    monkeypatch.setattr(lab, "_level", lambda x: sizes.append(len(x)) or level(x))
    monkeypatch.setattr(lab, "_spoken", lambda played: (9600, 73600))
    lab.evaluate(heard(A, 131), A, model)
    assert len(sizes) == 3 and len(set(sizes)) == 1


def test_lo_evaluado_no_cambia_el_ajuste_ni_el_desfase(model):
    mic, taps = heard(B, 131.3), model.taps.copy()
    clean = lab.evaluate(mic, B, model)
    begin = lab._spoken(lab._high(B))[0] + model.delay + lab.LEAD
    late = mic.copy()
    late[begin + lab.PREFIX + 400:] += np.random.default_rng(8).normal(size=len(mic) - begin - lab.PREFIX - 400) * .05
    noisy = lab.evaluate(late, B, model)
    assert (noisy.shift, noisy.gain) == (clean.shift, clean.gain) and noisy.aligned > clean.aligned + 10
    # Y al revés: el tramo que estima el desfase no se puntúa.
    early = mic.copy()
    early[begin:begin + lab.PREFIX] *= 1.05
    other = lab.evaluate(early, B, model)
    assert (other.original, other.fixed) == (clean.original, clean.fixed) and other.gain > clean.gain + .3
    assert np.array_equal(model.taps, taps)


def test_el_desfase_final_solo_informa(model, monkeypatch):
    mic, lag, calls = heard(A, 131), lab._lag, []

    def second_lies(*args):
        calls.append(args[1])
        return lag(*args) if len(calls) == 1 else (800., 3.)

    normal = lab.evaluate(mic, A, model)
    monkeypatch.setattr(lab, "_lag", second_lies)
    lied = lab.evaluate(mic, A, model)
    assert lied == replace(normal, final=50.) and calls[0] < calls[1]


def test_distingue_un_retardo_nuevo_de_un_cambio_dentro_de_la_toma(model):
    reopened = lab.evaluate(heard(A, 135), A, model)
    assert reopened.shift == pytest.approx(5, abs=.01) and abs(reopened.final - reopened.shift) < .01
    drifting = lab.evaluate(heard(A, 130, 150), A, model)
    assert drifting.final - drifting.shift == pytest.approx(150e-6 * 2.5 * 1000, abs=.08)
    mic = heard(A, 130)
    jump = np.concatenate([mic[:48000], mic[48000 - 80:-80]])  # 5 ms repetidos a mitad.
    jumped = lab.evaluate(jump, A, model)
    assert abs(jumped.shift) < .01 and jumped.final == pytest.approx(5, abs=.01)
    c = lab.Calibration(model, -60., -30., 20.)
    assert "dentro de la toma: frase B, +5.00 ms. La causa no se conoce" in lab.summary([c, reopened, jumped])
    assert "dentro de la toma" not in lab.summary([c, reopened, reopened])


def tone(played):
    t = np.arange(len(played))
    return np.where((t > 9600) & (t < 73600), .1 * np.sin(2 * np.pi * 400 * t / RATE), 0.)


@pytest.mark.parametrize("case", ["silencio", "otra frase", "ruido", "enterrada", "tono"])
def test_sin_una_senal_reconocible_el_desfase_queda_indeterminado(model, case):
    played = tone(A) if case == "tono" else A  # En un tono puro, muchos retardos encajan igual.
    mic = {"silencio": np.zeros(len(A)), "otra frase": heard(B, 130), "tono": heard(tone(A), 130),
           "enterrada": heard(A, 131, noise=.08),  # El retardo es único, pero se parece demasiado poco.
           "ruido": np.random.default_rng(6).normal(size=len(A)) * .05}[case]
    take = lab.evaluate(mic, played, model)
    assert take.shift is take.aligned is take.gain is take.speech is None
    assert np.isfinite([take.background, take.original, take.fixed]).all()
    assert lab.outcome(take) == "evidencia insuficiente"
    text = lab.summary([lab.Calibration(model, -60., -30., 20.), take, take])
    assert "Evidencia insuficiente" in text and "frase A, no se puede valorar; frase B, no se puede valorar" in text and "nan" not in text


def test_cerca_del_fondo_no_se_considera_eficaz(model):
    take = lab.Take(-60., -54.5, -58., -59., 0., 0., 0.)
    assert lab.outcome(take) == "evidencia insuficiente"
    assert lab.outcome(replace(take, original=-54.)) == "mejora"


@pytest.mark.parametrize("factor", [2, .5])
@pytest.mark.parametrize("cause", ["micrófono", "sala"])
def test_un_cambio_de_nivel_se_informa_sin_atribuirlo(model, cause, factor):
    """El mismo dato sale si cambia el micrófono o el camino del sonido. No se puede afirmar cuál."""
    mic = heard(A, 131) * factor if cause == "micrófono" else heard(A, 131, h=room() * factor)
    take = lab.evaluate(mic, A, model)
    change = 20 * np.log10(factor)
    assert take.gain == pytest.approx(change, abs=.1)
    text = lab.summary([lab.Calibration(model, -60., -30., 20.), take, take])
    assert f"nivel del eco cambió respecto a la calibración: frase A, {change:+.1f} dB" in text and "solo una explicación" in text
    assert "micrófono cambió" not in text


def test_silero_es_opcional_y_secundario(model):
    mic = heard(A, 131)
    vad = Mock(side_effect=lambda x: np.repeat(float(np.std(x) > .01), len(x) // 512))
    with_vad = lab.evaluate(mic, A, model, vad)
    assert with_vad.speech == (1., 0.) and vad.call_count == 2
    assert "Silero 100% → 0%" in lab.summary([lab.Calibration(model, -60., -30., 20.), with_vad])
    without = lab.evaluate(mic, A, model)
    assert without == replace(with_vad, speech=None)
    for broken in (Mock(side_effect=RuntimeError), Mock(return_value=np.zeros(3)),
                   Mock(side_effect=lambda x: np.full(len(x) // 512, np.nan))):
        assert lab.evaluate(mic, A, model, broken) == without


@pytest.mark.parametrize("fails_at", [0, 1])
def test_el_bufer_de_silero_se_borra_aunque_falle(model, fails_at):
    kept = []

    def vad(x):
        assert x.any()
        kept.append(x)
        if len(kept) == fails_at + 1:
            raise RuntimeError
        return np.ones(len(x) // 512)

    mic = heard(A, 131)
    take = lab.evaluate(mic, A, model, vad)
    assert len(kept) == fails_at + 1 and not any(x.any() for x in kept)
    assert take == lab.evaluate(mic, A, model) and lab.outcome(take) == "mejora"


def test_las_puntuaciones_no_dependen_del_bufer_borrado(model):
    vad = Mock(side_effect=lambda x: np.abs(x[::512]) * 0 + 1)
    view = Mock(side_effect=lambda x: x.__setitem__(slice(0, len(x) // 512), 1) or x[:len(x) // 512])
    assert lab.evaluate(heard(A, 131), A, model, vad).speech == lab.evaluate(heard(A, 131), A, model, view).speech == (1., 1.)


# La toma

def fake(delays, rate=48000, *, gain=1., status=None, stop=None, cancel=None, extra=None):
    """Cada flujo devuelve al micrófono lo que salió antes, con el retardo de su apertura. extra(trama) suma otro sonido."""
    sd = Mock()
    for name in ("PortAudioError", "CallbackAbort", "CallbackStop"):
        setattr(sd, name, type(name, (Exception,), {}))
    equipment(sd, [info("Mic interno", 1, rate=rate), info(SPEAKERS, 0, 2, rate=rate), info(USB, 1, rate=rate)])
    size, left, outputs = rate // 50, iter(delays), []
    rng = np.random.default_rng(9)

    def start():
        options, late = sd.Stream.call_args.kwargs, round(next(left) * rate / 1000)
        assert options["blocksize"] == size and late > size
        out = np.zeros((600 * size, 2), dtype="float32")
        outputs.append(out)
        try:
            for i in range(600):
                if i == stop:
                    break
                if cancel and i == cancel[0]:
                    cancel[1].set()
                a = i * size
                echo = out[max(0, a - late):max(0, a - late + size), 0]
                block = rng.normal(size=size) * .0005
                block[size - len(echo):] += gain * .3 * echo
                if extra:
                    block += extra(i)
                block = np.clip(block, -1, 1).astype("float32")  # Como cualquier convertidor.
                options["callback"](block[:, None], out[a:a + size], size, None, status == i)
        except (sd.CallbackStop, sd.CallbackAbort):
            pass
        options["finished_callback"]()

    sd.Stream.return_value.start.side_effect = start
    return sd, outputs


def clips(hz=44100, seconds=4.):
    return lab.Voice({"A": voice(1, seconds, hz), "B": voice(2, seconds, hz)}, hz)


def take(sd, step=0, model=None, cancel=None, notify=None, chosen=CHOSEN, clip=None):
    with patch.dict(sys.modules, {"sounddevice": sd}):
        return lab.measure(clip or clips(), step, chosen, model, cancel or Event(), notify or Mock())


@pytest.fixture
def buffers(monkeypatch):
    """Los búferes del micrófono que usa cada toma, para comprobar que se borran."""
    kept, stream, resample = [], lab.live._stream, lab._resample

    def spy(*args, **kw):
        kept.append(args[7])
        return stream(*args, **kw)

    def spy_resample(x, rate):
        kept.append(resample(x, rate))
        return kept[-1]

    monkeypatch.setattr(lab.live, "_stream", spy)
    monkeypatch.setattr(lab, "_resample", spy_resample)
    return kept


@pytest.mark.parametrize("rate", [44100, 48000])
def test_tres_tomas_con_retardos_distintos(rate, buffers):
    sd, outputs = fake([120, 143, 98], rate)
    phases = Mock()
    c = take(sd, notify=phases)
    history = [c, take(sd, 1, c.model), take(sd, 2, c.model)]
    assert [t.shift for t in history[1:]] == [pytest.approx(23, abs=.03), pytest.approx(-22, abs=.03)]
    assert [lab.outcome(t) for t in history[1:]] == ["mejora"] * 2 and lab.verdict(history).startswith("Mejora repetida")
    assert lab.summary(history).count("ayuda (+") == 2
    assert sd.Stream.call_count == sd.Stream.return_value.close.call_count == 3
    assert all(call.kwargs["device"] == (2, 1) for call in sd.Stream.call_args_list)
    assert [c.args[0] for c in phases.call_args_list][-1] == "analysis"
    # Solo sale la frase, con silencio alrededor. El micrófono nunca llega a las bocinas.
    before = round((.8 + lab.PRE) * rate)
    for out, name in zip(outputs, "AAB"):
        clip = lab.convertir(clips().clips[name], 44100, rate)
        assert not out[:before].any() and not out[before + len(clip):].any()
        assert np.array_equal(out[before:before + len(clip), 0], clip)
    # En cada toma: micrófono, micrófono a 16 kHz y lo entregado a 16 kHz.
    assert len(buffers) == 9 and not any(buffers[i].any() for i in (0, 1, 3, 4, 6, 7))


def test_la_referencia_es_lo_entregado_tras_el_limite_de_la_salida(monkeypatch):
    loud = lab.Voice({"A": voice(1, hz=44100) * 6, "B": voice(2)}, 44100)
    references = []
    monkeypatch.setattr(lab, "fit", lambda mic, played: references.append(played))
    sd, outputs = fake([120])
    take(sd, clip=loud)
    assert np.abs(outputs[0]).max() == pytest.approx(.95) and np.abs(loud.clips["A"]).max() > 1
    size = 48000 // 50 * 40  # Sin el fondo inicial, que no forma parte de la toma.
    delivered = lab._resample(outputs[0][size:size + len(references[0]) * 3, 0].copy(), 48000)
    assert np.allclose(references[0], delivered[:len(references[0])], atol=1e-6)


@pytest.mark.parametrize(("options", "message"), [
    ({"gain": 40.}, "saturó"), ({"status": 200}, "perdió audio"), ({"stop": 200}, "perdió audio"),
    ({"gain": 0.}, "casi no llega")])
def test_un_fallo_no_deja_audio_ni_resultado(options, message, buffers):
    sd, _ = fake([120], **options)
    with pytest.raises(lab.TrialError, match=message):
        take(sd)
    sd.Stream.return_value.close.assert_called_once()
    assert buffers and not any(b.any() for b in buffers[:2])


@pytest.mark.parametrize("at", [0, 20, 60, 200])
def test_cancelar_durante_la_captura_la_descarta(at, buffers):
    cancel = Event()
    sd, outputs = fake([120], cancel=(at, cancel))
    with pytest.raises(InterruptedError):
        take(sd, cancel=cancel)
    sd.Stream.return_value.close.assert_called_once()
    assert not buffers[0].any() and len(buffers) == 1 and not outputs[0][at * 960:].any()


def test_cancelar_durante_el_analisis_descarta_el_resultado(buffers):
    cancel = Event()
    sd, _ = fake([120])
    with pytest.raises(InterruptedError):
        take(sd, cancel=cancel, notify=lambda phase: phase == "analysis" and cancel.set())
    assert not any(b.any() for b in buffers[:2])


def test_cancelada_o_sin_el_equipo_elegido_no_abre_el_microfono():
    sd, _ = fake([])
    cancel = Event()
    cancel.set()
    with pytest.raises(InterruptedError):
        take(sd, cancel=cancel)
    for chosen, message in (((lab.cortes.Port("MME", "Otro"), CHOSEN[1]), "Falta el micrófono"),):
        with pytest.raises(lab.TrialError, match=message):
            take(sd, chosen=chosen)
    twins = [info(USB, 1), info(USB, 1), info(SPEAKERS, 0, 2)]
    equipment(sd, twins)
    with pytest.raises(lab.TrialError, match="más de un equipo"):
        take(sd)
    equipment(sd, [info(USB, 1, api=1), info(SPEAKERS, 0, 2)])
    with pytest.raises(lab.TrialError, match="mismo sistema"):
        take(sd, chosen=(lab.cortes.Port("Windows WASAPI", USB), CHOSEN[1]))
    sd.Stream.assert_not_called()


# Resultado

GOOD = lab.Take(-70., -50., -52., -65., 1., 1., 0.)
FLAT, BAD = replace(GOOD, aligned=-51.), replace(GOOD, aligned=-48.)
WEAK, LOST = replace(GOOD, background=-55.), replace(GOOD, aligned=None, shift=None, gain=None)


@pytest.mark.parametrize(("same", "new", "text"), [
    (GOOD, GOOD, "Mejora repetida"), (GOOD, FLAT, "Mejora solo con la frase A. Con la B: sin cambio claro"),
    (BAD, GOOD, "Mejora solo con la frase B. Con la A: empeora"), (BAD, FLAT, "La resta empeora"),
    (FLAT, BAD, "La resta empeora"), (FLAT, FLAT, "Sin mejora clara"), (GOOD, WEAK, "Evidencia insuficiente"),
    (LOST, GOOD, "Evidencia insuficiente"), (LOST, BAD, "Evidencia insuficiente")])
def test_la_conclusion_necesita_las_dos_tomas(model, same, new, text):
    c = lab.Calibration(model, -70., -50., 18.)
    assert lab.verdict([c, same, new]).startswith(text)
    assert lab.verdict([c, same]).startswith("Serie incompleta") and lab.verdict([c]).startswith("Serie incompleta")


@pytest.mark.parametrize(("aligned", "outcome"), [
    (-53., "mejora"), (-52.99, "sin cambio claro"), (-49.01, "sin cambio claro"), (-49., "empeora")])
def test_los_limites_estan_fijados(aligned, outcome):
    assert (lab.HEADROOM, lab.BETTER, lab.WORSE) == (6., 3., -1.)
    assert lab.outcome(replace(GOOD, aligned=aligned)) == outcome


def test_juzga_la_resta_realineada_aunque_la_fija_salga_mejor():
    assert lab.outcome(replace(GOOD, fixed=-65., aligned=-50.)) == "sin cambio claro"


def series(model, *takes):
    return lab.summary([lab.Calibration(model, -70., -50., 18.), *takes])


@pytest.mark.parametrize(("fixed", "text"), [
    (-62., "ayuda (+3.0 dB)"), (-62.1, "apenas cambia (+2.9 dB)"), (-65., "apenas cambia (+0.0 dB)"),
    (-67.9, "apenas cambia (-2.9 dB)"), (-68., "perjudica (-3.0 dB)"), (-95., "perjudica (-30.0 dB)")])
def test_el_efecto_de_realinear_conserva_el_signo(model, fixed, text):
    take = replace(GOOD, fixed=fixed)
    assert f"frase A, {text}." in series(model, take) and lab.outcome(take) == "mejora"


def test_el_efecto_se_informa_por_toma_y_no_cambia_la_conclusion(model):
    harmed = replace(GOOD, fixed=-68., aligned=-48.)  # La fija era mejor, pero no es la que se juzga.
    text = series(model, GOOD, harmed)
    assert "frase A, ayuda (+13.0 dB); frase B, perjudica (-20.0 dB)" in text
    assert "Mejora solo con la frase A. Con la B: empeora" in text
    assert "frase A, perjudica (-20.0 dB); frase B, ayuda (+13.0 dB)" in series(model, harmed, GOOD)


@pytest.mark.parametrize("blind", [WEAK, LOST])
def test_sin_evidencia_no_se_valora_el_desfase_ni_el_nivel(model, blind):
    blind = replace(blind, final=9., **({} if blind.gain is None else {"gain": 7.}))
    text = series(model, blind, GOOD)
    assert "frase A, no se puede valorar; frase B, ayuda" in text
    assert "dentro de la toma" not in text and "nivel del eco cambió" not in text


def test_un_salto_durante_la_toma_muestra_cuanto_perjudica_realinear(model):
    """Reproducción de la auditoría: el retardo vuelve al de la calibración justo tras el tramo que lo estima."""
    def jump(played):
        mic = heard(played, 135, seed=35)
        begin = lab._spoken(lab._high(played))[0] + model.delay + lab.LEAD
        k = begin + lab.PREFIX + lab.GUARD // 2
        mic[k:] = heard(played, 130, seed=35)[k:]
        return lab.evaluate(mic, played, model)

    takes = [jump(A), jump(B)]
    assert all(reduction(t)[0] > 30 and reduction(t)[1] < -1 for t in takes)
    text = series(model, *takes)
    assert text.count("perjudica (-3") == 2 and text.count("-5.00 ms") == 2 and "apenas" not in text
    assert "La resta empeora la señal" in text


def test_el_resumen_separa_la_calibracion_y_cuenta_los_descartes(model):
    c = lab.Calibration(replace(model, delay=2000, drift=31.6), -70., -50., 18.)
    text = lab.summary([c, GOOD, replace(GOOD, fixed=-49.)], {"repetidas": 1, "canceladas": 2, "fallidas": 1},
                       [(1, "Se perdió audio.")])
    assert "retardo 130.0 ms" in text and "+32 ppm" in text and "18.0 dB (no es una prueba)" in text
    assert "resta fija -49.0 (reducción -1.0 dB) · realineada -65.0 (reducción 15.0 dB)" in text
    assert "1 repetidas, 2 canceladas, 1 fallidas" in text and "Fallo en la toma 2: Se perdió audio." in text
    assert "frase A, ayuda (+13.0 dB); frase B, ayuda (+16.0 dB)" in text
    assert "Serie incompleta" in lab.summary([], failures=[(0, "Serena casi no llega")])


def test_prepara_dos_frases_distintas_y_silero_puede_faltar(monkeypatch):
    engine = Mock(hz=1000)
    engine.render.side_effect = lambda text, rng, **kw: rng.normal(size=5500) * .1
    monkeypatch.setattr(lab, "motor", lambda: engine)
    with patch.dict(sys.modules, {"faster_whisper.vad": None}):
        ready = lab.prepare(Event())
    assert ready.vad is None and not np.array_equal(ready.clips["A"], ready.clips["B"])
    assert [c.args[0] for c in engine.render.call_args_list] == list(lab.PHRASES.values())
    assert all(c.kwargs["speed"] == 1.1 for c in engine.render.call_args_list)
    assert ready.seconds(0) == ready.seconds(1) == pytest.approx(6.9)
    cancel = Event()
    cancel.set()
    with pytest.raises(InterruptedError):
        lab.prepare(cancel)


def test_no_importa_el_nucleo_ni_el_reconocedor_ni_escribe():
    source = Path(lab.__file__).read_text(encoding="utf-8")
    names = {a.name for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module or "" for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom)}
    assert names <= {"numpy", "sounddevice", "dataclasses", "contextlib", "", "capture", "cortes", "serena", "faster_whisper.vad"}
    assert not any(word in source for word in ("open(", "logging", "print(", ".save"))
