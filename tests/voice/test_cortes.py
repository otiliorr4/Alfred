"""Práctica 18A con dúplex simulado. Ninguna prueba abre el audio real ni carga Serena."""
import ast
import gc
from pathlib import Path
from random import Random
import sys
from threading import Event
from unittest.mock import Mock, patch
import weakref

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import cortes as lab
from alfred.voice import interrupcion as live
from .test_interrupcion import device

NOISE = [-60] * lab.BACKGROUND
USB, BUILTIN, SPEAKERS = "Mic USB", "Mic interno", "Bocinas"
CHOSEN = lab.Port("MME", USB), lab.Port("MME", SPEAKERS)


def info(name, inputs=0, outputs=0, api=0, rate=44100):
    return {"name": name, "hostapi": api, "max_input_channels": inputs, "max_output_channels": outputs,
            "default_samplerate": rate}


def equipment(sd, devices, defaults=(-1, -1)):
    sd.query_devices.return_value = devices
    sd.query_hostapis.return_value = [
        {"name": name, "default_input_device": defaults[0], "default_output_device": defaults[1]}
        for name in ("MME", "Windows WASAPI", "Windows WDM-KS", "Windows DirectSound")]


def fake(levels, rate=44100, **kw):
    sd, output = device(levels, rate, **kw)
    equipment(sd, [info(BUILTIN, 1, rate=rate), info(SPEAKERS, 0, 2, rate=rate), info(USB, 1, rate=rate)])
    return sd, output


def run(sd, reference=-43., cancel=None, chosen=CHOSEN, hz=44100):
    clip = np.full(hz * 4, .08, dtype="float32"), hz
    with patch.dict(sys.modules, {"sounddevice": sd}):
        return lab.measure(clip, chosen, reference, cancel or Event(), Mock())


# La toma

@pytest.mark.parametrize("rate", [44100, 48000])
def test_serena_termina_y_los_criterios_ven_la_misma_senal(rate):
    sd, output = fake(NOISE + [-43] * 90 + [-25] * 110, rate)
    take = run(sd, hz=rate)
    assert len(output) == 240 and not np.any(output[:lab.BACKGROUND])
    assert np.allclose(output[lab.BACKGROUND:], .08)  # Hasta el final, y sin el micrófono en las bocinas.
    assert take.threshold == pytest.approx(-40)
    # Hay voz desde la trama 91. Seis de ocho en la 96, ocho en la 98 y cinco ventanas seguidas en la 100.
    assert (take.level, take.consecutive, take.persistent) == (1.92, 1.96, 2.00)
    assert sd.Stream.call_count == 1 and sd.Stream.call_args.kwargs["device"] == (2, 1)
    assert sd.check_input_settings.call_args.kwargs["device"] == 2
    assert sd.check_output_settings.call_args.kwargs["device"] == 1
    sd.Stream.return_value.close.assert_called_once()


def test_convierte_la_voz_a_la_frecuencia_comun_sin_recortarla():
    sd, output = fake(NOISE + [-25] * 260, 48000)
    assert run(sd, hz=44100).level == .16
    assert sum(map(len, output[lab.BACKGROUND:])) >= 4 * 48000 and np.allclose(output[100], .08, atol=.01)


def test_la_calibracion_nunca_corta_y_fija_la_referencia():
    sd, output = fake(NOISE + [-43] * 200)
    take = run(sd, reference=None)
    assert take.sustained == pytest.approx(-43) and take.longest == 0
    assert (take.level, take.persistent, take.consecutive) == (None, None, None) and len(output) == 240


def decide(levels, reference=-43.):
    gate = lab.Detector(reference)
    for db in [-60.] * lab.BACKGROUND + list(levels):
        gate.frame(db)
    return gate.take()


@pytest.mark.parametrize(("loud", "level", "persistent", "longest"), [
    (5, None, None, 0), (6, .52, None, .06), (7, .52, None, .08), (8, .52, .60, .10), (20, .52, .60, .34)])
def test_una_rafaga_breve_se_distingue_de_la_actividad_sostenida(loud, level, persistent, longest):
    take = decide([-43.] * 20 + [-25.] * loud + [-43.] * 40)
    assert (take.level, take.persistent, take.longest) == (level, persistent, longest)


def test_un_fallo_reinicia_la_persistencia():
    burst = [-25.] * 7 + [-43.] * 5
    take = decide([-43.] * 20 + burst * 10)
    assert take.level == .52 and take.persistent is None and take.longest == .08
    take = decide([-43.] * 20 + burst * 2 + [-25.] * 8 + [-43.] * 9)
    assert take.persistent == (20 + 24 + 10) / 50  # En la quinta ventana de la última racha.


def test_igualar_el_umbral_cuenta():
    assert decide([-40.] * 20).level == .16 and decide([-40.] * 20).persistent == .24
    assert decide([-40.01] * 20).level is None


def test_las_decisiones_coinciden_con_la_definicion_y_no_miran_al_futuro():
    rng = Random(18)
    for _ in range(200):
        levels = [rng.choice((-25., -30., -43.)) for _ in range(rng.randint(12, 60))]
        loud = [db >= -40 for db in levels]
        ends = range(8, len(levels) + 1)
        six = [sum(loud[n - 8:n]) >= 6 for n in ends]
        level = next((n for n, hit in zip(ends, six) if hit), None)
        persistent = next((n for i, n in enumerate(ends) if i >= 4 and all(six[i - 4:i + 1])), None)
        take = decide(levels)
        assert take.level == (level and level / 50) and take.persistent == (persistent and persistent / 50)
        if persistent:  # Sin las tramas siguientes la decisión es la misma.
            assert decide(levels[:persistent]).persistent == take.persistent
            if persistent > 8:
                assert decide(levels[:persistent - 1]).persistent is None


@pytest.mark.parametrize(("level", "status"), [(-120, False), (-30, True), (float("nan"), False)])
def test_un_fallo_de_audio_no_deja_resultado(level, status):
    sd, _ = fake(NOISE + [level] * 200, status=status)
    with pytest.raises(lab.TrialError):
        run(sd)
    sd.Stream.return_value.close.assert_called_once()


def test_perder_el_equipo_a_mitad_invalida_aunque_ya_hubiera_corte():
    sd, _ = fake(NOISE + [-25] * 60)  # El flujo termina antes que la frase.
    with pytest.raises(lab.TrialError):
        run(sd)
    sd.Stream.return_value.close.assert_called_once()


def test_esc_antes_durante_y_justo_al_terminar():
    cancel = Event()
    cancel.set()
    sd, _ = fake(NOISE + [-25] * 200)
    with pytest.raises(InterruptedError):
        run(sd, cancel=cancel)
    sd.Stream.assert_not_called()
    cancel = Event()
    sd, output = fake(NOISE + [-25] * 200, cancel_at=(120, cancel))
    with pytest.raises(InterruptedError):
        run(sd, cancel=cancel)
    assert len(output) == 121 and not output[-1].any()
    sd.Stream.return_value.close.assert_called_once()
    cancel = Event()
    sd, _ = fake(NOISE + [-25] * 200)
    sd.Stream.return_value.close.side_effect = cancel.set
    with pytest.raises(InterruptedError):
        run(sd, cancel=cancel)


@pytest.mark.parametrize("status", [False, True])
def test_no_conserva_el_audio_del_microfono(status):
    sd, _ = fake(NOISE + [-25] * 200)
    blocks = []

    def start():
        options = sd.Stream.call_args.kwargs
        size = options["blocksize"]
        try:
            for i in range(240):
                data = np.full((size, 1), .1, dtype="float32")
                data[::2] *= -1
                blocks.append(weakref.ref(data))
                options["callback"](data, np.empty((size, 2), dtype="float32"), size, None, status and i == 200)
        except (sd.CallbackStop, sd.CallbackAbort):
            pass
        options["finished_callback"]()

    sd.Stream.return_value.start.side_effect = start
    try:
        take = run(sd)
        assert all(value is None or isinstance(value, float) for value in vars(take).values())
    except lab.TrialError:
        assert status
    sd.reset_mock()
    del start
    gc.collect()
    assert len(blocks) > 200 and not any(ref() is not None for ref in blocks)


# Equipos

def test_lista_equipos_sin_alias_ni_abrirlos():
    sd, _ = fake([])
    equipment(sd, [info("Asignador - Input", 2), info("Asignador - Output", 0, 2), info(USB, 1), info(USB, 1),
                   info(SPEAKERS, 0, 2), info(USB, 1, api=1), info(USB, 1, api=2), info(USB, 1, api=3)], (3, 4))
    with patch.dict(sys.modules, {"sounddevice": sd}):
        inputs, outputs = lab.scan(Event())
    assert [p.label for p in inputs] == ["Mic USB   ·   nombre repetido   ·   MME", "Mic USB   ·   Windows WASAPI"]
    assert [(p.copies, p.preferred) for p in inputs] == [(2, True), (1, False)]
    assert outputs == [lab.Port("MME", SPEAKERS)] and outputs[0].preferred
    sd.Stream.assert_not_called()


def test_al_cambiar_la_numeracion_sigue_al_microfono_elegido():
    sd, _ = fake(NOISE + [-43] * 200)
    steps = []
    sd._terminate.side_effect = lambda: steps.append("cerrar")
    sd._initialize.side_effect = lambda: (steps.append("abrir"),
                                          equipment(sd, [info(USB, 1), info(BUILTIN, 1), info(SPEAKERS, 0, 2)]))
    run(sd)
    assert steps == ["cerrar", "abrir"] and sd.Stream.call_args.kwargs["device"] == (0, 2)


@pytest.mark.parametrize("devices", [
    [info(BUILTIN, 1), info(SPEAKERS, 0, 2)],  # Sin el USB.
    [info(USB, 1), info(BUILTIN, 1)],  # Sin las bocinas.
    [info(USB, 1, api=1), info(SPEAKERS, 0, 2)],
])
def test_si_falta_un_equipo_avisa_sin_abrir_otro(devices):
    sd, _ = fake([])
    equipment(sd, devices)
    with pytest.raises(lab.TrialError) as error:
        run(sd)
    sd.Stream.assert_not_called()
    assert not any(name in str(error.value) for name in (USB, BUILTIN, SPEAKERS))


@pytest.mark.parametrize("devices", [
    [info(USB, 1, rate=44100), info(USB, 1, rate=48000), info(SPEAKERS, 0, 2)],
    [info(USB, 1, rate=48000), info(USB, 1, rate=44100), info(SPEAKERS, 0, 2)],  # En otro orden.
    [info(USB, 1), info(SPEAKERS, 0, 2), info(SPEAKERS, 0, 2)],
])
def test_un_nombre_repetido_no_abre_ninguno(devices):
    sd, _ = fake([])
    equipment(sd, devices)
    with patch.dict(sys.modules, {"sounddevice": sd}):
        found = lab.scan(Event())
    assert max(p.copies for ports in found for p in ports) == 2
    with pytest.raises(lab.TrialError, match="más de un equipo"):
        run(sd, chosen=(found[0][0], found[1][0]))
    sd.Stream.assert_not_called()


def test_el_mismo_nombre_en_dos_sistemas_o_en_dos_sentidos_es_valido():
    sd, _ = fake(NOISE + [-43] * 200)
    both = info(USB, 1, 2)  # Unos auriculares USB con micrófono.
    equipment(sd, [both, info(USB, 1, 2, api=1), info(SPEAKERS, 0, 2)])
    run(sd, chosen=(lab.Port("MME", USB), lab.Port("MME", USB)))
    assert sd.Stream.call_args.kwargs["device"] == (0, 0)
    run(sd, chosen=(lab.Port("Windows WASAPI", USB), lab.Port("Windows WASAPI", USB)))
    assert sd.Stream.call_args.kwargs["device"] == (1, 1)


def test_sin_formato_comun_o_de_otro_sistema_no_abre():
    sd, _ = fake([])
    sd.check_input_settings.side_effect = sd.PortAudioError()
    with pytest.raises(lab.TrialError):
        run(sd)
    sd, _ = fake([])
    equipment(sd, [info(USB, 1), info(SPEAKERS, 0, 2, api=1)])
    with pytest.raises(lab.TrialError):
        run(sd, chosen=(CHOSEN[0], lab.Port("Windows WASAPI", SPEAKERS)))
    sd.Stream.assert_not_called()


# Evaluación

def take(level=None, persistent=None, consecutive=None):
    return lab.Take(-60., -43., -40., level, persistent, consecutive, .1)


def series(**cuts):
    """Una serie completa. cuts da los cortes (6/8, persistencia) de cada tipo de toma, en orden."""
    left = {lab.ALONE: list(cuts.get("alone", ())), lab.VOICE: list(cuts.get("voice", [(2., 2.08)] * 3)),
            lab.KEYS: list(cuts.get("keys", ()))}
    return [take()] + [take(*(left[step].pop(0) if left[step] else ())) for step in lab.STEPS[1:]]


def test_diez_tomas_con_cada_tipo_en_cada_posicion():
    assert len(lab.STEPS) == 10 and lab.STEPS[0] == lab.CALIBRATION
    rounds = [lab.STEPS[i:i + 3] for i in (1, 4, 7)]
    assert all(set(r) == {lab.ALONE, lab.VOICE, lab.KEYS} for r in rounds + list(zip(*rounds)))


def test_recuentos_por_separado():
    history = series(voice=[(1.2, 1.28), (2., None), ()], alone=[(3., 3.1)], keys=[(), (4., None), (4.2, 4.4)])
    six, held = lab.score(history, "level"), lab.score(history, "persistent")
    assert (six.hits, six.early, six.missed, six.voices) == (1, 1, 1, 3)
    assert (six.alone_cuts, six.alone, six.key_cuts, six.keys) == (1, 3, 2, 3)
    assert (held.hits, held.early, held.missed, held.alone_cuts, held.key_cuts) == (0, 1, 2, 1, 1)
    text = lab.summary(history, {"repetidas": 2, "canceladas": 1, "fallidas": 0})
    assert "6/8: voz tras la señal 1/3, prematuros 1, omisiones 1, falsos cortes con Serena sola 1/3 y con teclado 2/3" in text
    assert "1.20 s, prematuro" in text and "2.00 s, 0.50 tras la señal" in text and "4.20 s, falso corte" in text
    assert "2 repetidas, 1 canceladas, 0 con error" in text and "8/8 (secundario)" in text


@pytest.mark.parametrize(("criterion", "cut", "early"), [
    ("level", 1.48, 1), ("level", 1.50, 1), ("level", 1.52, 0),
    ("persistent", 1.52, 1), ("persistent", 1.58, 1), ("persistent", 1.60, 0)])
def test_lo_que_empezo_en_la_senal_o_antes_es_prematuro(criterion, cut, early):
    s = lab.score(series(voice=[(cut, cut)]), criterion)
    assert (s.early, s.hits) == (early, 1 - early)


def voices(*takes):
    """Una serie con controles en silencio y estas tres tomas de voz."""
    left = iter(takes)
    return [next(left) if step == lab.VOICE else decide([-43.] * 200) for step in lab.STEPS]


NORMAL = [-43.] * 100 + [-25.] * 17 + [-43.] * 83


def test_una_racha_previa_no_gana_por_decidir_despues_de_la_senal():
    before = decide([-43.] * 67 + [-25.] * 8 + [-43.] * 125)  # Suena de 1.34 a 1.50 s.
    assert (before.level, before.consecutive, before.persistent) == (1.46, 1.50, 1.54)
    history = voices(before, decide(NORMAL), decide(NORMAL))
    held = lab.score(history, "persistent")
    assert (held.hits, held.early, held.missed) == (2, 1, 0) and lab.verdict(history).startswith("Ningún")
    assert "Persistencia 1.54 s, prematuro (racha desde 1.46 s)" in lab.summary(history)


def test_una_rafaga_previa_descartada_no_invalida_la_voz_posterior():
    # Siete tramas antes de la señal no bastan. La cuenta se reinicia y decide la voz.
    take = decide([-43.] * 60 + [-25.] * 7 + [-43.] * 33 + [-25.] * 17 + [-43.] * 83)
    assert (take.level, take.persistent) == (1.32, 2.20)
    history = voices(take, decide(NORMAL), decide(NORMAL))
    assert lab.score(history, "level").early == 1 and lab.score(history, "persistent").hits == 3
    assert lab.verdict(history).startswith("Solo la persistencia")
    assert "Persistencia 2.20 s, 0.70 tras la señal" in lab.summary(history)


@pytest.mark.parametrize(("first", "decided", "hits"), [(70, 1.58, 0), (71, 1.60, 1)])
def test_frontera_de_la_racha_con_tramas(first, decided, hits):
    take = decide([-43.] * (first - 1) + [-25.] * 20 + [-43.] * 60)
    assert take.persistent == decided
    assert lab.score(voices(take, decide(NORMAL), decide(NORMAL)), "persistent").hits == 2 + hits


@pytest.mark.parametrize(("cuts", "expected"), [
    ({}, "6/8 cumple"),  # Empatan: el más simple y rápido.
    ({"keys": [(4., None)]}, "Solo la persistencia"),
    ({"voice": [(2., None)] + [(2., 2.1)] * 2}, "6/8 cumple"),
    ({"voice": [(1.4, 1.60)] + [(2., 2.1)] * 2}, "Solo la persistencia"),
    ({"voice": [(1.4, 1.52)] + [(2., 2.1)] * 2}, "Ningún criterio"),
    ({"keys": [(4., 4.1)]}, "Ningún criterio"),
    ({"alone": [(4., 4.1)]}, "Ningún criterio"),
    ({"voice": [(2., 2.1)] * 2}, "Ningún criterio"),
])
def test_decision_piloto(cuts, expected):
    assert lab.verdict(series(**cuts)).startswith(expected)


def test_la_calibracion_no_cuenta_y_una_serie_corta_no_decide():
    history = [take(2., 2.1)] + series()[1:]
    assert lab.score(history, "level").alone_cuts == 0 and lab.score(history, "level").ready
    assert "incompleta" in lab.verdict(history[:-1])
    assert "referencia -43.0 dBFS · Serena sobre el fondo 17.0 dB" in lab.summary(history[:1])
    assert lab.SCRIPT not in lab.summary(history)


# Aislamiento

@pytest.mark.parametrize(("seconds", "valid"), [(4.9, False), (5.5, True), (7.1, False)])
def test_prepara_la_frase_al_ritmo_vigente(seconds, valid):
    from alfred.voice.conversacion import SPEED
    voice = Mock(hz=1000)
    voice.render.return_value = np.full(round(seconds * 1000), .1, dtype="float32")
    with patch.object(lab, "motor", return_value=voice):
        if valid:
            samples, hz = lab.prepare(Event())
            assert len(samples) == 5500 and hz == 1000
        else:
            with pytest.raises(ValueError):
                lab.prepare(Event())
    assert voice.render.call_args.args[0] == live.SCRIPT
    assert voice.render.call_args.kwargs["speed"] == lab.SPEED == SPEED


def test_no_conoce_el_chat_la_red_ni_el_reconocedor():
    root = Path(__file__).parents[2] / "src"
    allowed = {"dataclasses", "numpy", "interrupcion", "capture", "serena", "sounddevice", "math", "queue", "threading",
               "time", "tkinter", "alfred.voice", "alfred.voice.cortes", "alfred.voice.interrupcion",
               "alfred.voice.capture", None}
    for path in (root / "practica18a.py", root / "alfred/voice/cortes.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module] if isinstance(node, ast.ImportFrom) else []
            assert set(names) <= allowed
