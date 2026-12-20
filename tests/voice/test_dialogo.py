"""Ciclo de llamada, consulta del reloj y cancelación sin activar dispositivos."""
from dataclasses import replace
from threading import Event
from unittest.mock import Mock, patch

import pytest

np = pytest.importorskip("numpy")
from alfred.voice import dialogo as lab
from alfred.voice.capture import CaptureCancelled, CaptureError
from .test_escucha import blocks, split
from .test_reconocer import segment


def setup_dialogue(*texts):
    small, voice = Mock(), Mock(hz=16000)
    small.transcribe.side_effect = [([segment(text)], None) for text in texts]
    voice.render.return_value = np.ones(320, "float32")
    record = Mock(return_value=lab.Heard(np.ones(320, "float32"), 1., -48.))
    play = Mock(side_effect=lambda samples, rate, cancel, ready: ready())
    return lab.Dialogue(small, voice, np.ones(320), record=record, play=play)


@pytest.mark.parametrize(("text", "expected"), [
    ("¿Qué hora es?", "hora"), ("La hora, por favor.", "hora"),
    ("Dime la fecha.", "fecha"), ("¿Qué día es hoy?", "fecha"),
    ("¡Cancela!", "cancelación verbal"), ("NO me digas la hora", "fuera de alcance"),
    ("Dime la fecha y abre MATLAB", "fuera de alcance"),
    ("¿Me puedes decir la fecha?", "fecha"), ("La fecha.", "fecha"),
    ("¿Cuál es la fecha?", "fecha"), ("Por favor, dame la fecha de hoy.", "fecha"),
    ("¿Qué horas son?", "hora"), ("Alfred, ¿me dirías la hora, por favor?", "hora"),
    ("la fecha de mañana", "fuera de alcance"), ("¿hora o fecha?", "fuera de alcance"),
    ("No, la fecha", "fuera de alcance"), ("¿Me puedes decir la fecha de ayer?", "fuera de alcance"),
    ("¿Qué día soy?", "fuera de alcance"), ("No... ¿qué hora es?", "fuera de alcance"),
    ("No me digas qué día era hoy", "fuera de alcance"),
    ("¿Qué día era hoy? Abre MATLAB", "fuera de alcance"),
])
def test_solo_frases_completas(text, expected):
    assert lab.intent(text).value == expected


@pytest.mark.parametrize(("question", "expected"), [
    ("¿Qué hora es?", "Es la una y cinco de la tarde."),
    ("Dime la fecha.", "Hoy es lunes, cuatro de mayo."),
    ("¿Qué día era hoy?", "Hoy es lunes, cuatro de mayo."),
])
def test_solo_reloj_con_fecha_local_controlada(question, expected):
    app = setup_dialogue("Alfred", question)
    emit = Mock()
    result = {"fecha_hora_local": "2026-05-04T13:05:00"}
    with patch.object(lab, "monotonic", side_effect=[3.2, 4.7]), patch.object(
            lab, "execute", wraps=lab.execute) as execute, patch.object(
            lab, "CLOCK", replace(lab.CLOCK, run=lambda: result)):
        row = app.run(Event(), emit)
    assert app.play.call_count == 2 and app.record.call_count == 2
    assert app.record.call_args.kwargs == {"threshold": -48.}
    assert app.voice.render.call_args.args[0] == expected
    assert row.greeting == pytest.approx(2.2) and row.reply == pytest.approx(3.7)
    execute.assert_called_once()
    assert execute.call_args.args[0].tool.name == "obtener_fecha_hora"
    assert all(c.kwargs == {} or "hotwords" not in c.kwargs for c in app.small.transcribe.call_args_list)
    assert expected not in lab.summary([row])


@pytest.mark.parametrize("text", ["Alfredo", "Alfred llegó temprano", "Alfred, abre MATLAB", "otro texto"])
def test_sin_llamada_aislada_no_hay_saludo_ni_segunda_toma(text):
    app = setup_dialogue(text)
    with patch.object(lab, "execute") as tool:
        row = app.run(Event(), Mock())
    app.record.assert_called_once()
    app.play.assert_not_called()
    tool.assert_not_called()
    assert row.greeting is None and row.question is None


@pytest.mark.parametrize("text", ["contenido privado", "abre MATLAB", "No, dime la fecha", "cancelar"])
def test_no_envia_ni_repite_la_entrada(text):
    app = setup_dialogue("Alfred", text)
    emit = Mock()
    with patch.object(lab, "execute") as tool:
        row = app.run(Event(), emit)
    tool.assert_not_called()
    assert text not in repr(emit.call_args_list) + lab.summary([row])
    assert app.play.call_count == (1 if text == "cancelar" else 2)


def test_reloj_sin_evidencia_no_habla():
    app = setup_dialogue("Alfred", "Dime la hora")
    with patch.object(lab, "execute", return_value=Mock(ok=True, text="dato no válido")):
        with pytest.raises(CaptureError, match="verificar"):
            app.run(Event(), Mock())
    app.play.assert_called_once()


@pytest.mark.parametrize("parts", [("al flow",), ("Alfred", "contenido privado")])
def test_vista_opcional_de_fallos_separada_del_resultado(parts, caplog):
    preview, emit = Mock(), Mock()
    app = setup_dialogue(*parts)
    row = app.run(Event(), emit, preview=preview)
    preview.assert_called_once_with(parts[-1])
    assert parts[-1] not in repr(row) + lab.summary([row]) + repr(emit.call_args_list) + caplog.text
    assert app.record.call_count == len(parts)


def test_sin_vista_si_se_reconoce_la_pregunta():
    preview = Mock()
    row = setup_dialogue("Alfred", "¿Me puedes decir la fecha?").run(Event(), Mock(), preview=preview)
    assert row.question == "fecha"
    preview.assert_not_called()


def test_espera_salida_confirmada_antes_de_abrir_otra_vez():
    app = setup_dialogue("Alfred")
    app.play.side_effect = None
    with pytest.raises(CaptureError, match="salida"):
        app.run(Event(), Mock())
    app.record.assert_called_once()


@pytest.mark.parametrize("where", ["saludo", "pausa", "consulta", "síntesis"])
def test_esc_es_definitivo(where):
    app = setup_dialogue("Alfred", "¿Qué hora es?")
    cancel = Event()

    def emit(key, value):
        if (where, key) in [("saludo", "speaking"), ("pausa", "pause"), ("síntesis", "preparing")]:
            cancel.set()

    if where == "consulta":
        def capture(*args, **kwargs):
            if "threshold" in kwargs:
                cancel.set()
            return lab.Heard(np.ones(320), 1., -48.)
        app.record.side_effect = capture
    with patch.object(lab, "execute", wraps=lab.execute) as tool, pytest.raises(CaptureCancelled):
        app.run(cancel, emit)
    assert app.record.call_count == (1 if where in ("saludo", "pausa") else 2)
    assert tool.call_count == int(where == "síntesis")
    app.play.assert_called_once()
    app.voice.render.assert_not_called()


def test_sin_actividad_o_final_incompleto_no_pasa_a_small():
    for levels, expected in [([0]*400, "sin actividad"), ([0]*300+[1]*100, "frase incompleta"),
                             ([0]*60+[1]*340, "frase incompleta")]:
        def source(cancel, consume, single):
            assert single
            for i, block in enumerate(blocks(levels)):
                if consume(block, i/50, 16000):
                    break
        heard = lab.take(Event(), Mock(), source=source)
        assert heard.audio is None and heard.reason == expected


def test_cierre_fallido_nunca_anuncia_cerrado():
    emit = Mock()
    with pytest.raises(lab.CloseError):
        lab.take(Event(), emit, source=Mock(side_effect=lab.CloseError))
    emit.assert_called_once_with("opening", None)


def test_entrada_muda_no_se_cuenta_como_control():
    def source(cancel, consume, single):
        for i in range(400):
            consume(np.zeros(320), i / 50, 16000)
    with pytest.raises(CaptureError, match="señal"):
        lab.take(Event(), Mock(), source=source)


def test_segunda_toma_no_corta_el_inicio_para_recalibrar():
    def source(cancel, consume, single):
        for i, block in enumerate(blocks([1]*15+[0]*50)):
            if consume(block, i/50, 16000):
                return
        pytest.fail("No hubo cierre por pausa")
    heard = lab.take(Event(), Mock(), threshold=-50, source=source)
    assert heard.audio is not None and heard.last_active == .28
    assert heard.activity == lab.Activity(0, .30)


def test_el_primer_sonido_puede_agotar_la_llamada_sin_alterar_el_recorte():
    levels = [0]*60 + [1]*5 + [0]*85 + [1]*30 + [0]*60
    continuous, _ = split(levels)
    assert [s.start for s in continuous] == [1.2, 3.]

    def source(cancel, consume, single):
        assert single
        for i, block in enumerate(blocks(levels)):
            # Tiempos de entrega irregulares. La duración la determina el audio.
            if consume(block, 100 + i/50 + i%2*.01, 16000):
                assert i == 114
                return
        pytest.fail("La primera pausa debió cerrar la toma")

    heard = lab.take(Event(), Mock(), source=source)
    np.testing.assert_array_equal(heard.audio, continuous[0].audio)
    app = setup_dialogue("palabras imprevistas")
    app.record.return_value = heard
    row = app.run(Event(), Mock())
    app.record.assert_called_once()
    app.play.assert_not_called()
    assert row.rejected == lab.Activity(1.20, .10)
    assert lab.summary([row]).endswith("otro texto · actividad (nombre) desde 1.20 s · duración 0.10 s")


@pytest.mark.parametrize("text", ["¿Qué día soy?", ""])
def test_pregunta_rechazada_mide_solo_la_segunda_entrada(text):
    app = setup_dialogue("Alfred", text)
    heard = app.record.return_value
    app.record.side_effect = [replace(heard, activity=lab.Activity(1.5, .6)),
                              replace(heard, activity=lab.Activity(0, .08))]
    with patch.object(lab, "execute") as tool:
        row = app.run(Event(), Mock())
    tool.assert_not_called()
    assert row.question == ("fuera de alcance" if text else "pregunta dudosa")
    assert lab.summary([row]).endswith("actividad (pregunta) desde 0.00 s · duración 0.08 s")


def test_actividad_de_consultas_validas_no_se_confunde_con_rechazos():
    app = setup_dialogue("Alfred", "¿Qué día era hoy?")
    app.record.return_value = replace(app.record.return_value, activity=lab.Activity(1.5, .6))
    row = app.run(Event(), Mock())
    assert row.question == "fecha" and row.rejected is None


def take_levels(levels, *, soft, threshold=None):
    tone = np.sin(2*np.pi*400*np.arange(320)/16000).astype("float32") * np.sqrt(2.)

    def source(cancel, consume, single):
        assert single
        for i, db in enumerate((levels + [-80]*400)[:400]):
            if consume((tone * 10**(db/20)).astype("float32"), i/50, 16000):
                return

    return lab.take(Event(), Mock(), soft=soft, threshold=threshold, source=source)


def test_voz_suave_rescata_un_tramo_sostenido_y_mantiene_el_umbral_de_cierre():
    levels = [-48]*75 + [-40]*6
    normal = take_levels(levels, soft=False)
    assert normal.reason == "sin actividad" and "normal 0/80 ms" in normal.gate_info
    name = take_levels(levels, soft=True)
    assert name.activity == lab.Activity(1.5, .12)
    assert name.threshold == pytest.approx(-38)
    question = take_levels([-40]*6, soft=True, threshold=name.threshold)
    assert question.activity == lab.Activity(0, .12)
    app = setup_dialogue("Alfred", "La hora")
    app.record.side_effect = [name, question]
    row = app.run(Event(), Mock(), soft=True)
    assert row.question == "hora"
    assert lab.summary([row]).count("apertura suave") == 2
    assert all(call.kwargs["soft"] for call in app.record.call_args_list)


@pytest.mark.parametrize("levels", [[-48]*20, [-40]*5, ([-20]*2 + [-48]*5)*10])
def test_voz_suave_no_abre_con_silencio_o_golpes_cortos(levels):
    heard = take_levels([-48]*75 + levels, soft=True)
    assert heard.audio is None and "suave" in heard.gate_info
    app = setup_dialogue()
    app.record.return_value = heard
    row = app.run(Event(), Mock(), soft=True)
    assert row.call == "sin actividad" and row.name_gate == heard.gate_info
    app.small.transcribe.assert_not_called()
    app.play.assert_not_called()
    app.record.assert_called_once()


def test_voz_suave_respeta_recorte_normal_nombre_exacto_y_cancelacion():
    levels = [-48]*75 + [-40]*2 + [-31]*12
    heard = take_levels(levels, soft=True)
    np.testing.assert_array_equal(heard.audio, take_levels(levels, soft=False).audio)
    assert heard.gate_info == "apertura normal"
    app = setup_dialogue("Alfredo")
    app.record.return_value = heard
    assert app.run(Event(), Mock(), soft=True).call == "Alfredo"
    app.record.assert_called_once()
    app.play.assert_not_called()
    cancel = Event()
    app.record.side_effect = lambda *a, **kw: cancel.set() or heard
    with pytest.raises(CaptureCancelled):
        app.run(cancel, Mock(), soft=True)
    app.small.transcribe.assert_called_once()


def test_voz_suave_excluye_calibracion_y_no_relaja_el_minimo():
    heard = take_levels([-48]*30 + [-25]*20 + [-40]*5, soft=True)
    assert "máx. -40.0" in heard.gate_info and "100/120 ms" in heard.gate_info
    assert take_levels([-67]*30, soft=True, threshold=-65).reason == "sin actividad"
    assert take_levels([-48]*75 + [-40]*320, soft=True).reason == "frase incompleta"
