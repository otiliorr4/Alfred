"""Transporte en memoria con el SDK real. Ninguna prueba necesita red ni claves."""

import json
from functools import partial

import httpx2
import openai
import pytest

from alfred.llm import Call, ModelError, OpenAIModel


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
        make_client = partial(openai.OpenAI, http_client=client, base_url="https://example.invalid")
        monkeypatch.setattr(openai, "OpenAI", make_client)
        yield OpenAIModel("modelo", "prueba"), requests, responses


def response(*items, status="completed"):
    return httpx2.Response(200, json={"status": status, "error": None, "output": items})


CALL = {"type": "function_call", "name": "hora", "arguments": "{}", "call_id": "call_1"}


def test_sequential_replay(provider):
    model, requests, responses = provider
    reasoning = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "opaco"}
    message = {
        "type": "message",
        "role": "assistant",
        "content": [{"type": "output_text", "text": "Son las siete."}],
    }
    responses.extend([response(reasoning, CALL), response(message)])
    items = [{"role": "user", "content": "¿Qué hora es?"}]
    tools = [{"type": "function", "name": "hora", "parameters": {"type": "object"}}]
    step = model.complete("instrucciones", items, tools, 9)
    assert step.calls == [Call("hora", "{}", "call_1")]
    assert step.text == ""
    result = {"type": "function_call_output", "call_id": "call_1", "output": "07:00"}
    reply = model.complete("instrucciones", [*items, *step.output, result], tools, 5)
    assert reply.text == "Son las siete."
    assert reply.calls == []
    assert requests[0].extensions["timeout"]["read"] == 9
    assert requests[1].extensions["timeout"]["read"] == 5
    payload = json.loads(requests[1].content)
    assert payload["input"] == [*items, reasoning, CALL, result]
    assert payload["store"] is False
    assert payload["parallel_tool_calls"] is False
    assert payload["max_output_tokens"] == 2048
    assert "previous_response_id" not in payload


def test_refusal_is_not_an_empty_response(provider):
    model, _, responses = provider
    refusal = {
        "type": "message", "role": "assistant",
        "content": [{"type": "refusal", "refusal": "No puedo ayudar con eso."}],
    }
    responses.extend([response(refusal), response(refusal, CALL)])
    assert model.complete("", [], [], 2).text == "No puedo ayudar con eso."
    with pytest.raises(ModelError):
        model.complete("", [], [], 2)


@pytest.mark.parametrize("bad_response", [
    response(CALL, status="incomplete"),
    response({**CALL, "status": "incomplete"}),
    response({**CALL, "arguments": None}),
    response({**CALL, "name": ""}),
    response(CALL, CALL),
    response(),
    httpx2.Response(200, json={"status": "completed", "error": None, "output": [None]}),
    httpx2.Response(200, text="invalido"),
])
def test_no_action_from_invalid_response(provider, bad_response):
    model, _, responses = provider
    responses.append(bad_response)
    with pytest.raises(ModelError):
        model.complete("", [], [], 2)


@pytest.mark.parametrize("status, fragment", [
    (400, "solicitud"), (401, "clave"), (403, "permisos"), (404, "modelo"),
    (429, "cuota"), (500, "más tarde"),
    (httpx2.ReadTimeout("privado"), "tardó"),
    (httpx2.ConnectError("privado"), "conexión"),
])
def test_error_is_sanitized_and_not_retried(provider, status, fragment):
    model, requests, responses = provider
    if isinstance(status, int):
        status = httpx2.Response(status, json={"error": {"message": "privado"}})
    responses.append(status)
    with pytest.raises(ModelError, match=fragment) as caught:
        model.complete("privado", [], [], 1)
    assert "privado" not in str(caught.value)
    assert len(requests) == 1


def test_expired_timeout_makes_no_request(provider):
    model, requests, _ = provider
    with pytest.raises(ModelError):
        model.complete("", [], [], 0)
    assert not requests


@pytest.mark.parametrize("model, key", [("", "prueba"), ("modelo", "   ")])
def test_missing_settings(model, key):
    with pytest.raises(ModelError, match="OPENAI_API_KEY"):
        OpenAIModel(model, key)
