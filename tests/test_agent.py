"""Turnos completos a través del núcleo, sin API, navegador ni procesos reales."""

import _thread
import json
import threading
import time
from unittest.mock import Mock

import pytest

from alfred import agent
from alfred.agent import INCOMPLETE, NOTHING_DONE
from alfred.model import Call, ModelError, Reply, ToolResult, TransientError, Usage
from conftest import APP, DONE, HOUR, PC, WEB, plan, request


def interface(alfred):
    return alfred._interface


# Ciclo de herramientas


def test_independent_steps_are_announced_authorized_and_reported_in_order(build, launchers):
    browser, start = launchers
    alfred = build(plan((WEB, "github"), (APP, "matlab")), DONE, answers=["si", "si"])
    assert alfred.submit("Abre GitHub y MATLAB") == DONE.text
    browser.assert_called_once_with("https://github.com")
    start.assert_called_once()
    ui = interface(alfred)
    assert ui.texts("plan") == ["Abrir GitHub > Abrir MATLAB"]
    assert [q.text for q in ui.questions] == ["¿Abro GitHub en el navegador?", "¿Abro MATLAB?"]
    first, second = ui.texts("accion")
    assert "GitHub" in first and "sin verificar" in first
    assert "MATLAB" in second and "sin verificar" in second
    reply, result = alfred.model.requests[-1].items[-2:]
    assert isinstance(reply, Reply) and isinstance(result, ToolResult)
    assert result.call_id == "step1"
    assert [(step["accion"], step["ok"]) for step in alfred.model.results] == [(WEB, True), (APP, True)]


def test_dependent_steps_and_history_without_raw_tool_items(build, launchers):
    alfred = build(
        request(HOUR), request(WEB, "step2", nombre="google"), Reply("Son las siete."), DONE,
        answers=["si"],
    )
    alfred.submit("Dime la hora y luego abre Google")
    assert "fecha_hora_local" in alfred.model.requests[1].items[-1].output
    assert alfred.model.requests[2].items[-1].call_id == "step2"
    alfred.submit("¿Qué te pedí abrir?")
    items = alfred.model.requests[3].items
    assert not any(isinstance(item, (Reply, ToolResult)) for item in items)
    roles = [role for role, _ in alfred.model.context]
    assert roles == ["user", "app", "assistant", "app", "user"]
    assert "Abrir Google" in alfred.model.context[1][1]


@pytest.mark.parametrize("bad", [
    plan((WEB, "github"), (APP, "desconocida")),
    plan((WEB, "github"), (APP, "github")),
    plan((WEB, "github"), (WEB, "github")),
    plan((HOUR, None)),
    plan((HOUR, None), ("ejecutar_plan", None)),
    plan((HOUR, None), ("proponer_recuerdo", None)),
    plan(*[(HOUR, None)] * 9),
    request("ejecutar_plan", raw='{"pasos":[],"pasos":[]}'),
    request("ejecutar_plan", raw="[" * 4097),
    request("ejecutar_plan", raw='{"pasos":[null,1]}'),
    request("ejecutar_plan", raw='{"pasos":[{"accion":[],"nombre":null},{"accion":{},"nombre":[]}]}'),
    request("inexistente"),
])
def test_invalid_request_runs_nothing_and_the_model_can_correct_it(build, launchers, bad):
    """P1-2: antes el turno terminaba aquí y el modelo nunca sabía por qué."""
    browser, start = launchers
    alfred = build(bad, Reply("Lo planteo de otra manera."), answers=["si"] * 9)
    assert alfred.submit("Hazlo") == "Lo planteo de otra manera."
    [result] = alfred.model.results
    assert result["ok"] is False and "No se ejecutó nada" in result["error"]
    assert "Solicitud descartada sin ejecutar" in alfred.agent.turns[-1].record
    assert interface(alfred).questions == [] and interface(alfred).texts("plan") == []
    browser.assert_not_called()
    start.assert_not_called()


def test_a_model_that_only_makes_mistakes_does_not_loop(build):
    alfred = build(*[request("inexistente", f"paso{n}") for n in range(50)])
    assert "fuera de límite" in alfred.submit("Hazlo")
    assert len(alfred.model.requests) == agent.MAX_ACTIONS + 1


def test_denial_stops_effects_and_the_model_learns_about_it(build, launchers):
    """P1-2: un «no» detiene el resto, y el modelo puede explicarlo en este turno y el siguiente."""
    browser, start = launchers
    alfred = build(
        plan((WEB, "github"), (APP, "matlab"), (WEB, "google")), Reply("Abrí GitHub; MATLAB no."), DONE,
        answers=["si", "", "si"],
    )
    assert alfred.submit("Abre GitHub, MATLAB y Google") == "Abrí GitHub; MATLAB no."
    assert len(interface(alfred).questions) == 2
    browser.assert_called_once()
    start.assert_not_called()
    assert [step["ok"] for step in alfred.model.results] == [True, False, False]
    assert alfred.model.requests[-1].allow_tools is False

    alfred.submit("¿Por qué no se abrió MATLAB?")
    record = alfred.model.context[1][1]
    assert "Abrir MATLAB · El usuario no autorizó" in record
    assert "Abrir Google · No se ejecutó" in record


def test_failed_step_blocks_the_rest_but_allows_an_explanation(build, launchers):
    browser, start = launchers
    browser.return_value = False
    alfred = build(
        plan((WEB, "youtube"), (APP, "matlab")), Reply("El navegador no respondió."), answers=["si"] * 2
    )
    assert alfred.submit("Abre YouTube y MATLAB") == "El navegador no respondió."
    start.assert_not_called()
    failed, skipped = alfred.model.results
    assert "rechazó" in failed["error"] and "paso anterior" in skipped["error"]
    assert alfred.model.requests[-1].allow_tools is True


@pytest.mark.parametrize("again", [
    request(WEB, "step2", raw='{ "nombre" : "github" }'),
    plan((HOUR, None), (WEB, "github"), identifier="step2"),
])
def test_effects_are_never_repeated_within_a_turn(build, launchers, again):
    browser, _ = launchers
    alfred = build(request(WEB, nombre="github"), again, DONE, answers=["si"] * 3)
    assert alfred.submit("Abre GitHub") == DONE.text
    browser.assert_called_once()
    assert "ya se pidió" in alfred.model.results[0]["error"]


def test_a_failed_effect_is_not_retried_by_the_model(build, launchers):
    browser, _ = launchers
    browser.return_value = False
    alfred = build(
        request(WEB, nombre="github"), request(WEB, "step2", nombre="github"), DONE, answers=["si"] * 2
    )
    alfred.submit("Abre GitHub")
    browser.assert_called_once()


def test_readings_can_be_repeated_to_verify_a_change(build, launchers):
    """P2-5: medir, actuar y volver a medir es un uso legítimo."""
    alfred = build(
        request(HOUR), request(APP, "step2", nombre="matlab"), request(HOUR, "step3"), DONE, answers=["si"]
    )
    assert alfred.submit("Hora, abre MATLAB y otra vez la hora") == DONE.text
    assert len([t for t in interface(alfred).texts("accion") if t.startswith("Fecha")]) == 2
    assert interface(alfred).texts("plan") == []
    assert interface(alfred).texts("estado") == ["Pensando"] * 4


def test_repeated_call_identifier_stops_the_turn(build):
    alfred = build(request(HOUR), request(HOUR))
    assert "precaución" in alfred.submit("La hora")


def test_action_limit_lets_the_model_answer_but_not_act(monkeypatch, build, launchers):
    monkeypatch.setattr(agent, "MAX_ACTIONS", 1)
    alfred = build(request(HOUR), request(WEB, "step2", nombre="google"), answers=["si"])
    assert "fuera de límite" in alfred.submit("La hora y Google")
    assert alfred.model.requests[-1].allow_tools is False
    launchers[0].assert_not_called()


def test_a_plan_larger_than_the_remaining_budget_runs_nothing(monkeypatch, build, launchers):
    monkeypatch.setattr(agent, "MAX_ACTIONS", 2)
    alfred = build(request(HOUR), plan((WEB, "google"), (APP, "matlab"), identifier="step2"), DONE, answers=["si"] * 2)
    assert alfred.submit("Varias cosas") == DONE.text
    assert "límite" in alfred.model.results[0]["error"]
    launchers[0].assert_not_called()


def test_a_plan_that_fits_exactly_is_allowed(monkeypatch, build, launchers):
    monkeypatch.setattr(agent, "MAX_ACTIONS", 2)
    alfred = build(plan((WEB, "google"), (APP, "matlab")), DONE, answers=["si"] * 2)
    alfred.submit("Abre Google y MATLAB")
    launchers[0].assert_called_once()
    launchers[1].assert_called_once()


# Fallos, tiempo y cancelación


def test_failed_synthesis_keeps_what_happened_for_the_next_turn(build, launchers):
    """P1-2: la acción ya hecha se informa, no se repite y se recuerda."""
    browser, _ = launchers
    alfred = build(request(WEB, nombre="github"), ModelError("Sin conexión."), DONE, answers=["si"])
    answer = alfred.submit("Abre GitHub")
    assert "Sin conexión" in answer and "Abrir GitHub" in answer
    assert alfred.submit("Continúa") == DONE.text
    browser.assert_called_once()
    context = alfred.model.context
    assert context[0] == ("user", "Abre GitHub")
    assert "Abrir GitHub" in context[1][1] and "Sin conexión" in context[1][1]


def test_waiting_for_the_person_does_not_consume_the_turn(monkeypatch, build, launchers):
    """P2-2: confirmar con calma no debe dejar sin tiempo la respuesta."""
    clock = Mock()
    clock.monotonic.return_value = 0
    monkeypatch.setattr("alfred.agent.time", clock)
    monkeypatch.setattr("alfred.assistant.time", clock)

    def slow_yes():
        clock.monotonic.return_value += 200
        return "si"

    alfred = build(plan((WEB, "github"), (WEB, "google")), DONE, answers=[slow_yes, slow_yes])
    assert alfred.submit("Abre GitHub y Google") == DONE.text
    assert launchers[0].call_count == 2
    assert alfred.model.requests[-1].timeout == agent.REQUEST_SECONDS


def test_an_expired_permission_has_no_effect(monkeypatch, build, launchers):
    clock = Mock()
    clock.monotonic.return_value = 0
    monkeypatch.setattr("alfred.agent.time", clock)
    monkeypatch.setattr("alfred.assistant.time", clock)

    def too_late():
        clock.monotonic.return_value += 301
        return "si"

    alfred = build(request(APP, nombre="matlab"), DONE, answers=[too_late])
    assert alfred.submit("Abre MATLAB") == DONE.text
    launchers[1].assert_not_called()
    assert "caducó" in interface(alfred).texts("aviso")[0]


def test_machine_time_limit_stops_before_the_next_action(monkeypatch, build, launchers):
    clock = Mock()
    clock.monotonic.return_value = 0
    monkeypatch.setattr("alfred.agent.time", clock)

    def slow_model():
        clock.monotonic.return_value = agent.TURN_SECONDS + 1
        return request(APP, nombre="matlab")

    alfred = build(slow_model, answers=["si"])
    assert "Se agotó el tiempo" in alfred.submit("Abre MATLAB")
    launchers[1].assert_not_called()


def test_request_timeout_never_exceeds_the_remaining_turn(monkeypatch, build):
    clock = Mock()
    clock.monotonic.return_value = 0
    monkeypatch.setattr("alfred.agent.time", clock)

    def slow_tool_request():
        clock.monotonic.return_value = agent.TURN_SECONDS - 7
        return request(HOUR)

    alfred = build(slow_tool_request, DONE)
    alfred.submit("La hora")
    assert [r.timeout for r in alfred.model.requests] == [agent.REQUEST_SECONDS, 7]


def test_a_finished_answer_is_not_thrown_away_for_arriving_late(monkeypatch, build):
    clock = Mock()
    clock.monotonic.return_value = 0
    monkeypatch.setattr("alfred.agent.time", clock)

    def late():
        clock.monotonic.return_value = agent.TURN_SECONDS + 1
        return DONE

    assert build(late).submit("Hola") == DONE.text


def test_a_hung_provider_cannot_block_forever(monkeypatch, build):
    monkeypatch.setattr(agent, "REQUEST_SECONDS", -4.8)  # Vence a los 0.2 s con su margen de 5 s
    release = threading.Event()
    alfred = build(lambda: release.wait(10) and DONE)
    assert "tardó demasiado" in alfred.submit("Hola")
    release.set()
    assert len(alfred.model.requests) == 1


@pytest.mark.parametrize("stop", ["cancel", "ctrl_c"])
def test_waiting_for_the_model_can_be_interrupted(build, stop):
    """En Windows una lectura de red bloqueada no atiende Ctrl+C; por eso se espera en otro hilo."""
    release = threading.Event()
    alfred = build(lambda: release.wait(10) and DONE, DONE)
    action = alfred.cancel if stop == "cancel" else _thread.interrupt_main
    threading.Timer(0.3, action).start()
    threading.Timer(0.2, lambda: waiting.extend(t for t in threading.enumerate() if t.name == "alfred-modelo")).start()
    waiting = []
    started = time.monotonic()
    if stop == "cancel":
        assert "cancelado" in alfred.submit("Pregunta larga")
    else:
        with pytest.raises(KeyboardInterrupt):
            alfred.submit("Pregunta larga")
    assert time.monotonic() - started < 3
    assert waiting and all(thread.daemon for thread in waiting)  # No retrasa el cierre de Alfred
    release.set()
    assert alfred.submit("Otra cosa") == DONE.text
    assert "cancel" in alfred.model.context[1][1].lower()


def test_cancel_during_a_plan_prevents_the_remaining_steps(build, launchers):
    browser, start = launchers
    alfred = build(plan((WEB, "github"), (APP, "matlab")), DONE, answers=["si", "si"])
    browser.side_effect = lambda url: alfred.cancel() or True
    answer = alfred.submit("Abre GitHub y MATLAB")
    assert answer == "Turno cancelado. Antes de detenerme completé: Abrir GitHub."
    assert len(interface(alfred).questions) == 1
    start.assert_not_called()


def test_cancelling_while_an_action_works_reports_it_and_sends_nothing_more(build, launchers):
    """El efecto ya había empezado: se informa. La consulta siguiente todavía podía evitarse."""
    alfred = build(request(WEB, nombre="github"), DONE, answers=["si"])
    launchers[0].side_effect = lambda url: alfred.cancel() or True
    assert alfred.submit("Abre GitHub") == "Turno cancelado. Antes de detenerme completé: Abrir GitHub."
    assert len(alfred.model.requests) == 1
    assert "El navegador aceptó la solicitud" in alfred.agent.turns[-1].record


def test_a_turn_already_cancelled_leaves_no_trace(build):
    """Así no puede colarse en la conversación nueva si se canceló por empezarla."""
    alfred = build()
    assert alfred.agent.run("Hola", cancelled=lambda: True) == "Turno cancelado."
    assert alfred.agent.turns == () and alfred.model.requests == []


@pytest.mark.parametrize("failures, answer, sent", [
    ([TransientError("Corte.")], DONE.text, 2),
    ([TransientError("Corte."), TransientError("Otro corte.")], "Otro corte.", 2),
    ([ModelError("Clave rechazada.")], "Clave rechazada.", 1),
])
def test_only_a_transient_failure_is_retried_and_only_once(monkeypatch, build, failures, answer, sent):
    monkeypatch.setattr(agent, "RETRY_SECONDS", 0)
    alfred = build(*failures)
    assert alfred.submit("Hola") == answer
    assert len(alfred.model.requests) == sent


def test_retrying_a_request_never_repeats_an_action(monkeypatch, build, launchers):
    monkeypatch.setattr(agent, "RETRY_SECONDS", 0)
    alfred = build(request(WEB, nombre="github"), TransientError("Corte."), DONE, answers=["si"])
    assert alfred.submit("Abre GitHub") == DONE.text
    launchers[0].assert_called_once()


def test_there_is_no_retry_without_time_left(monkeypatch, build):
    monkeypatch.setattr(agent, "RETRY_SECONDS", 0)
    clock = Mock()
    clock.monotonic.return_value = 0
    monkeypatch.setattr("alfred.agent.time", clock)

    def slow_failure():
        clock.monotonic.return_value = agent.TURN_SECONDS + 1
        raise TransientError("Corte.")

    alfred = build(slow_failure)
    assert "Se agotó el tiempo" in alfred.submit("Hola")
    assert len(alfred.model.requests) == 1


def test_cancelling_during_the_retry_pause_sends_nothing_more(monkeypatch, build):
    monkeypatch.setattr(agent, "RETRY_SECONDS", 20)
    alfred = build(TransientError("Corte."))
    threading.Timer(0.3, alfred.cancel).start()
    started = time.monotonic()
    assert alfred.submit("Hola") == "Turno cancelado."
    assert time.monotonic() - started < 3
    assert len(alfred.model.requests) == 1


def test_a_request_abandoned_with_ctrl_c_is_not_sent_again(monkeypatch, build):
    """La petición original puede seguir en curso. Su fallo posterior no genera otra."""
    monkeypatch.setattr(agent, "RETRY_SECONDS", 0)
    release, failed = threading.Event(), threading.Event()

    def fails_late():
        release.wait(10)
        failed.set()
        raise TransientError("Corte.")

    alfred = build(fails_late)
    threading.Timer(0.3, _thread.interrupt_main).start()
    with pytest.raises(KeyboardInterrupt):
        alfred.submit("Hola")
    release.set()
    assert failed.wait(5)
    time.sleep(0.2)
    assert len(alfred.model.requests) == 1


def test_an_answer_that_arrives_with_the_cancellation_is_discarded(build):
    alfred = build()
    alfred.model.script = [lambda: alfred.cancel() or Reply("Demasiado tarde")]
    assert alfred.submit("Hola") == "Turno cancelado."


def test_a_late_cancel_does_not_affect_the_next_turn(build):
    alfred = build(DONE, DONE)
    alfred.submit("Hola")
    alfred.cancel()
    assert alfred.submit("Sigue") == DONE.text


def test_control_c_while_authorizing_runs_nothing_and_is_recorded(build, launchers):
    browser, start = launchers
    alfred = build(plan((WEB, "github"), (APP, "matlab")), DONE, answers=[KeyboardInterrupt()])
    with pytest.raises(KeyboardInterrupt):
        alfred.submit("Abre GitHub y MATLAB")
    browser.assert_not_called()
    start.assert_not_called()
    assert alfred.submit("¿Qué pasó?") == DONE.text
    record = alfred.model.context[1][1]
    assert "Abrir GitHub · No se ejecutó" in record and "canceló" in record


def test_control_c_during_an_action_admits_that_its_result_is_unknown(build, launchers):
    """Antes del permiso no hubo efecto; después ya no se puede asegurar."""
    launchers[0].side_effect = KeyboardInterrupt
    alfred = build(request(WEB, nombre="github"), answers=["si"])
    with pytest.raises(KeyboardInterrupt):
        alfred.submit("Abre GitHub")
    assert "Abrir GitHub · Interrumpida. Resultado desconocido." in alfred.agent.turns[-1].record


def test_internal_error_is_recorded_and_raised(build):
    alfred = build(ZeroDivisionError("privado"), DONE)
    with pytest.raises(ZeroDivisionError):
        alfred.submit("Hola")
    alfred.submit("Sigue")
    assert "error interno" in alfred.model.context[1][1]
    assert "privado" not in str(alfred.model.context)


# Historial


def test_history_is_bounded_and_resets(build):
    alfred = build()
    for number in range(agent.MAX_TURNS + 2):
        alfred.submit(f"Pregunta {number}")
    questions = [text for role, text in alfred.model.context if role == "user"]
    assert questions[0] == "Pregunta 1" and len(questions) == agent.MAX_TURNS + 1
    assert ("assistant", DONE.text) in alfred.model.context
    alfred.new_conversation()
    alfred.submit("Empezamos")
    assert [text for role, text in alfred.model.context if role == "user"] == ["Empezamos"]


def test_a_long_turn_never_erases_itself(build):
    """P2-1: pregunta y respuesta largas dejaban vacío el historial."""
    long_answer = Reply("inicio " + "r" * 40_000 + " final")
    alfred = build(DONE, long_answer, DONE)
    alfred.submit("Mi proyecto es un robot")
    alfred.submit("p" * agent.MAX_MESSAGE)
    alfred.submit("Resume eso")
    answer = [text for role, text in alfred.model.context if role == "assistant"][-1]
    assert answer.startswith("inicio") and answer.endswith("final") and "recortado" in answer
    assert sum(turn.size for turn in alfred.agent.turns) <= agent.HISTORY_CHARS


def test_old_turns_leave_first_when_the_character_budget_is_full(build):
    alfred = build()
    for letter in "abcd":
        alfred.submit(letter * 12_000)
    kept = [turn.message[0] for turn in alfred.agent.turns]
    assert kept == ["c", "d"]


@pytest.mark.parametrize("size, answer", [
    (0, ""), (agent.MAX_MESSAGE, DONE.text), (agent.MAX_MESSAGE + 1, f"supera los {agent.MAX_MESSAGE} caracteres"),
])
def test_message_size_limits(build, size, answer):
    alfred = build()
    result = alfred.submit("a" * size + "  ")
    assert answer in result and isinstance(result, str)
    assert len(alfred.model.requests) == (result == DONE.text)


def test_a_turn_finishing_after_a_reset_does_not_return_to_history(build):
    alfred = build()
    alfred.model.script = [lambda: alfred.new_conversation() or DONE]
    alfred.submit("Algo que se va a olvidar")
    assert alfred.agent.turns == ()


# Honestidad comprobable


@pytest.mark.parametrize("claim", [
    "He abierto MATLAB.", "Listo, abrí GitHub.", "Lo recordaré para la próxima.", "Queda anotado.",
    "Ya está abierto. ¿Algo más?",
])
def test_claims_without_actions_get_a_local_contradiction(build, claim):
    """P2-11: el modelo puede decir que actuó. La aplicación sabe si es cierto."""
    alfred = build(Reply(claim), DONE)
    alfred.submit("Hazlo")
    assert interface(alfred).texts("respuesta") == [NOTHING_DONE]
    alfred.submit("¿Seguro?")
    assert "no se ejecutó ni guardó nada" in alfred.model.context[1][1]


def test_a_reading_does_not_support_a_claim_of_having_acted(build):
    alfred = build(request(PC), Reply("He cerrado los programas que sobraban."))
    alfred.submit("Libera memoria")
    assert interface(alfred).texts("respuesta") == [NOTHING_DONE]


@pytest.mark.parametrize("text", [
    "No he abierto nada.", "Todavía no lo he guardado.", "¿Quieres que abra MATLAB?", "Son las siete.",
    "¿Ya está abierto MATLAB?", "¿Seguro que lo guardé ahí? No me consta.",
])
def test_honest_answers_are_left_alone(build, text):
    alfred = build(Reply(text))
    alfred.submit("¿Lo hiciste?")
    assert interface(alfred).texts("respuesta") == []


def test_a_true_claim_is_left_alone(build, launchers):
    alfred = build(request(WEB, nombre="github"), Reply("He abierto GitHub."), answers=["si"])
    alfred.submit("Abre GitHub")
    assert interface(alfred).texts("respuesta") == []


def test_partial_answer_is_delivered_and_marked(build):
    """P1-3: el texto ya pagado se entrega, avisando de que falta una parte."""
    alfred = build(Reply("Primera mitad", complete=False), DONE)
    assert alfred.submit("Explícame todo") == "Primera mitad"
    assert interface(alfred).texts("respuesta") == [INCOMPLETE]
    alfred.submit("continúa")
    assert ("assistant", "Primera mitad") in alfred.model.context
    assert "cortada" in alfred.model.context[1][1]


def test_usage_is_accumulated(build):
    """P2-10."""
    usage = Usage(100, 40, 20, 5)
    alfred = build(Reply("a", usage=usage), Reply("b", usage=usage))
    alfred.submit("uno")
    alfred.submit("dos")
    totals = alfred.totals
    assert (totals.requests, totals.input, totals.cached, totals.output, totals.reasoning) == (2, 200, 80, 40, 10)
    assert totals.seconds > 0


def test_a_cancelled_request_is_also_counted(build):
    """Quien cancela deja de esperar, pero el proveedor cobra lo que generó."""
    release = threading.Event()
    alfred = build(lambda: release.wait(10) and Reply("tarde", usage=Usage(100, 0, 50, 0)))
    threading.Timer(0.2, alfred.cancel).start()
    alfred.submit("Pregunta larga")
    assert alfred.totals.requests == 0
    release.set()
    end = time.monotonic() + 5
    while not alfred.totals.requests and time.monotonic() < end:
        time.sleep(0.01)
    assert (alfred.totals.requests, alfred.totals.output) == (1, 50)


def test_more_than_one_call_is_rejected(build, launchers):
    both = Reply(calls=(
        Call(WEB, json.dumps({"nombre": "github"}), "a"), Call(WEB, json.dumps({"nombre": "google"}), "b"),
    ), state=[])
    assert "ambigua" in build(both, answers=["si"] * 2).submit("Hazlo")
    launchers[0].assert_not_called()
