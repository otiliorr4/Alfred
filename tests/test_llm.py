"""Transporte en memoria con el SDK real. Ninguna prueba necesita red ni claves."""

import json
from functools import partial

import httpx2
import openai
import pytest

from alfred.llm import MAX_OUTPUT_TOKENS, OpenAIModel
from alfred.model import Call, Message, ModelError, ToolResult, ToolSpec, TransientError, Usage
from alfred.planning import plan_spec
from alfred.tools import PC_TOOLS, Param, Permission, Tool, catalog


@pytest.fixture
def provider(monkeypatch):
    requests = []
    responses = []

    def handle(request):
        requests.append(request)
        result = responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    transport = httpx2.MockTransport(handle)
    with httpx2.Client(transport=transport, trust_env=False) as client:
        monkeypatch.setenv("OPENAI_BASE_URL", "https://example.invalid")
        make_client = partial(openai.OpenAI, http_client=client)
        monkeypatch.setattr(openai, "OpenAI", make_client)
        yield OpenAIModel("modelo", "prueba"), requests, responses


def response(*items, status="completed", **extra):
    return httpx2.Response(200, json={"status": status, "error": None, "output": items, **extra})


def message(text, **extra):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}], **extra}


def sent(request):
    return json.loads(request.content)


CALL = {"type": "function_call", "name": "hora", "arguments": "{}", "call_id": "call_1"}
TOOL = ToolSpec("hora", "Da la hora", {
    "type": "object", "properties": {}, "required": [], "additionalProperties": False,
})
HELLO = [Message("user", "Hola")]


def test_sequential_replay_and_request_settings(provider):
    model, requests, responses = provider
    reasoning = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "opaco"}
    responses.extend([response(reasoning, CALL), response(message("Son las siete."))])
    items = [
        Message("user", "Antes"), Message("app", "Registro"), Message("assistant", "Ya"),
        Message("user", "¿Qué hora es?"),
    ]
    step = model.complete("instrucciones", items, [TOOL], 9)
    assert step.calls == (Call("hora", "{}", "call_1"),) and step.text == ""
    reply = model.complete("instrucciones", [*items, step, ToolResult("call_1", "07:00")], [TOOL], 5)
    assert (reply.text, reply.calls, reply.complete) == ("Son las siete.", (), True)

    assert 8 < requests[0].extensions["timeout"]["read"] <= 9
    assert 4 < requests[1].extensions["timeout"]["read"] <= 5
    assert requests[0].url.host == "api.openai.com"
    payload = sent(requests[1])
    assert payload["input"] == [
        {"role": "user", "content": "Antes"}, {"role": "developer", "content": "Registro"},
        {"role": "assistant", "content": "Ya"}, {"role": "user", "content": "¿Qué hora es?"},
        reasoning, CALL, {"type": "function_call_output", "call_id": "call_1", "output": "07:00"},
    ]
    assert payload["tools"] == [{
        "type": "function", "name": "hora", "description": "Da la hora", "parameters": TOOL.parameters,
        "strict": True,
    }]
    assert payload["store"] is False
    assert payload["parallel_tool_calls"] is False
    assert payload["max_output_tokens"] == MAX_OUTPUT_TOKENS
    assert payload["include"] == ["reasoning.encrypted_content"]
    assert payload["tool_choice"] == "auto"
    assert "previous_response_id" not in payload and "reasoning" not in payload


def test_disallowing_tools_keeps_them_declared(provider):
    model, requests, responses = provider
    responses.append(response(message("Listo")))
    model.complete("", HELLO, [TOOL], 2, allow_tools=False)
    payload = sent(requests[0])
    assert payload["tool_choice"] == "none" and len(payload["tools"]) == 1


def test_reasoning_effort_is_optional_and_validated(provider):
    """P1-3."""
    _, requests, responses = provider
    responses.append(response(message("Listo")))
    OpenAIModel("modelo", "prueba", "low").complete("", HELLO, [], 2)
    assert sent(requests[0])["reasoning"] == {"effort": "low"}
    assert sent(requests[0])["max_output_tokens"] == MAX_OUTPUT_TOKENS
    responses.append(response(message("Listo")))
    OpenAIModel("modelo", "prueba", "high").complete("", HELLO, [], 2)
    assert sent(requests[1])["max_output_tokens"] > MAX_OUTPUT_TOKENS
    with pytest.raises(ModelError, match="ALFRED_RAZONAMIENTO"):
        OpenAIModel("modelo", "prueba", "mucho")


def test_phase_is_preserved_only_for_models_that_use_it(provider):
    model, requests, responses = provider
    responses.extend([
        response(message("a", phase=None)), response(message("b", phase="final_answer")), response(message("c")),
    ])
    history = [Message("assistant", "Antes"), *HELLO]
    for _ in range(3):
        model.complete("", history, [], 2)
    assert [sent(r)["input"][0].get("phase") for r in requests] == [None, None, "final_answer"]


def test_partial_text_survives_the_output_limit(provider):
    """P1-3: la v0.2 descartaba un texto ya generado y pagado."""
    model, _, responses = provider
    details = {"incomplete_details": {"reason": "max_output_tokens"}}
    responses.extend([
        response(message("Primera mitad", status="incomplete"), status="incomplete", **details),
        response(
            message("Texto"), {**CALL, "status": "incomplete", "arguments": '{"a'}, status="incomplete", **details
        ),
        response({"type": "reasoning", "id": "rs", "summary": []}, status="incomplete", **details),
        response(message("Algo filtrado"), status="incomplete", incomplete_details={"reason": "content_filter"}),
    ])
    reply = model.complete("", HELLO, [], 2)
    assert (reply.text, reply.complete, reply.calls) == ("Primera mitad", False, ())
    assert model.complete("", HELLO, [], 2).calls == ()
    with pytest.raises(ModelError, match="límite de salida"):
        model.complete("", HELLO, [], 2)
    with pytest.raises(ModelError, match="filtró"):
        model.complete("", HELLO, [], 2)


def test_usage_is_read_and_its_absence_is_harmless(provider):
    """P2-10."""
    model, _, responses = provider
    usage = {
        "input_tokens": 10, "input_tokens_details": {"cached_tokens": 4, "cache_write_tokens": 0},
        "output_tokens": 7, "output_tokens_details": {"reasoning_tokens": 3}, "total_tokens": 17,
    }
    responses.extend([response(message("a"), usage=usage), response(message("b")), response(message("c"), usage={})])
    assert model.complete("", HELLO, [], 2).usage == Usage(10, 4, 7, 3)
    assert model.complete("", HELLO, [], 2).usage == Usage()
    assert model.complete("", HELLO, [], 2).text == "c"


def test_refusal_is_not_an_empty_response(provider):
    model, _, responses = provider
    refusal = {
        "type": "message", "role": "assistant",
        "content": [{"type": "refusal", "refusal": "No puedo ayudar con eso."}],
    }
    responses.extend([response(refusal), response(refusal, CALL)])
    assert model.complete("", HELLO, [], 2).text == "No puedo ayudar con eso."
    with pytest.raises(ModelError):
        model.complete("", HELLO, [], 2)
    responses.append(response({**refusal, "phase": "commentary"}, CALL))
    with pytest.raises(ModelError):
        model.complete("", HELLO, [], 2)


def test_commentary_is_not_shown_as_an_answer(provider):
    model, _, responses = provider
    note = message("Voy a mirar la hora", phase="commentary")
    responses.extend([response(note, CALL), response(note, message("Las siete", phase="final_answer"))])
    step = model.complete("", HELLO, [TOOL], 2)
    assert step.text == "" and step.state == [note, CALL]
    assert model.complete("", HELLO, [TOOL], 2).text == "Las siete"


@pytest.mark.parametrize("bad_response", [
    response(CALL, status="failed"),
    response(message("A medias"), status="failed"),
    httpx2.Response(200, json={"status": "completed", "error": {"code": "x"}, "output": [message("A")]}),
    response(message("Otro papel") | {"role": "user"}),
    response({"type": "message", "role": "assistant", "content": [{"type": "audio", "text": "x"}]}),
    response({**CALL, "status": "incomplete"}),
    response({**CALL, "arguments": None}),
    response({**CALL, "name": ""}),
    response(CALL, CALL),
    response(),
    response(message("  ")),
    response({"type": "desconocido"}),
    httpx2.Response(200, json={"status": "completed", "error": None, "output": [None]}),
    httpx2.Response(200, text="invalido"),
])
@pytest.mark.filterwarnings("ignore:Pydantic serializer")
def test_no_action_from_invalid_response(provider, bad_response):
    model, _, responses = provider
    responses.append(bad_response)
    with pytest.raises(ModelError):
        model.complete("", HELLO, [], 2)


@pytest.mark.parametrize("failure, fragment, transient", [
    (400, "rechazó", False), (401, "clave", False), (403, "permisos", False), (404, "OPENAI_MODEL", False),
    (429, "ritmo", False), (500, "más tarde", True), (503, "más tarde", True),
    (httpx2.ReadTimeout("privado"), "tardó", False),
    (httpx2.ConnectError("privado"), "conexión", True),
])
def test_errors_are_sanitized_classified_and_sent_only_once(provider, caplog, failure, fragment, transient):
    """El adaptador nunca repite una petición: una consulta abandonada no puede volver a enviar nada."""
    caplog.set_level("INFO", logger="alfred")
    model, requests, responses = provider
    if isinstance(failure, int):
        body = {"error": {"message": "privado", "code": "codigo privado con espacios"}}
        failure = httpx2.Response(failure, json=body)
    responses.append(failure)
    with pytest.raises(ModelError, match=fragment) as caught:
        model.complete("privado", HELLO, [], 1)
    assert isinstance(caught.value, TransientError) is transient
    assert "privado" not in str(caught.value) + caplog.text
    assert "Fallo del proveedor" in caplog.text
    assert len(requests) == 1


def test_a_transient_failure_recovers_through_the_core(provider, memory, monkeypatch):
    from alfred.assistant import Assistant
    from conftest import FakeInterface

    monkeypatch.setattr("alfred.agent.RETRY_SECONDS", 0)
    memory.set_state("consentimiento", "OpenAI")
    model, requests, responses = provider
    responses.extend([httpx2.ConnectError("corte"), response(message("Hola"))])
    assert Assistant(memory, model, FakeInterface()).submit("Hola") == "Hola"
    assert len(requests) == 2
    assert sent(requests[0])["input"] == sent(requests[1])["input"]


def test_quota_and_diagnostic_code(provider, caplog):
    """P2-9: el código del proveedor permite distinguir saldo, modelo o parámetro."""
    model, _, responses = provider
    responses.extend([
        httpx2.Response(429, json={"error": {"message": "x", "code": "insufficient_quota"}}),
        httpx2.Response(400, json={"error": {"message": "x", "code": "unsupported", "param": "reasoning.effort"}}),
    ])
    with pytest.raises(ModelError, match="saldo"):
        model.complete("", HELLO, [], 2)
    assert "insufficient_quota" in caplog.text and "429" in caplog.text
    with pytest.raises(ModelError, match="rechazó"):
        model.complete("", HELLO, [], 2)
    assert "reasoning.effort" in caplog.text


def test_expired_timeout_makes_no_request(provider):
    model, requests, _ = provider
    with pytest.raises(ModelError, match="tiempo"):
        model.complete("", HELLO, [], 0)
    assert not requests


@pytest.mark.parametrize("model, key", [("", "prueba"), ("modelo", "   "), (None, "prueba"), ("modelo", None)])
def test_missing_settings(model, key):
    with pytest.raises(ModelError, match="OPENAI_API_KEY"):
        OpenAIModel(model, key)


def test_new_kinds_of_output_do_not_break_the_conversation(provider, caplog):
    """No hay herramientas del proveedor activas, así que un elemento nuevo no puede pedir nada."""
    model, _, responses = provider
    novelty = {"type": "novedad", "detalle": "privado"}
    responses.extend([response(novelty, message("Hola")), response(novelty, CALL)])
    assert model.complete("", HELLO, [], 2).text == "Hola"
    assert model.complete("", HELLO, [TOOL], 2).state == [novelty, CALL]
    assert "desconocido" in caplog.text and "privado" not in caplog.text


def test_schemas_use_only_what_strict_mode_accepts():
    """Un esquema rechazado por el proveedor inutiliza todas las consultas, no solo una herramienta."""
    allowed = {"type", "description", "enum", "minimum", "maximum", "properties", "required",
               "additionalProperties", "items"}
    sample = Tool(
        "ejemplo", "", lambda **_: {}, Permission.ALWAYS, lambda **_: "", lambda _: "",
        params=(Param("a", int, "x", low=0, high=5), Param("b", float, optional=True),
                Param("c", choices=("u", "v"), optional=True), Param("d", bool)),
    )

    def check(schema):
        assert set(schema) <= allowed
        if schema["type"] == "object":
            assert schema["additionalProperties"] is False
            assert schema["required"] == list(schema["properties"])
            for child in schema["properties"].values():
                check(child)
        if schema["type"] == "array":
            check(schema["items"])
        if "enum" in schema and isinstance(schema["type"], list):
            assert None in schema["enum"]

    angle = sample.spec().parameters["properties"]["a"]
    assert angle == {"type": "integer", "description": "x", "minimum": 0, "maximum": 5}
    tools = catalog(*PC_TOOLS, sample)
    for spec in [*(tool.spec() for tool in tools.values()), plan_spec(tools)]:
        assert spec.parameters["type"] == "object"
        check(spec.parameters)


def test_request_matches_the_types_published_by_the_sdk(provider):
    """No demuestra que un modelo acepte cada opción, pero detecta roles, formas o valores inventados."""
    from openai.types.responses.response_create_params import ResponseCreateParamsNonStreaming
    from pydantic import TypeAdapter, ValidationError

    _, requests, responses = provider
    model = OpenAIModel("modelo", "prueba", "low")
    reasoning = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "opaco"}
    responses.extend([
        response(reasoning, CALL), response(message("Listo", phase="final_answer")), response(message("Fin")),
        response(message("Sin catálogo")),
    ])
    tools = catalog(*PC_TOOLS)
    specs = [*(tool.spec() for tool in tools.values()), plan_spec(tools)]
    history = [Message("user", "a"), Message("app", "b"), Message("assistant", "c"), *HELLO]
    step = model.complete("x", history, specs, 2)
    model.complete("x", [*history, step, ToolResult("call_1", "{}")], specs, 2)
    model.complete("x", history, specs, 2, allow_tools=False)
    model.complete("x", history, [], 2)  # La 18B.3 no declara herramientas.

    known = TypeAdapter(ResponseCreateParamsNonStreaming)
    for payload in map(sent, requests):
        known.validate_python(payload)
        assert set(payload) <= set(openai.resources.responses.Responses.create.__annotations__)
    for change in ({"tool_choice": "nunca"}, {"input": [{"role": "aplicacion", "content": "x"}]}):
        with pytest.raises(ValidationError):
            known.validate_python({**payload, **change})


def test_core_to_sdk_and_back(provider, memory):
    """Integración: núcleo, plan, herramientas reales de consulta y SDK real sobre red simulada."""
    from alfred.assistant import Assistant
    from conftest import FakeInterface

    model, requests, responses = provider
    steps = [
        {"accion": "obtener_fecha_hora", "nombre": None}, {"accion": "obtener_espacio_disco", "nombre": None},
    ]
    plan = {**CALL, "name": "ejecutar_plan", "arguments": json.dumps({"pasos": steps})}
    responses.extend([response(plan), response(message("Datos consultados."))])
    alfred = Assistant(memory, model, FakeInterface("si"))
    assert alfred.submit("Hora y espacio libre") == "Datos consultados."
    first, second = map(sent, requests)
    assert [tool["name"] for tool in first["tools"]] == [
        *(tool.name for tool in PC_TOOLS), "proponer_recuerdo", "ejecutar_plan",
    ]
    assert first["instructions"].startswith("Eres Alfred")
    results = json.loads(second["input"][-1]["output"])
    assert "fecha_hora_local" in results[0]["resultado"]
    assert results[1]["resultado"]["total_gib"] > 0


def test_unknown_items_are_a_programming_error_not_a_request(provider):
    model, requests, _ = provider
    with pytest.raises(TypeError):
        model.complete("", [{"role": "user"}], [], 2)
    assert not requests
