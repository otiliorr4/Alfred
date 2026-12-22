"""Práctica 17 con el núcleo real y proveedor, voz y dispositivos simulados."""
from dataclasses import replace
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
from alfred.model import Message, ModelError, Reply
from alfred.voice import continua as lab
from alfred.voice import dialogo
from alfred.voice.capture import CaptureError
from alfred.voice.escucha import MUTE_START
from conftest import FakeModel
from .test_conversacion import HELLO, QUIET, Talk, heard
from .test_reconocer import segment

FIRST = "El motor oscila al cambiar la referencia del PID. ¿Qué revisarías primero?"
SECOND, THIRD = "¿Y si reduzco esa ganancia a la mitad?", "¿Cómo comprobaría si mejoró?"
ANSWERS = [Reply("Revisa la ganancia proporcional."), Reply("Debería oscilar menos."), Reply("Mide el sobreimpulso.")]


@pytest.fixture(autouse=True)
def no_tail(monkeypatch):
    monkeypatch.setattr(lab, "TAIL", 0)
    monkeypatch.setattr(lab.conversacion, "TAIL", 0)


class Chat(Talk):
    """La misma sesión con guion, con la conversación de la 17."""

    def __init__(self, *texts, follow=True, **options):
        super().__init__(*texts, **options)
        self.session = lab.SesionContinua(self.model)
        old = self.app
        self.app = lab.Continua(old.small, old.voice, HELLO, self.session, record=self.record, play=self.play,
                                source=old.source)
        self.app.follow, self.app.warm = follow, ()  # La preparación en segundo plano tiene su prueba.

    def listens(self):
        """Qué escucha se abrió en cada llamada a record."""
        return ["seguimiento" if c.kwargs.get("start") else "pregunta" if c.kwargs.get("threshold") is not None
                and c.kwargs.get("seconds") == lab.conversacion.QUESTION else "nombre"
                for c in self.record.call_args_list]

    @property
    def greetings(self):
        return sum(c.args[0] is HELLO for c in self.play.call_args_list)


def test_una_llamada_y_dos_continuaciones_en_el_mismo_contexto():
    chat = Chat("Alfred", FIRST, SECOND, THIRD, replies=ANSWERS)
    assert chat.run() == "cancelada"
    assert chat.greetings == 1 and chat.spoken == [r.text for r in ANSWERS]
    assert chat.listens() == ["nombre", "pregunta", "seguimiento", "seguimiento", "nombre"]
    assert len(chat.got("question")) == 1 and len(chat.model.requests) == 3
    said = [text for role, text in chat.model.context if role != "app"]
    assert said[-5:] == [FIRST, ANSWERS[0].text, SECOND, ANSWERS[1].text, THIRD]
    assert [t.follow for t in chat.got("exchange")] == [False, True, True]
    block, = chat.got("block")
    assert block == lab.Block("Alfred", True, 3, "límite de continuaciones")


def test_sin_seguimiento_cada_pregunta_necesita_otra_llamada():
    chat = Chat("Alfred", FIRST, SECOND, follow=False, replies=ANSWERS)
    chat.run()
    # La segunda pregunta llega a la espera del nombre: se descarta sin enviarla.
    assert chat.listens() == ["nombre", "pregunta", "nombre", "nombre"] and len(chat.model.requests) == 1
    assert chat.got("block")[0].end == "sin seguimiento" and chat.app.rejected == {"otro texto": 1}


def test_el_seguimiento_se_elige_en_cada_sesion():
    chat = Chat("Alfred", FIRST, replies=ANSWERS)
    chat.run()
    assert chat.app.follow is False  # Se consumió al empezar.
    chat.cancel.clear()
    chat.records = iter([heard(), heard()])
    chat.app.small.transcribe.side_effect = [([segment(t)], None) for t in ("Alfred", SECOND)]
    chat.run()
    assert chat.got("block")[-1].end == "sin seguimiento"


def test_contestar_una_aclaracion_sin_llamar_otra_vez():
    chat = Chat("Alfred", "¿Qué tensión necesita mi motor?", "A doce voltios",
                replies=[Reply("¿A qué tensión lo alimentas?"), Reply("Entonces basta.")])
    chat.run()
    assert chat.model.context[-1] == ("user", "A doce voltios") and chat.greetings == 1
    assert "pregunta solo por ese dato" in chat.model.requests[0].instructions


@pytest.mark.parametrize("quiet", [QUIET, replace(QUIET, reason="solo sonidos breves"),
                                   replace(QUIET, reason="frase incompleta")])
def test_sin_voz_vuelve_en_silencio_a_esperar_el_nombre(quiet):
    chat = Chat("Alfred", FIRST, records=[heard(), heard(), quiet], replies=ANSWERS)
    chat.run()
    assert chat.listens() == ["nombre", "pregunta", "seguimiento", "nombre"]
    assert len(chat.model.requests) == 1 and chat.greetings == 1 and len(chat.spoken) == 1
    assert chat.got("block")[0].end == "sin continuación"
    assert chat.got("advice") == (["Acércate"] if quiet.reason == "frase incompleta" else [])


@pytest.mark.parametrize("answer", [Reply("Mira https://ejemplo.com"), ModelError("OpenAI no respondió.")])
def test_tras_una_respuesta_en_pantalla_o_un_fallo_no_hay_seguimiento(answer):
    chat = Chat("Alfred", FIRST, SECOND, replies=[answer])
    chat.run()
    assert chat.listens() == ["nombre", "pregunta", "nombre", "nombre"] and len(chat.model.requests) == 1
    assert chat.got("block")[0].end in ("respuesta en pantalla", "sin respuesta de la IA")


def test_una_continuacion_dudosa_no_se_envia_ni_se_repite_en_voz_alta():
    chat = Chat("Alfred", FIRST, "", replies=ANSWERS)
    chat.run()
    assert len(chat.model.requests) == 1 and chat.spoken == [ANSWERS[0].text]
    assert chat.got("advice") == [lab.UNCLEAR_FOLLOW] and chat.got("block")[0].end == "continuación dudosa"


@pytest.mark.parametrize("text", ["Eso es todo", "Gracias, eso es todo.", "Termina la conversación.",
                                  "Alfred, eso es todo."])
@pytest.mark.parametrize("when", ["pregunta", "seguimiento"])
def test_una_despedida_termina_sin_consultar_ni_reabrir(text, when):
    texts = ("Alfred", text) if when == "pregunta" else ("Alfred", FIRST, text)
    chat = Chat(*texts, "Alfred", SECOND, replies=ANSWERS)
    assert chat.run() == "despedida"
    assert len(chat.model.requests) == (when == "seguimiento") and chat.record.call_count == len(texts)
    assert chat.got("exchange")[-1].outcome == "despedida"


@pytest.mark.parametrize("text", ["No termines la conversación.", "Gracias, pero ¿y si bajo la ganancia?",
                                  "¿Eso es todo lo que puedo revisar?"])
def test_lo_que_no_es_una_despedida_exacta_sigue_la_conversacion(text):
    chat = Chat("Alfred", FIRST, text, replies=ANSWERS)
    chat.run()
    assert chat.model.context[-1] == ("user", text) and len(chat.model.requests) == 2


def test_las_cancelaciones_de_siempre_vuelven_a_esperar_el_nombre():
    chat = Chat("Alfred", FIRST, "Cancela", replies=ANSWERS)
    chat.run()
    assert len(chat.model.requests) == 1 and chat.got("block")[0].end == "cancelación verbal"


def test_alfred_en_el_seguimiento_saluda_sin_enviar_el_nombre():
    chat = Chat("Alfred", FIRST, "Alfred", SECOND, replies=ANSWERS)
    chat.run()
    assert chat.greetings == 2 and [c for _, c in chat.model.context if c == "Alfred"] == []
    assert [b.end for b in chat.got("block")] == ["nueva llamada", "sin continuación"] or \
        chat.got("block")[0].end == "nueva llamada"
    assert len(chat.got("question")) == 1


@pytest.mark.parametrize(("text", "duration"), [("Alfredo", .5), ("Alfred", 1.3)])
def test_alfredo_o_un_nombre_dudoso_en_el_seguimiento_no_activa_ni_se_envia(text, duration):
    chat = Chat("Alfred", FIRST, text, records=[heard(), heard(), heard(duration)], replies=ANSWERS)
    chat.run()
    assert chat.greetings == 1 and len(chat.model.requests) == 1
    assert chat.got("block")[0].end == "nombre dudoso" and sum(chat.app.rejected.values()) == 1


def test_un_alfred_con_pregunta_en_el_seguimiento_es_una_continuacion():
    chat = Chat("Alfred", FIRST, "Alfred, ¿y si bajo la ganancia?", replies=ANSWERS)
    chat.run()
    assert chat.model.context[-1] == ("user", "Alfred, ¿y si bajo la ganancia?") and chat.greetings == 1


def test_un_no_al_permiso_termina_sin_enviar_ni_seguir():
    chat = Chat("Alfred", FIRST, SECOND, allow=False, replies=ANSWERS)
    assert chat.run() == "sin permiso"
    assert not chat.model.requests and chat.record.call_count == 2


def test_nunca_escucha_mientras_suena_y_espera_la_cola(monkeypatch):
    monkeypatch.setattr(lab, "TAIL", .05)
    monkeypatch.setattr(lab.conversacion, "TAIL", .05)
    chat, playing, order = Chat("Alfred", FIRST, SECOND, replies=ANSWERS), [], []

    def play(samples, rate, cancel, ready):
        playing.append(True)
        ready()
        order.append("suena")
        playing.pop()

    chat.play.side_effect = play
    record = chat.record.side_effect

    def listen(cancel, emit, **options):
        assert not playing
        order.append("escucha")
        return record(cancel, emit, **options)

    chat.record.side_effect = listen
    with patch.object(chat.cancel, "wait", wraps=chat.cancel.wait) as pause:
        chat.run()
    assert order[:6] == ["escucha", "suena", "escucha", "suena", "escucha", "suena"]
    assert [c.args for c in pause.call_args_list[:2]] == [(.05,), (.05,)]  # Tras el saludo y tras la respuesta.


@pytest.mark.parametrize("stage", ["seguimiento", "transcribiendo", "pensando", "hablando"])
def test_esc_durante_la_continuacion_es_definitivo(stage):
    chat = Chat("Alfred", FIRST, SECOND, THIRD, replies=ANSWERS)
    seen = []

    def stop(key, value):
        if key == "stage":
            seen.append(value)
        if (key, value) == ("stage", stage) and seen.count("seguimiento") == 1 and (
                stage == "seguimiento" or seen.index("seguimiento") < len(seen) - 1):
            chat.cancel.set()
            chat.session.cancel()

    chat.on = stop
    assert chat.run() == "cancelada"
    assert len(chat.model.requests) == 1 + (stage == "hablando")
    assert chat.record.call_count == 3 and chat.listens()[-1] == "seguimiento"
    assert len(chat.spoken) == 1 + (stage == "hablando")


def test_esc_mientras_suena_la_respuesta_no_abre_el_seguimiento():
    chat = Chat("Alfred", FIRST, SECOND, replies=ANSWERS)

    def play(samples, rate, cancel, ready):
        ready()
        if samples is not HELLO:
            chat.cancel.set()

    chat.play.side_effect = play
    assert chat.run() == "cancelada" and chat.record.call_count == 2


def test_esc_con_la_ia_ocupada_descarta_la_continuacion_tardia():
    thinking, release = Event(), Event()

    def slow():
        thinking.set()
        release.wait(5)
        return Reply("Tardía.")

    chat, result = Chat("Alfred", FIRST, SECOND, replies=[ANSWERS[0], slow]), []
    worker = Thread(target=lambda: result.append(chat.run()))
    worker.start()
    assert thinking.wait(5)
    chat.cancel.set()
    chat.session.cancel()
    worker.join(5)
    release.set()
    assert result == ["cancelada"] and chat.spoken == [ANSWERS[0].text] and chat.record.call_count == 3


def test_los_limites_de_tiempo_no_se_prolongan_con_el_seguimiento():
    clock = SimpleNamespace(now=0.)

    def at(seconds):
        def record(options):
            clock.now += seconds
            return replace(heard(), last_active=clock.now)
        return record

    def quiet(options):
        clock.now += options["seconds"] if not options.get("start") else lab.FOLLOW
        return QUIET

    with patch.object(lab, "monotonic", lambda: clock.now), \
            patch.object(lab.conversacion, "monotonic", lambda: clock.now):
        # Si la sesión acaba antes de que quepa el seguimiento, no se abre otra escucha.
        chat = Chat("Alfred", FIRST, records=[at(lab.SESSION - 3), at(1)], replies=ANSWERS)
        assert chat.run() == "límite de la sesión" and chat.listens() == ["nombre", "pregunta"]
        assert chat.got("block")[0].end == "límite de la sesión"
        # El silencio del seguimiento no cuenta como interacción.
        clock.now = 0.
        chat = Chat("Alfred", FIRST, records=[at(1), at(1), quiet] + [quiet] * 5, replies=ANSWERS)
        assert chat.run() == "un minuto sin llamadas" and clock.now == pytest.approx(2 + lab.IDLE)
        assert chat.listens() == ["nombre", "pregunta", "seguimiento", "nombre"]


def test_el_resumen_distingue_como_empezo_cada_respuesta_sin_texto():
    chat = Chat("Alfred", FIRST, SECOND, THIRD, replies=ANSWERS)
    chat.run()
    text = lab.summary(chat.got("exchange") + chat.got("block"), chat.app.rejected,
                       chat.session.assistant.totals)
    assert "tras «Alfred» 1 · tras el botón 0 · en continuación 2" in text
    assert "2 · continuación · respondida · empezó a hablar" in text
    assert "Llamada 1 · Alfred · seguimiento activado · respuestas 3 · vuelve por límite de continuaciones" in text
    assert "Consultas a la IA 3" in text and not any(t in text for t in ("PID", "ganancia", "sobreimpulso"))
    assert "SIMULACIÓN" in lab.summary([], {}, chat.session.assistant.totals, simulated=True)


# Ventana de inicio con la captura real

def tone(frames, amplitude=.1):
    t = np.arange(320 * frames) / 16000
    return (amplitude * np.sin(2 * np.pi * 440 * t)).astype("float32").reshape(-1, 320)


def follow_take(voice_at=None, frames=60, total=1000, muted=0, clicks=(), speech=None, rng=7):
    noise = np.random.default_rng(rng).normal(0, .001, (total, 320)).astype("float32")
    noise[:muted] = 0
    if voice_at is not None:
        start = round(voice_at * 50) + muted
        noise[start:start + frames] += tone(frames)
    for c in clicks:
        noise[c + muted] += tone(1, .3)[0]
    fed, events = [], []

    def source(cancel, consume, **options):
        fed.append(options)
        for i, block in enumerate(noise):
            if consume(block, i / 50, 16000):
                return

    got = dialogo.take(Event(), lambda key, value: events.append((key, value)), source=source, threshold=-55.,
                       phrase=lab.PHRASE, start=lab.FOLLOW, speech=speech)
    return got, len([1 for k, _ in events if k == "level"]), events


def frames_fed(events):
    return max(value[1] for key, value in events if key == "listening")


@pytest.mark.parametrize("muted", [0, 20])
def test_una_voz_que_empieza_a_5_8_s_se_conserva_entera(muted):
    got, _, _ = follow_take(voice_at=5.8, frames=200, muted=muted)
    assert got.audio is not None and got.activity.start == pytest.approx(5.8 + muted / 50, abs=.05)
    assert got.activity.duration == pytest.approx(4., abs=.05)


def test_una_voz_tras_los_6_s_no_se_capta():
    got, _, events = follow_take(voice_at=6.6, frames=60)
    assert got.audio is None and got.reason == "sin actividad" and frames_fed(events) <= lab.FOLLOW + .1


def test_justo_despues_de_la_señal_tampoco_se_pierde_el_comienzo():
    got, _, _ = follow_take(voice_at=0, frames=60)
    assert got.activity.start == pytest.approx(0, abs=.03) and got.activity.duration == pytest.approx(1.2, abs=.05)


def test_el_teclado_no_alarga_la_espera_mas_alla_del_margen():
    got, _, events = follow_take(clicks=range(10, 400, 15))
    assert got.audio is None and frames_fed(events) <= lab.FOLLOW + dialogo.START_GRACE + .1


def test_el_retardo_del_detector_no_corta_una_voz_tardia():
    # Silero confirma la voz 0.3 s después de que empiece.
    late = iter([0] * (round(5.8 * 50) + 15) + [1] * 200 + [0] * 1000)
    got, _, _ = follow_take(voice_at=5.8, frames=200, speech=lambda: lambda block: bool(next(late)))
    assert got.audio is not None and got.activity.start <= 5.85 + .3


def test_la_cuenta_atras_se_muestra_y_sin_señal_es_un_error():
    _, _, events = follow_take()
    shown = [v for k, v in events if k == "window"]
    assert shown[0] == pytest.approx(lab.FOLLOW, abs=.2) and shown[-1] == pytest.approx(0, abs=.2)
    with pytest.raises(CaptureError, match="señal"):
        dialogo.take(Event(), Mock(), source=lambda cancel, consume, **o: [
            consume(np.zeros(320, "float32"), i / 50, 16000) for i in range(MUTE_START + 400)],
            threshold=-55., start=lab.FOLLOW)


def test_sin_start_la_pregunta_de_la_16b_no_se_corta_a_los_6_s():
    got = dialogo.take(Event(), Mock(), threshold=-55., phrase=lab.PHRASE,
                       source=lambda cancel, consume, **o: next(
                           (i for i, b in enumerate(np.concatenate([np.zeros((350, 320), "float32") + .001,
                                                                     tone(60), np.zeros((80, 320), "float32") + .001]))
                            if consume(b, i / 50, 16000)), None))
    assert got.audio is not None and got.activity.start == pytest.approx(7., abs=.05)


# Proveedor simulado y carga

def test_el_simulado_no_usa_red_y_cuenta_el_contexto():
    model = lab.Simulado(delay=0)
    items = [Message("user", "uno"), Message("assistant", "a"), Message("user", "dos")]
    assert "simulada uno. En esta sesión llevo un mensaje tuyo." in model.complete("", items[:1], [], 1).text
    assert "simulada dos. En esta sesión llevo dos mensajes tuyos." in model.complete("", items, [], 1).text
    slow = lab.Simulado(delay=30)
    Thread(target=slow.close).start()
    assert "simulada" in slow.complete("", [], [], 1).text  # Cerrar interrumpe la espera.


@pytest.mark.parametrize("simulated", [False, True])
def test_la_carga_no_lee_la_clave(simulated):
    voice = Mock(hz=16000)
    voice.render.return_value = np.ones(320, "float32")
    with patch.object(lab.conversacion, "load_small"), patch.object(lab.conversacion.silero, "load"), \
            patch.object(lab.conversacion, "motor", return_value=voice), \
            patch("alfred.config.load_settings") as config, patch.dict("sys.modules", {"sounddevice": None}):
        app = lab.load(Event(), simulated=simulated)
    config.assert_not_called()
    assert isinstance(app, lab.Continua) and isinstance(app.session, lab.SesionContinua) and not app.follow
    assert isinstance(app.session._model, lab.Simulado) == simulated
    assert voice.render.call_args.kwargs["speed"] == lab.conversacion.SPEED
    app.session.close()


# Referencias técnicas en la copia hablada

CODED = ("Para medir el ángulo del eje te recomiendo un sensor magnético y una placa sencilla, "
         "por ejemplo E6B2-CWZ6C, con un ESP32-S3 y un MPU-6050 que ya tengas en el taller.")


def test_la_17_deletrea_las_referencias_solo_en_la_voz():
    chat = Chat("Alfred", "¿Qué encoder uso?", "¿Y el otro modelo?",
                replies=[Reply(CODED), Reply("El encoder AB-05V funciona a 5 V.")])
    chat.run()
    assert chat.got("answer") == [CODED, "El encoder AB-05V funciona a 5 V."]  # La pantalla conserva el original.
    assert [c for r, c in chat.model.context if r == "assistant"] == [CODED]  # Lo que vio la segunda petición.
    said = chat.spoken
    assert not any(lab.MARK in text or any(ch.isdigit() for ch in text) and "voltios" not in text for text in said)
    tail = said[-4:]  # Se sintetizan a la vez, en cualquier orden.
    # «be», «guion», «cero» y «cinco» ya sonaron en la primera respuesta: cada nombre se sintetiza una vez.
    assert sorted(tail) == ["El encoder,", "a", "funciona a 5 voltios.", "uve"]
    assert said.count("seis") == 1 and said.count("ce") == 1
    assert len(chat.model.requests) == 2 and "grafía exacta" in chat.model.requests[0].instructions


def test_la_16b_lee_las_referencias_como_antes():
    talk = Talk("Alfred", "¿Qué encoder uso?", replies=[Reply("El modelo es AS5600.")])
    talk.run()
    assert talk.spoken == ["El modelo es AS5600."] and lab.Continua.codes and not lab.Conversation.codes


@pytest.mark.parametrize("answer", ["El número de serie es ab12cd34.", "Tu código de verificación es 123 456.",
                                    "La licencia es AbC1dE2.", "Serie: AB12CD34.", "**Serie:** AB12CD34.",
                                    "Tu código de verificación es QWERTY.",
                                    "El código de verificación que recibiste es XY01.",
                                    "El número de serie es abcdefgh.", "El número de serie es **abcdefgh**.",
                                    "El número de serie es abcdefgh y está en la caja.",
                                    "El número de serie es «abcdefgh» y está en la caja.",
                                    "El número de serie es **abcdefgh**, según la caja.",
                                    "Tu código de verificación es abcdefgh y caduca pronto.",
                                    "Tu código de verificación es abcdefgh. Caduca pronto.",
                                    "Tu código de verificación es 1234.",
                                    "1234 es tu código de verificación.",
                                    "**123 456** es tu código de verificación.",
                                    "123456 es tu código de verificación.",
                                    "abcdefgh es tu código de verificación.",
                                    "El código de verificación, que caduca pronto, es 1234.",
                                    "El código de verificación, que caduca pronto, es 123 456.",
                                    "Un código de acceso sirve para entrar en una cuenta."])
def test_un_dato_privado_queda_en_pantalla_y_corta_el_seguimiento(answer):
    chat = Chat("Alfred", FIRST, SECOND, replies=[Reply(answer)])
    chat.run()
    assert chat.spoken == [lab.conversacion.ON_SCREEN] and len(chat.model.requests) == 1
    assert chat.got("answer") == [answer]  # La pantalla conserva el original.
    assert chat.got("exchange")[0].screen == "contenido protegido"
    assert chat.got("block")[0].end == "respuesta en pantalla"
    assert chat.listens() == ["nombre", "pregunta", "nombre", "nombre"]  # Sin seguimiento: vuelve al nombre.
    text = lab.summary(chat.got("exchange") + chat.got("block"), chat.app.rejected, chat.session.assistant.totals)
    assert not any(t in text.casefold() for t in ("ab12", "123", "abc1", "qwerty", "xy01", "abcdefgh", "serie", "licencia"))


def test_un_codigo_de_autenticacion_en_la_primera_continuacion_impide_la_segunda():
    answer = "1234 es tu código de verificación."
    chat = Chat("Alfred", FIRST, SECOND, THIRD, replies=[ANSWERS[0], Reply(answer), ANSWERS[1]])
    chat.run()
    assert chat.spoken == [ANSWERS[0].text, lab.conversacion.ON_SCREEN] and len(chat.model.requests) == 2
    assert chat.got("answer") == [ANSWERS[0].text, answer]
    assert [t.screen for t in chat.got("exchange")] == ["", "contenido protegido"]
    assert chat.listens() == ["nombre", "pregunta", "seguimiento", "nombre", "nombre"]
    text = lab.summary(chat.got("exchange") + chat.got("block"), chat.app.rejected, chat.session.assistant.totals)
    assert "1234" not in text and "verificación" not in text


def test_un_modelo_que_empieza_como_otro_se_monta_entero():
    chat = Chat("Alfred", FIRST, replies=[Reply("Compara el ESP32 y el ESP32-S3.")])
    chat.run()
    said = chat.spoken
    assert chat.got("answer") == ["Compara el ESP32 y el ESP32-S3."]
    # El sufijo «guion, ese, tres» se monta como referencia, nunca como prosa.
    assert sorted(t for t in said if " " in t or t.endswith((",", "."))) == ["Compara el,", "y el,"]
    assert {"guion", "ese", "tres", "dos"} <= set(said) and said.count("ese") == 1


def test_esc_durante_una_respuesta_deletreada_no_lee_el_resto():
    chat = Chat("Alfred", FIRST, SECOND, replies=[Reply(CODED)])

    def play(samples, rate, cancel, ready):
        ready()
        if samples is not HELLO:
            chat.cancel.set()

    chat.play.side_effect = play
    assert chat.run() == "cancelada" and chat.play.call_count == 2 and chat.record.call_count == 2


# Silencios de una referencia, con voz simulada de duración conocida

def spelled(part, **times):
    hz = 1000
    voice = Mock(hz=hz)
    # Cada nombre suena 0.1 s y cada frase 0.5 s, rodeados del silencio que añade Serena.
    voice.render.side_effect = lambda text, rng, cancel: np.concatenate(
        [np.zeros(200), np.full(500 if " " in text or len(text) > 9 else 100, .1), np.zeros(300)]).astype("float32")
    app = lab.Continua(None, voice, HELLO, None)
    samples = app._synth(part, Event())
    loud = np.concatenate([[0], (np.abs(samples) > .01).astype(int), [0]])
    starts, ends = np.flatnonzero(np.diff(loud) == 1), np.flatnonzero(np.diff(loud) == -1)
    return samples, [round((b - a) / hz, 3) for a, b in zip(ends[:-1], starts[1:])], voice


def test_la_referencia_lleva_pausas_fijas_y_otra_antes_de_seguir():
    M = lab.MARK
    samples, gaps, voice = spelled(f"El encoder {M}AB-05V{M} funciona a 5 voltios.")
    L, D, G, B, A = lab.LETTER_GAP, lab.DIGIT_GAP, lab.GROUP_GAP, lab.BEFORE, lab.AFTER
    assert gaps == [B, L, G, G, D, G, A]  # encoder · a · be · guion · cero · cinco · uve · funciona
    assert sorted(c.args[0] for c in voice.render.call_args_list) == sorted([
        "El encoder,", "a", "be", "guion", "cero", "cinco", "uve", "funciona a 5 voltios."])
    assert samples[:200].max() == 0 and len(samples) - np.flatnonzero(samples)[-1] - 1 == 300  # Extremos intactos.


def test_al_final_no_añade_espera_y_entre_dos_referencias_usa_la_de_cierre():
    M = lab.MARK
    samples, gaps, _ = spelled(f"Compara {M}F8{M}, {M}M3{M}.")
    assert gaps == [lab.BEFORE, lab.GROUP_GAP, lab.AFTER, lab.GROUP_GAP]
    assert np.flatnonzero(samples)[-1] == len(samples) - 1  # Termina con la última letra, sin silencio añadido.


def test_la_puntuacion_tras_la_referencia_se_sustituye_por_la_pausa():
    _, gaps, voice = spelled(f"El {lab.MARK}M3{lab.MARK}: un tornillo.")
    assert "un tornillo." in [c.args[0] for c in voice.render.call_args_list] and gaps[-1] == lab.AFTER


def test_mientras_la_ia_piensa_prepara_las_cifras_y_para_al_responder():
    answered, shown, seen = Event(), Event(), []

    def slow():
        assert answered.wait(5)
        return Reply("El modelo es AB-05V.")

    chat = Chat("Alfred", FIRST, replies=[slow])
    chat.app.warm = lab.WARM
    chat.on = lambda key, value: key == "answer" and shown.set()

    def render(text, rng, cancel):
        seen.append(text)
        if text == "tres":  # La respuesta llega durante el segundo grupo de tres.
            answered.set()
            assert shown.wait(5)
        return np.ones(320, "float32")

    chat.app.voice.render.side_effect = render
    chat.run()
    # Dos grupos de tres: el segundo estaba en curso al llegar la respuesta y no empieza un tercero.
    assert {"cero", "uno", "dos", "tres"} <= set(seen) and not {"seis", "siete", "ocho", "nueve"} & set(seen)
    assert seen.count("cero") == 1 and {"El modelo es,", "a", "be", "guion", "uve"} <= set(seen)


def test_cancelar_mientras_piensa_detiene_la_preparacion():
    thinking, release, seen = Event(), Event(), []

    def slow():
        thinking.set()
        release.wait(5)
        return Reply("Tardía.")

    chat, result = Chat("Alfred", FIRST, replies=[slow]), []
    chat.app.warm = lab.WARM

    def render(text, rng, cancel):
        seen.append(text)
        if text == "uno":
            chat.cancel.set()
            chat.session.cancel()
        if cancel.is_set():
            raise InterruptedError
        return np.ones(320, "float32")

    chat.app.voice.render.side_effect = render
    worker = Thread(target=lambda: result.append(chat.run()))
    worker.start()
    worker.join(5)
    release.set()
    assert result == ["cancelada"] and set(seen) <= set(lab.WARM[:lab.PARALLEL])  # No empieza otro grupo.


def test_un_tramo_sin_referencias_se_sintetiza_como_en_la_16b():
    _, _, voice = spelled("Baja la ganancia, por favor.")
    assert [c.args[0] for c in voice.render.call_args_list] == ["Baja la ganancia, por favor."]
