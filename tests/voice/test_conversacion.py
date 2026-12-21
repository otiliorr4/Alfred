"""Práctica 16B con el núcleo real y proveedor, voz y dispositivos simulados."""
from dataclasses import replace
import json
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
from alfred.config import Settings
from alfred.model import ModelError, Reply
from alfred.prompts import STYLES
from alfred.voice import conversacion as lab
from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.dialogo import Activity, Heard
from alfred.voice.escucha import SINGLE_SECONDS, CloseError, Segmenter
from conftest import FakeModel, request
from .test_escucha import blocks
from .test_reconocer import segment

HELLO = np.zeros(10, "float32")  # El saludo ya viene sintetizado.


@pytest.fixture(autouse=True)
def no_tail(monkeypatch):
    monkeypatch.setattr(lab, "TAIL", 0)


QUIET = Heard(None, reason="sin actividad", advice="Acércate")


def heard(duration=.5):
    return Heard(np.ones(320, "float32"), monotonic(), -48., activity=Activity(1., duration))


class Talk:
    """Una sesión con guion. Al agotarse las tomas, la sesión se cancela."""

    def __init__(self, *texts, replies=(), records=None, allow=True):
        self.cancel, self.ask_now, self.events = Event(), Event(), []
        self.allow, self.on = allow, lambda key, value: None
        small, voice = Mock(), Mock(hz=16000)
        small.transcribe.side_effect = [([segment(t)], None) for t in texts]
        voice.render.return_value = np.ones(320, "float32")
        self.records = iter([heard() for _ in texts] if records is None else records)
        self.model = FakeModel(*replies)
        self.model.close = Mock()
        self.session = lab.SesionHablada(self.model)
        self.record = Mock(side_effect=self.next_record)
        self.play = Mock(side_effect=lambda samples, rate, cancel, ready: ready())
        self.app = lab.Conversation(small, voice, HELLO, self.session, record=self.record, play=self.play)

    def next_record(self, cancel, emit, **options):
        item = next(self.records, None)
        if item is None:
            self.cancel.set()
            return QUIET
        if isinstance(item, Exception):
            raise item
        return item(options) if callable(item) else item

    def emit(self, key, value):
        self.events.append((key, value))
        if key == "question":
            value.answer(self.allow)
        self.on(key, value)

    def run(self):
        """Termina por cancelación o devuelve el motivo."""
        try:
            return self.app.run(self.cancel, self.emit, self.ask_now)
        except CaptureCancelled:
            return "cancelada"

    def got(self, key):
        return [v for k, v in self.events if k == key]

    @property
    def spoken(self):
        return [c.args[0] for c in self.app.voice.render.call_args_list]


def test_conversacion_completa_con_memoria_de_la_sesion_y_tiempos():
    talk = Talk("Alfred", "¿Qué es un PID?", "¡Alfred!", "¿Y la ganancia?",
                replies=[Reply("Un controlador."), Reply("Escala el error.")])
    assert talk.run() == "cancelada"
    assert talk.spoken == ["Un controlador.", "Escala el error."]
    assert sum(c.args[0] is HELLO for c in talk.play.call_args_list) == 2
    first, second = talk.got("exchange")
    assert first.outcome == second.outcome == "respondida" and not first.manual
    for name in ("greeting", "pause", "small", "model", "voice", "total"):
        assert getattr(first, name) >= 0
    assert first.total == pytest.approx(first.pause + first.small + first.model + first.voice, abs=.05)
    # El permiso se pide una vez y la segunda consulta incluye el turno anterior.
    assert len(talk.got("question")) == 1 and len(talk.model.requests) == 2
    assert [text for _, text in talk.model.context][-4:-2] == ["¿Qué es un PID?", "Un controlador."]
    text = lab.summary(talk.got("exchange"), talk.app.rejected, talk.session.assistant.totals)
    assert "PID" not in text and "controlador" not in text and "Consultas a la IA 2" in text


@pytest.mark.parametrize("name", ["Alfredo", "Laura", "Alfred llegó temprano", "¿Qué hora es?", "Alfred, dime la hora"])
def test_solo_el_nombre_exacto_abre_la_pregunta(name):
    talk = Talk(name)
    talk.run()
    talk.play.assert_not_called()
    assert not talk.model.requests and not talk.got("exchange")
    assert sum(talk.app.rejected.values()) == 1
    # La frase descartada no llega a la pantalla ni al resumen.
    shown = repr(talk.events) + lab.summary([], talk.app.rejected, talk.session.assistant.totals)
    assert name == "Alfredo" or name not in shown


def test_una_llamada_demasiado_larga_no_saluda():
    talk = Talk("Alfred", records=[heard(1.22)])
    talk.run()
    talk.play.assert_not_called()
    assert talk.app.rejected == {"voz dudosa": 1}


@pytest.mark.parametrize("text", ["Laura", "¿Qué día soy?"])
def test_las_confusiones_de_la_16a_no_se_corrigen(text):
    talk = Talk("Alfred", text)
    talk.run()
    assert talk.model.context[-1] == ("user", text)


def test_nada_se_envia_sin_permiso_y_no_se_insiste():
    talk = Talk("Alfred", "Explica un PID", "Alfred", "Otra", allow=False)
    seen = []
    talk.on = lambda key, value: key == "question" and seen.append(talk.got("question_text"))
    assert talk.run() == "sin permiso"
    assert not talk.model.requests and talk.record.call_count == 2
    assert seen == [["Explica un PID"]]  # La persona ve el texto antes de decidir.
    assert "OpenAI" in talk.got("question")[0].question.text


def test_esperar_el_permiso_no_cuenta_como_latencia():
    with patch.object(lab.Sesion, "ask", side_effect=lambda q: Event().wait(.3) or "si"):
        slow = Talk("Alfred", "Explica un PID")
        slow.run()
    assert slow.session.waited >= .29
    turn = slow.got("exchange")[0]
    assert turn.model < .25 and turn.total < .28


def test_solo_ofrece_consultas_de_lectura_y_rechaza_lo_demas(launchers):
    talk = Talk("Alfred", "Abre GitHub", replies=[request("abrir_pagina_web", nombre="github"),
                                                  request("proponer_recuerdo", "b", texto="x", reemplaza=None),
                                                  Reply("No puedo abrir páginas aquí.")])
    talk.run()
    assert set(talk.session.assistant.agent.tools) == {
        "obtener_fecha_hora", "obtener_estado_pc", "obtener_espacio_disco"}
    names = {spec.name for spec in talk.model.requests[0].tools}
    assert names == {"obtener_fecha_hora", "obtener_estado_pc", "obtener_espacio_disco", "ejecutar_plan"}
    assert "github" not in json.dumps([spec.parameters for spec in talk.model.requests[0].tools]).lower()
    assert not any(launcher.called for launcher in launchers)
    assert len(talk.got("question")) == 1  # Solo el permiso para conversar.
    assert talk.spoken == ["No puedo abrir páginas aquí."]


def test_puede_consultar_el_reloj():
    talk = Talk("Alfred", "¿Qué hora es?", replies=[request("obtener_fecha_hora"), Reply("Son las tres.")])
    talk.run()
    assert talk.model.results[0]["ok"] and talk.spoken == ["Son las tres."]


def test_conserva_la_personalidad_configurada():
    session, model = lab.SesionHablada(), FakeModel(Reply("Hola."))
    model.close = Mock()
    settings = Settings("modelo", "ficticia", "sobrio", "")
    with patch("alfred.config.load_settings", return_value=settings), patch(
            "alfred.llm.OpenAIModel", return_value=model):
        assert session.converse("Hola", Event(), lambda key, t: key == "question" and t.answer(True)) == "Hola."
    prompt = model.requests[0].instructions
    assert STYLES["sobrio"] in prompt and "Eres Alfred" in prompt and "voz alta" in prompt
    session.close()


@pytest.mark.parametrize("stage", ["nombre", "pregunta", "transcribiendo", "pensando", "permiso", "respuesta"])
def test_esc_es_definitivo_en_cada_etapa(stage):
    talk = Talk("Alfred", "Explica un PID", "Alfred", "Otra")

    def stop(key, value):
        spoke = [v for v in talk.got("stage") if v == "hablando"]
        if (key, value) == ("stage", stage) or (stage, key) == ("permiso", "question") or (
                stage == "respuesta" and len(spoke) == 2):
            talk.cancel.set()
            talk.session.cancel()

    talk.on = stop
    assert talk.run() == "cancelada"
    assert not talk.got("exchange")
    assert len(talk.model.requests) == int(stage == "respuesta")
    assert talk.record.call_count == (1 if stage == "nombre" else 2)
    assert len(talk.spoken) == int(stage == "respuesta")


def test_esc_durante_la_consulta_descarta_la_respuesta_tardia():
    thinking, release = Event(), Event()

    def slow():
        thinking.set()
        release.wait(5)
        return Reply("Respuesta tardía.")

    talk, result = Talk("Alfred", "Explica un PID", replies=[slow]), []
    worker = Thread(target=lambda: result.append(talk.run()))
    worker.start()
    assert thinking.wait(5)
    talk.cancel.set()
    talk.session.cancel()
    worker.join(5)
    release.set()
    assert result == ["cancelada"] and not talk.spoken and not talk.got("answer")


def test_el_microfono_no_se_abre_mientras_piensa_o_habla():
    talk = Talk("Alfred", "Explica un PID")
    order = []
    talk.on = lambda key, value: key == "stage" and order.append(value)
    talk.run()
    assert order == ["nombre", "hablando", "pregunta", "transcribiendo", "pensando", "hablando", "nombre"]
    name, question = [c.kwargs for c in talk.record.call_args_list[:2]]
    assert name["seconds"] <= lab.IDLE and "phrase" not in name
    assert question["seconds"] == lab.QUESTION and question["phrase"] == lab.PHRASE
    assert question["threshold"] == -48.
    options = talk.app.small.transcribe.call_args_list
    assert [c.kwargs["max_new_tokens"] for c in options] == [64, 128]
    assert not any("hotwords" in c.kwargs for c in options)


def test_boton_pregunta_sin_nombre_y_sin_aceptar_otra_palabra():
    talk = Talk("Explica un PID")
    talk.app.source = lambda cancel, step, **options: next(i for i in range(100) if step("b", 0, 1)) + 1
    pressed = []

    def name(options):
        talk.ask_now.set()
        pressed.append(options["source"](talk.cancel, lambda *b: False))
        return QUIET

    talk.records = iter([name, heard()])
    talk.run()
    turn, = talk.got("exchange")
    assert turn.manual and turn.outcome == "respondida" and turn.greeting is None
    assert pressed == [lab.MUTE_START + 1]  # Deja pasar los ceros del arranque.
    assert not talk.app.rejected and "botón" in lab.summary([turn], {}, talk.session.assistant.totals)


@pytest.mark.parametrize(("text", "outcome", "said"), [
    ("Cancela", "cancelación verbal", []), ("No, gracias.", "cancelación verbal", []),
    ("Recuerda que uso un motor", "recuerdo no guardado", [lab.NO_MEMORY]),
    ("/salir", "pregunta dudosa", [lab.UNCLEAR]), ("x" * 501, "pregunta dudosa", [lab.UNCLEAR]),
    ("", "pregunta dudosa", [lab.UNCLEAR]),
])
def test_respuestas_locales_no_piden_permiso_ni_consultan(text, outcome, said):
    talk = Talk("Alfred", text)
    talk.run()
    assert talk.got("exchange")[0].outcome == outcome and talk.spoken == said
    assert not talk.model.requests and not talk.got("question")
    assert not talk.session.assistant.memory.list("recuerdo")


def test_espera_la_cola_del_saludo_antes_de_abrir(monkeypatch):
    monkeypatch.setattr(lab, "TAIL", .25)
    talk = Talk("Alfred", "Hola")
    with patch.object(talk.cancel, "wait", wraps=talk.cancel.wait) as pause:
        talk.run()
    assert pause.call_args_list[0].args == (.25,)


def test_pregunta_sin_voz_vuelve_a_esperar_el_nombre():
    talk = Talk("Alfred", records=[heard(), QUIET])
    talk.run()
    assert talk.got("exchange")[0].outcome == "sin actividad" and talk.got("advice") == ["Acércate"]
    assert talk.record.call_count == 3 and not talk.model.requests


@pytest.mark.parametrize("answer", ["Mira https://ejemplo.com", "- uno\n- dos: `x`", "palabra " * 60, "Uso {llaves}."])
def test_lo_que_no_se_puede_leer_queda_en_pantalla(answer):
    talk = Talk("Alfred", "Explica", replies=[Reply(answer)])
    talk.run()
    assert talk.got("answer") == [answer] and talk.spoken == [lab.ON_SCREEN]
    assert talk.got("exchange")[0].on_screen


def test_se_lee_en_tramos_y_tolera_tipografia():
    assert lab.speakable("Es “simple” — casi. Sí…") == ("Es «simple» , casi. Sí.",)
    parts = lab.speakable("Esta primera frase tiene una longitud razonable para leerla de una vez en voz alta. "
                          "Esta segunda frase completa la idea con otro detalle igual de sencillo y breve.")
    assert len(parts) == 2


def test_un_fallo_del_proveedor_se_explica_y_la_sesion_sigue():
    talk = Talk("Alfred", "Uno", "Alfred", "Dos", replies=[ModelError("OpenAI no pudo completar la consulta.")])
    talk.run()
    assert [t.outcome for t in talk.got("exchange")] == ["sin respuesta de la IA", "respondida"]
    assert talk.spoken[0] == "OpenAI no pudo completar la consulta."


@pytest.mark.parametrize("error", [CloseError("cierre"), CaptureError("sin señal")])
def test_un_fallo_del_microfono_termina_la_sesion(error):
    talk = Talk(records=[error])
    with pytest.raises(type(error)):
        talk.run()
    assert talk.record.call_count == 1


def test_salida_sin_confirmar_no_abre_la_pregunta():
    talk = Talk("Alfred")
    talk.play.side_effect = None
    with pytest.raises(CaptureError, match="salida"):
        talk.run()
    assert talk.record.call_count == 1


def test_la_sesion_termina_por_inactividad_y_por_limite():
    clock = SimpleNamespace(now=0.)

    def silence(options):
        clock.now += options["seconds"]
        return QUIET

    def chatter(options):
        clock.now += 10
        return replace(heard(), last_active=clock.now)

    with patch.object(lab, "monotonic", lambda: clock.now):
        talk = Talk(records=[silence] * 9)
        assert talk.run() == "un minuto sin llamadas" and clock.now <= lab.IDLE
        # Una voz de fondo rechazada no prolonga la espera.
        clock.now = 0.
        talk = Talk(*["otra cosa"] * 50, records=[chatter] * 50)
        assert talk.run() == "un minuto sin llamadas" and clock.now <= lab.IDLE
        # Una pregunta atendida sí la renueva.
        clock.now = 0.
        talk = Talk("Alfred", "Hola", records=[chatter, chatter] + [silence] * 9)
        assert talk.run() == "un minuto sin llamadas" and clock.now == 20 + lab.IDLE
        clock.now = 0.
        talk = Talk(*["Alfred", "Hola"] * 50, records=[chatter] * 100)
        assert talk.run() == "límite de la sesión" and clock.now <= lab.SESSION + 20


def test_frases_largas_solo_donde_se_piden():
    levels = [0]*60 + [1]*450 + [0]*60
    short, long = Segmenter(early=True), Segmenter(early=True, phrase=lab.PHRASE)
    assert not any(short.feed(b, i/50) for i, b in enumerate(blocks(levels))) and short.long_count == 1
    found = [s for i, b in enumerate(blocks(levels)) if (s := long.feed(b, i/50))]
    assert found[0].duration == 9.
    audio, small = np.ones(16000*9, "float32"), Mock()
    small.transcribe.return_value = [segment("Hola")], None
    with pytest.raises(CaptureError, match="larga"):
        lab.recognize(small, audio, Event())
    assert lab.recognize(small, audio, Event(), limit=lab.PHRASE).text == "Hola"


def test_la_escucha_acepta_otra_duracion_con_tope():
    from alfred.voice import dialogo, escucha
    source = Mock(side_effect=lambda cancel, consume, **options: [consume(b, i/50, 16000) for i, b in
                                                                 enumerate(blocks([0]*60))])
    dialogo.take(Event(), Mock(), source=source, seconds=15)
    assert source.call_args.kwargs == {"single": True, "seconds": 15}
    dialogo.take(Event(), Mock(), source=source)
    assert source.call_args.kwargs == {"single": True}
    for options, seconds in (({"single": True}, SINGLE_SECONDS), ({"single": True, "seconds": 15}, 15),
                             ({"single": True, "seconds": 999}, escucha.DURATION)):
        # Sin audio, antes del límite se avisa del arranque y después se da por terminada.
        for late, message in ((-.1, "arrancar"), (.1, "incompleta")):
            sd, now = Mock(), Mock(return_value=0)
            sd.query_devices.return_value = {"default_samplerate": 16000}
            stream = sd.InputStream.return_value
            stream.start.side_effect = lambda: setattr(now, "return_value", seconds + late)
            with patch.dict("sys.modules", {"sounddevice": sd}), patch.object(escucha, "monotonic", now):
                with pytest.raises(CaptureError, match=message):
                    escucha.listen(Event(), Mock(), **options)
            stream.close.assert_called_once()


def test_la_carga_no_lee_la_clave_ni_abre_dispositivos():
    voice = Mock(hz=16000)
    voice.render.return_value = np.ones(320, "float32")
    with patch.object(lab, "load_small"), patch.object(lab.silero, "load", return_value="detector"), \
            patch.object(lab, "motor", return_value=voice), patch("alfred.config.load_settings") as config, \
            patch.dict("sys.modules", {"sounddevice": None}):
        app = lab.load(Event())
    config.assert_not_called()
    assert app.speech == "detector" and app.session._model.client is None
    app.session.close()
