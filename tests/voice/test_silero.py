"""Silero en la 16A con señales sintéticas. Sin dispositivos ni descargas."""
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("av")
from alfred.voice import dialogo, silero
from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.escucha import Segmenter
from .test_dialogo import setup_dialogue
from .test_escucha import blocks, tones


class Session:
    """Devuelve puntuaciones fijas y anota lo que recibe el modelo."""
    def __init__(self, *scores):
        self.scores, self.calls = list(scores), []

    def run(self, _, inputs):
        self.calls.append(inputs)
        score = self.scores[min(len(self.calls), len(self.scores)) - 1]
        return np.array([[score]], "float32"), inputs["h"] + 1, inputs["c"] + 2


def marked(voiced):
    """Detector doble. Sigue una lista de tramas con voz."""
    items = iter(voiced)
    return lambda: lambda block: bool(next(items))


def take(levels, voiced, **options):
    def source(cancel, consume, single):
        for i, block in enumerate(blocks(levels)):
            if consume(block, i / 50, 16000):
                return
    return dialogo.take(Event(), Mock(), source=source, speech=marked(voiced), **options)


def test_ventanas_en_orden_con_contexto_y_estado():
    session = Session(0)
    audio = np.arange(320 * 16, dtype="float32") / 1e4
    speech = silero.Speech(session)
    for i in range(16):
        speech(audio[i * 320:(i + 1) * 320])
        assert len(session.calls) <= (i + 1) * 320 // 512  # Nunca se adelanta al audio recibido.
    assert len(session.calls) >= 9
    for i, call in enumerate(session.calls):
        assert call["input"].shape == (1, 576) and call["input"].dtype == np.float32
        np.testing.assert_allclose(call["input"][0, 64:], audio[i * 512:(i + 1) * 512], atol=1e-6)
        np.testing.assert_allclose(call["input"][0, :64], audio[i * 512 - 64:i * 512] if i else 0, atol=1e-6)
        assert (call["h"] == i).all() and (call["c"] == 2 * i).all()


def test_mantenerse_en_voz_exige_menos_que_entrar():
    speech, heard = silero.Speech(Session(.4, .5, .4, .36, .34, .4)), []
    while len(speech.session.calls) < 6:
        before = len(speech.session.calls)
        voiced = speech(np.zeros(320, "float32"))
        if len(speech.session.calls) > before:
            heard.append(voiced)
    assert heard == [False, True, True, True, False, False]


@pytest.mark.parametrize("score", [np.nan, -.1, 1.1])
def test_puntuacion_invalida_descarta_la_toma_sin_detalles(score):
    speech = silero.Speech(Session(score))
    with pytest.raises(CaptureError, match="detector local"):
        for _ in range(3):
            speech(np.zeros(320, "float32"))
    broken = silero.Speech(Mock(run=Mock(side_effect=RuntimeError("detalle privado"))))
    with pytest.raises(CaptureError) as caught:
        for _ in range(3):
            broken(np.zeros(320, "float32"))
    assert "privado" not in str(caught.value) and caught.value.__suppress_context__


def test_un_ruido_largo_ya_no_agota_la_llamada():
    levels = [0]*60 + [1]*20 + [0]*70 + [1]*25 + [0]*60
    voiced = [0]*150 + [1]*25 + [0]*60
    heard = take(levels, voiced)
    assert heard.activity == dialogo.Activity(3., .5)
    assert "ruido sin voz 0.40 s" in heard.gate_info
    # 400 ms previos, la frase y el segundo de espera completo.
    assert len(heard.audio) == (20 + 25 + 50) * 320
    # Sin Silero el mismo ruido terminaba la escucha antes de la frase.
    gate = Segmenter(early=True)
    found = [e for i, b in enumerate(blocks(levels)) if (e := gate.feed(b, i/50)) is not None]
    assert found[0].start == 1.2


# Dos sílabas de 60 ms sobre el umbral de −38 y una bajada entre ellas, como en «La fecha».
SYLLABLES = [-48]*60 + [-30]*3 + [-41]*8 + [-30]*3 + [-41]*4 + [-48]*60


def take_db(levels, voiced, **options):
    def source(cancel, consume, single):
        for i, block in enumerate(tones([[(400, db)] for db in levels])):
            if consume(block, i / 50, 16000):
                return
    return dialogo.take(Event(), Mock(), source=source, speech=marked(voiced), **options)


@pytest.mark.parametrize("soft", [False, True])
@pytest.mark.parametrize("threshold", [None, -38.])
def test_una_bajada_entre_silabas_no_pierde_la_frase(soft, threshold):
    heard = take_db(SYLLABLES, [0]*60 + [1]*18 + [0]*60, soft=soft, threshold=threshold)
    assert heard.threshold == pytest.approx(-38, abs=.1)
    # Empieza en la primera sílaba y conserva los 400 ms previos y la espera completa.
    assert heard.activity == dialogo.Activity(1.2, .36)
    assert len(heard.audio) == (20 + 18 + 50) * 320


def test_solo_se_suman_tramas_de_la_misma_voz_y_cercanas():
    # Si Silero deja de oír voz entre medias, la cuenta empieza de nuevo.
    apart = [0]*60 + [1]*3 + [0]*8 + [1]*7 + [0]*60
    heard = take_db(SYLLABLES, apart)
    assert heard.audio is None and "normal 60/80 ms" in heard.gate_info
    # Picos sueltos de una voz lejana, a más de 400 ms, tampoco abren.
    far = [-48]*60 + ([-30]*2 + [-41]*20)*8 + [-48]*60
    heard = take_db(far, [0]*60 + [1]*176 + [0]*60)
    assert heard.audio is None and "normal 40/80 ms" in heard.gate_info


def test_sin_silero_las_tramas_deben_seguir_siendo_seguidas():
    gate = Segmenter(early=True)
    assert all(gate.feed(b, i/50) is None for i, b in enumerate(tones([[(400, db)] for db in SYLLABLES])))
    assert gate.max_high == 3


def test_un_ruido_continuo_no_impide_cerrar_la_frase():
    levels = [0]*60 + [1]*340
    voiced = [0]*100 + [1]*25 + [0]*275
    assert take(levels, voiced).activity == dialogo.Activity(2., .5)
    assert take(levels, [1]*400).reason == "frase incompleta"


def test_voz_durante_la_medicion_del_fondo_tambien_se_analiza():
    levels, voiced = [0]*5 + [1]*20 + [0]*80, [0]*5 + [1]*20 + [0]*80
    assert take(levels, voiced).activity == dialogo.Activity(.1, .4)


def soft_mention(cancel, consume, single):
    """«Alfred» a −25 dBFS y una continuación con voz 25 dB más débil, aún sobre el umbral."""
    levels = [-75]*60 + [-25]*25 + [-75]*19 + [-50]*50 + [-75]*60
    for i, block in enumerate(tones([[(400, db)] for db in levels])):
        if consume(block, i / 50, 16000):
            return


def test_una_mencion_que_termina_suave_no_se_recorta_ni_saluda():
    voiced = [0]*60 + [1]*25 + [0]*19 + [1]*50 + [0]*60
    heard = dialogo.take(Event(), Mock(), source=soft_mention, speech=marked(voiced))
    assert heard.activity == dialogo.Activity(1.2, 1.88)
    assert len(heard.audio) == (20 + 94 + 50) * 320
    # Aunque Small solo escriba el nombre, la duración descarta una llamada aislada.
    app = setup_dialogue("Alfred")
    app.record.return_value = heard
    row = app.run(Event(), Mock())
    app.record.assert_called_once()
    app.play.assert_not_called()
    assert row.call == "voz dudosa" and "más de 1.2 s" in row.advice and row.rejected == heard.activity


def test_small_recibe_la_continuacion_que_silero_no_reconoce():
    voiced = [0]*60 + [1]*25 + [0]*129
    heard = dialogo.take(Event(), Mock(), source=soft_mention, speech=marked(voiced))
    assert heard.activity == dialogo.Activity(1.2, .5)
    assert np.sqrt(np.mean(heard.audio[-15*320:]**2)) == pytest.approx(10**(-50/20), rel=.05)


@pytest.mark.parametrize(("duration", "greets"), [(.88, True), (1.2, True), (1.22, False)])
def test_duracion_maxima_de_una_llamada(duration, greets):
    app = setup_dialogue("Alfred", "La hora")
    first = replace(app.record.return_value, activity=dialogo.Activity(1.5, duration))
    app.record.side_effect = [first, replace(first, activity=dialogo.Activity(.5, 3.))]
    row = app.run(Event(), Mock())
    assert (row.greeting is not None) == greets
    assert row.question == ("hora" if greets else None)  # La pregunta puede ser más larga.


@pytest.mark.parametrize(("levels", "soft"), [
    ([-65]*3 + [-25]*20 + [-65]*100, False),   # Toda la voz cae en la medición del fondo.
    ([-48]*75 + [-40]*20 + [-48]*100, True)])  # Solo abre «Voz suave».
def test_te_oigo_refleja_la_apertura_efectiva(levels, soft):
    emit = Mock()

    def source(cancel, consume, single):
        for i, block in enumerate(tones([[(400, db)] for db in levels])):
            if consume(block, i / 50, 16000):
                return
    quiet = min(levels)
    heard = dialogo.take(Event(), emit, source=source, soft=soft,
                         speech=marked([db > quiet for db in levels]))
    assert heard.audio is not None
    assert any(on for _, on in (c.args[1] for c in emit.call_args_list if c.args[0] == "level"))


def test_voz_por_debajo_del_umbral_no_abre():
    heard = take([0]*400, [1]*400)
    assert heard.audio is None and heard.reason == "sin actividad"


@pytest.mark.parametrize("soft", [False, True])
def test_solo_ruido_no_llega_a_small_y_se_explica(soft):
    heard = take([0]*60 + [1]*340, [0]*400, soft=soft)
    assert heard.audio is None and heard.reason == "sin actividad"
    assert "ruido" in heard.advice and "ruido sin voz 6.80 s" in heard.gate_info
    app = setup_dialogue()
    app.record.return_value = heard
    row = app.run(Event(), Mock(), soft=soft)
    app.small.transcribe.assert_not_called()
    app.play.assert_not_called()
    assert "ruido sin voz" in dialogo.summary([row]) and heard.advice not in dialogo.summary([row])


def test_te_oigo_solo_con_voz():
    emit = Mock()

    def source(cancel, consume, single):
        for i, block in enumerate(blocks([0]*60 + [1]*20 + [0]*70 + [1]*30 + [0]*60)):
            if consume(block, i / 50, 16000):
                return
    dialogo.take(Event(), emit, source=source, speech=marked([0]*150 + [1]*30 + [0]*60))
    levels = [c.args[1] for c in emit.call_args_list if c.args[0] == "level"]
    assert [heard for db, heard in levels if db > -30] == [False]*4 + [True]*6


def test_cada_escucha_estrena_detector_y_un_fallo_no_abre_la_segunda():
    app = setup_dialogue("Alfred", "La hora")
    app.speech = Mock()
    app.run(Event(), Mock())
    assert [c.kwargs["speech"] for c in app.record.call_args_list] == [app.speech] * 2
    made = []

    def source(cancel, consume, single):
        consume(np.zeros(320, "float32") + .01, 0, 16000)
        raise CaptureCancelled

    def factory():
        made.append(silero.Speech(Session(0)))
        return made[-1]
    for _ in range(2):
        with pytest.raises(CaptureCancelled):
            dialogo.take(Event(), Mock(), source=source, speech=factory)
    assert len(made) == 2 and made[0] is not made[1]


def test_un_fallo_de_silero_cierra_la_entrada_y_se_anuncia():
    emit = Mock()

    def source(cancel, consume, single):
        for i in range(5):
            consume(np.full(320, .01, "float32"), i / 50, 16000)
    with pytest.raises(CaptureError, match="detector local"):
        dialogo.take(Event(), emit, source=source, speech=lambda: silero.Speech(Session(np.nan)))
    assert emit.call_args.args[0] == "closed"


def test_cargar_falla_sin_detalles_y_la_conversacion_recibe_el_detector():
    vad = pytest.importorskip("faster_whisper.vad")
    with patch.object(vad, "get_vad_model", side_effect=OSError("C:/ruta/privada")):
        with pytest.raises(CaptureError) as caught:
            silero.load()
    assert "ruta" not in str(caught.value)
    voice = Mock(hz=16000)
    voice.render.return_value = np.ones(320, "float32")
    with patch.object(dialogo, "load_small"), patch.object(dialogo, "motor", return_value=voice), \
            patch.object(dialogo.silero, "load", return_value="detector"):
        assert dialogo.load(Event()).speech == "detector"


@pytest.mark.parametrize("rate", [16000, 44100, 48000])
def test_pesos_incluidos_por_bloques_igual_que_de_una_vez(rate):
    """Detecta un cambio de interfaz de faster-whisper. Golpes y zumbido no son voz."""
    vad = pytest.importorskip("faster_whisper.vad")
    model, scores = vad.get_vad_model(), []

    def run(names, inputs):
        out = model.session.run(names, inputs)
        scores.append((inputs["input"][0, 64:], float(out[0].item())))
        return out
    t = np.arange(rate * 3) / rate
    rng = np.random.default_rng(16)
    audio = .02 * np.sin(2*np.pi*118*t) + .001 * rng.standard_normal(len(t))
    for at in (.7, 1.3, 2.):
        audio += (t >= at) * .3 * np.exp(-np.maximum(t - at, 0) / .06) * np.sin(2*np.pi*1900*t)
    speech, n = silero.Speech(SimpleNamespace(run=run)), rate // 50
    voiced = [speech(audio[i*n:(i+1)*n].astype("float32")) for i in range(150)]
    assert not any(voiced)
    samples = np.concatenate([w for w, _ in scores] + [np.zeros(512, "float32")])
    whole = np.asarray(model(samples)).ravel()
    # La última ventana útil se compara también. La de relleno absorbe el ajuste del adaptador.
    np.testing.assert_allclose([p for _, p in scores], whole[:-1], atol=1e-4)
