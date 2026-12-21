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
    ("¿Qué día soy?", "fecha"), ("Laura.", "hora"), ("Laura, por favor.", "hora"),
    ("Alfred, Laura", "hora"), ("Alfred, ¿qué día soy, por favor?", "fecha"),
    ("No, Laura", "fuera de alcance"), ("Dime Laura", "fuera de alcance"),
    ("Laura, abre MATLAB", "fuera de alcance"), ("No sé qué día soy", "fuera de alcance"),
    ("No... ¿qué hora es?", "fuera de alcance"),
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


@pytest.mark.parametrize("text", ["Alfredo llegó temprano", "Alfred llegó temprano", "Alfred, abre MATLAB",
                                  "Alfredo, abre MATLAB", "Alfre", "Laura", "otro texto"])
def test_sin_llamada_aislada_no_hay_saludo_ni_segunda_toma(text):
    app = setup_dialogue(text)
    with patch.object(lab, "execute") as tool:
        row = app.run(Event(), Mock())
    app.record.assert_called_once()
    app.play.assert_not_called()
    tool.assert_not_called()
    assert row.greeting is None and row.question is None


@pytest.mark.parametrize(("question", "expected"), [("La hora", "hora"), ("Laura", "hora"),
                                                    ("¿Qué día soy?", "fecha")])
def test_alfredo_solo_tambien_saluda_y_sigue_limitado_al_reloj(question, expected):
    app, preview = setup_dialogue("¡Alfredo!", question), Mock()
    app.record.return_value = replace(app.record.return_value, activity=lab.Activity(1.5, lab.MAX_CALL))
    with patch.object(lab, "execute", wraps=lab.execute) as execute:
        row = app.run(Event(), Mock(), preview=preview)
    assert row.call == "Alfredo" and row.question == expected and row.rejected is None
    assert execute.call_args.args[0].tool.name == "obtener_fecha_hora"
    preview.assert_not_called()
    text = lab.summary([row])
    assert "1 · Alfredo · saludo" in text and "Laura" not in text and "soy" not in text
    assert f"{expected} {'directa' if question == 'La hora' else 'por confusión admitida'}" in text


@pytest.mark.parametrize("name", ["Alfred", "Alfredo"])
def test_un_nombre_con_demasiada_voz_no_saluda(name):
    app, preview = setup_dialogue(name), Mock()
    app.record.return_value = replace(app.record.return_value, activity=lab.Activity(1.5, 1.22))
    row = app.run(Event(), Mock(), preview=preview)
    assert row.call == "voz dudosa" and "más de 1.2 s" in row.advice
    app.record.assert_called_once()
    app.play.assert_not_called()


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


def feed(levels, **options):
    def source(cancel, consume, single):
        assert single
        for i, block in enumerate(blocks(levels)):
            # Tiempos de entrega irregulares. La duración la determina el audio.
            if consume(block, 100 + i/50 + i%2*.01, 16000):
                return
    return lab.take(Event(), Mock(), source=source, **options)


@pytest.mark.parametrize("noise", [5, 9])
def test_un_golpe_breve_no_agota_la_llamada_ni_altera_el_recorte(noise):
    levels = [0]*60 + [1]*noise + [0]*(90-noise) + [1]*30 + [0]*60
    continuous, _ = split(levels)
    assert [s.start for s in continuous] == [1.2, 3.]
    heard = feed(levels)
    assert heard.activity == lab.Activity(3., .60)
    np.testing.assert_array_equal(heard.audio, continuous[1].audio)


def test_un_sonido_largo_si_termina_la_escucha_y_se_describe():
    heard = feed([0]*60 + [1]*10 + [0]*80 + [1]*30 + [0]*60)
    app = setup_dialogue("palabras imprevistas")
    app.record.return_value = heard
    row = app.run(Event(), Mock())
    app.record.assert_called_once()
    app.play.assert_not_called()
    assert row.rejected == lab.Activity(1.20, .20)
    assert lab.summary([row]).endswith(f"otro texto · nombre {heard.gate_info}"
                                       " · actividad (nombre) desde 1.20 s · duración 0.20 s")


def test_solo_golpes_no_llegan_a_small_ni_hacen_hablar_a_serena():
    heard = feed(([0]*60 + [1]*5)*5 + [0]*60)
    assert heard.audio is None and heard.reason == "solo sonidos breves" and heard.advice
    app = setup_dialogue("Alfred")
    first = app.record.return_value
    app.record.side_effect = [first, heard]
    with patch.object(lab, "execute") as tool:
        row = app.run(Event(), Mock())
    assert row.question == "solo sonidos breves" and row.reply is None
    assert app.small.transcribe.call_count == app.play.call_count == 1
    tool.assert_not_called()


@pytest.mark.parametrize("threshold", [None, -48.])
def test_la_cola_del_saludo_o_hablar_pronto_no_pierden_la_frase(threshold):
    start = 3 if threshold is None else 60
    levels = [0]*3 + [1]*25 + [0]*80 if threshold is None else [1]*7 + [0]*53 + [1]*25 + [0]*80
    heard = feed(levels, threshold=threshold)
    assert heard.activity == lab.Activity(start/50, .50)
    # El umbral sale del fondo y no de la voz. También se usará en la pregunta.
    assert heard.threshold == pytest.approx(-48. if threshold else -53, abs=.1)


def test_ceros_al_arrancar_no_bajan_el_umbral():
    tone = [b for b in blocks([0]*100 + [1]*25 + [0]*70)]

    def source(cancel, consume, single):
        for i, block in enumerate([np.zeros(320, "float32")]*20 + tone):
            if consume(block, i/50, 16000):
                return
    heard = lab.take(Event(), Mock(), source=source)
    assert heard.threshold == pytest.approx(-53, abs=.1) and heard.activity == lab.Activity(2.4, .50)


@pytest.mark.parametrize(("levels", "soft", "expected"), [
    ([-80]*400, False, "Casi no llegó"), ([-48]*75 + [-40]*9 + [-48]*300, False, "Voz suave"),
    ([-48]*75 + [-40]*320, True, "no terminó"), ([-48]*400, False, "barra de nivel"),
])
def test_consejo_segun_la_causa_sin_pasar_al_resumen(levels, soft, expected):
    heard = take_levels(levels, soft=soft)
    app = setup_dialogue()
    app.record.return_value = heard
    row = app.run(Event(), Mock())
    assert heard.audio is None and expected in row.advice
    assert row.advice not in lab.summary([row])


def test_nivel_y_nombre_de_la_entrada_solo_van_a_la_pantalla():
    emit = Mock()

    def source(cancel, consume, single):
        for i, block in enumerate(blocks([0]*60 + [1]*30 + [0]*60)):
            if consume(block, i/50, 16000):
                return
    lab.take(Event(), emit, source=source)
    levels = [c.args[1] for c in emit.call_args_list if c.args[0] == "level"]
    assert levels[0][1] is False and any(h for _, h in levels) and max(db for db, _ in levels) == pytest.approx(-25, abs=.1)
    app = setup_dialogue("otro texto")
    app.device = lambda: "Micrófono de prueba"
    row = app.run(Event(), emit)
    emit.assert_any_call("device", "Micrófono de prueba")
    assert "prueba" not in repr(row) + lab.summary([row])


def test_mencion_y_llamada_dudosa_no_saludan():
    doubtful = segment("Alfred")
    doubtful.no_speech_prob = .9
    for parts, advice in [([segment("Alfred llegó")], "Di solo"), ([segment("Alfred"), doubtful], "Repite")]:
        app = setup_dialogue()
        app.small.transcribe.side_effect = [(parts, None)]
        row = app.run(Event(), Mock())
        assert row.greeting is None and advice in row.advice
        app.play.assert_not_called()


def test_pregunta_con_un_tramo_dudoso_no_consulta_el_reloj():
    app = setup_dialogue("Alfred")
    doubtful = segment("no")
    doubtful.no_speech_prob = .9
    app.small.transcribe.side_effect = [([segment("Alfred")], None), ([segment("La hora"), doubtful], None)]
    with patch.object(lab, "execute") as tool:
        assert app.run(Event(), Mock()).question == "pregunta dudosa"
    tool.assert_not_called()


def test_pausa_tras_el_saludo_y_resumen_de_descartes():
    app, cancel = setup_dialogue("Alfred", "No, gracias."), Event()
    with patch.object(cancel, "wait", wraps=cancel.wait) as pause:
        row = app.run(cancel, Mock())
    pause.assert_called_once_with(.25)
    assert row.question == "cancelación verbal"
    assert "· 2" in lab.summary([row], 2).splitlines()[-1]
    assert lab.summary([row], 0) == lab.summary([row])


@pytest.mark.parametrize("text", ["¿Qué día fue ayer?", ""])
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
    levels = [-48]*75 + [-40]*12
    normal = take_levels(levels, soft=False)
    assert normal.reason == "sin actividad" and "normal 0/80 ms" in normal.gate_info
    name = take_levels(levels, soft=True)
    assert name.activity == lab.Activity(1.5, .24)
    assert name.threshold == pytest.approx(-38)
    question = take_levels([-40]*12, soft=True, threshold=name.threshold)
    assert question.activity == lab.Activity(0, .24)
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


def test_voz_suave_respeta_recorte_normal_nombre_aislado_y_cancelacion():
    levels = [-48]*75 + [-40]*2 + [-31]*12
    heard = take_levels(levels, soft=True)
    np.testing.assert_array_equal(heard.audio, take_levels(levels, soft=False).audio)
    assert heard.gate_info.startswith("apertura normal")
    app = setup_dialogue("Alfredo llegó")
    app.record.return_value = heard
    assert app.run(Event(), Mock(), soft=True).call == "otro texto"
    app.record.assert_called_once()
    app.play.assert_not_called()
    cancel = Event()
    app.record.side_effect = lambda *a, **kw: cancel.set() or heard
    with pytest.raises(CaptureCancelled):
        app.run(cancel, Mock(), soft=True)
    app.small.transcribe.assert_called_once()


def test_voz_suave_no_relaja_el_minimo_y_la_calibracion_no_se_contamina():
    heard = take_levels([-48]*25 + [-25]*25, soft=True)
    assert heard.activity == lab.Activity(.5, .50) and heard.threshold == pytest.approx(-38)
    heard = take_levels([-48]*75 + [-40]*5, soft=True)
    assert "máx. -40.0" in heard.gate_info and "100/120 ms" in heard.gate_info
    assert take_levels([-67]*30, soft=True, threshold=-65).reason == "sin actividad"
    assert take_levels([-48]*75 + [-40]*320, soft=True).reason == "frase incompleta"


def test_limites_de_apertura_suave_y_de_cierre():
    # −42 queda 6 dB sobre el fondo. No abre, ni siquiera en modo suave.
    assert take_levels([-48]*75 + [-42]*100, soft=True).reason == "sin actividad"
    # Tras la voz, −44 está por debajo del cierre y debe contar como pausa.
    heard = take_levels([-48]*75 + [-25]*20 + [-44]*300, soft=False)
    assert heard.activity == lab.Activity(1.5, .40)


def test_entrada_con_silencio_digital_no_toma_la_voz_como_fondo():
    heard = take_levels([-130]*90 + [-25]*50 + [-130]*60, soft=False)
    assert heard.threshold == -65 and heard.activity == lab.Activity(1.8, 1.)


def test_anuncia_el_cierre_antes_de_entregar_la_frase():
    emit = Mock()

    def source(cancel, consume, single):
        for i, block in enumerate(blocks([0]*60 + [1]*30 + [0]*60)):
            if consume(block, i/50, 16000):
                return
    assert lab.take(Event(), emit, source=source).audio is not None
    assert emit.call_args_list[0].args[0] == "opening" and emit.call_args.args[0] == "closed"


def test_reloj_con_otro_permiso_no_se_ejecuta():
    run = Mock()
    with patch.object(lab, "CLOCK", replace(lab.CLOCK, permission=lab.Permission.SESSION, run=run)):
        with pytest.raises(CaptureError, match="reloj"):
            lab.answer(lab.Intent.TIME, Event())
    run.assert_not_called()
