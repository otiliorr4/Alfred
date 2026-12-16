"""Adaptador de OpenAI Responses. Traduce el contrato neutral y no guarda la conversación."""

import logging
import re
import time

import openai

from alfred.model import Call, Message, ModelError, Reply, ToolResult, Usage

logger = logging.getLogger(__name__)
# El límite de salida incluye el razonamiento, que puede ocupar buena parte.
MAX_OUTPUT_TOKENS = 8_000
MAX_OUTPUT_TOKENS_DEEP = 25_000
RETRY_SECONDS = 1.0
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
_DEEP = ("high", "xhigh", "max")

_INVALID = "Recibí una respuesta inválida del modelo. Inténtalo de nuevo."
_ROLES = {"user": "user", "assistant": "assistant", "app": "developer"}


def _usage(response) -> Usage:
    try:
        usage = response.usage
        return Usage(
            usage.input_tokens, usage.input_tokens_details.cached_tokens,
            usage.output_tokens, usage.output_tokens_details.reasoning_tokens,
        )
    except AttributeError:
        return Usage()  # El consumo es informativo: su ausencia no invalida la respuesta.


def _cut_short(response, texts) -> Reply:
    """Conserva el texto ya generado. Una llamada incompleta nunca se ejecuta."""
    reason = getattr(response.incomplete_details, "reason", None)
    if reason == "content_filter":
        raise ModelError("El proveedor filtró la respuesta. Prueba a plantearlo de otra manera.")
    if not texts:
        raise ModelError(
            "El modelo agotó su límite de salida antes de responder. Acota la pregunta o reduce "
            "ALFRED_RAZONAMIENTO."
        )
    return Reply("\n".join(texts).strip(), complete=False, usage=_usage(response))


def _parse(response) -> Reply:
    if response.error or response.status not in ("completed", "incomplete"):
        raise ModelError("El modelo no pudo terminar su respuesta. Inténtalo de nuevo.")
    complete = response.status == "completed"

    # En este turno se reenvían todos los elementos, incluido el razonamiento cifrado.
    output = [item.to_dict() for item in response.output]
    calls = []
    texts = []
    refused = False
    for item in output:
        if complete and item.get("status") not in (None, "completed"):
            raise ModelError(_INVALID)
        if item["type"] == "function_call":
            fields = (item["name"], item["arguments"], item["call_id"])
            if complete and (calls or not all(isinstance(v, str) and v.strip() for v in fields)):
                raise ModelError(_INVALID)
            calls.append(Call(*fields))
        elif item["type"] == "message":
            if item["role"] != "assistant":
                raise ModelError(_INVALID)
            for part in item["content"]:
                if part["type"] == "refusal":
                    refused = True
                    texts.append(part["refusal"])
                elif part["type"] == "output_text":
                    if item.get("phase") != "commentary":
                        texts.append(part["text"])
                else:
                    raise ModelError(_INVALID)
        elif item["type"] != "reasoning":
            # No hay herramientas del proveedor activas: un elemento nuevo no puede pedir acciones.
            logger.warning("Elemento de respuesta desconocido. Se ignora")

    texts = [text for text in texts if text.strip()]
    if not complete:
        return _cut_short(response, texts)
    if (refused and calls) or not (texts or calls):
        raise ModelError(_INVALID)
    return Reply("\n".join(texts).strip(), tuple(calls), usage=_usage(response), state=output)


def _detail(exc, name) -> str:
    """Identificador corto del proveedor, apto para el registro. Nunca el mensaje."""
    value = getattr(exc, name, None)
    return value if isinstance(value, str) and re.fullmatch(r"[\w.\[\]-]{1,60}", value) else "-"


def _explain(exc) -> str:
    if isinstance(exc, openai.APITimeoutError):
        return "El modelo tardó demasiado en responder."
    if isinstance(exc, openai.APIConnectionError):
        return "No pude conectar con OpenAI. Revisa tu conexión."
    if isinstance(exc, openai.RateLimitError):
        if _detail(exc, "code") == "insufficient_quota":
            return "Tu cuenta de OpenAI no tiene saldo o cuota disponible."
        return "OpenAI pide bajar el ritmo. Espera un momento e inténtalo de nuevo."
    if isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return "OpenAI no aceptó la clave de API o sus permisos. Revisa .env."
    if isinstance(exc, openai.NotFoundError):
        return "OpenAI no encontró el modelo. Revisa OPENAI_MODEL en .env."
    if isinstance(exc, openai.BadRequestError):
        return "OpenAI rechazó la solicitud. Revisa en .env el modelo y ALFRED_RAZONAMIENTO."
    return "OpenAI no pudo completar la consulta. Inténtalo más tarde."


class OpenAIModel:
    provider = "OpenAI"

    def __init__(self, model: str, api_key: str, effort: str = ""):
        if not (api_key or "").strip() or not (model or "").strip():
            raise ModelError("Configura OPENAI_API_KEY y OPENAI_MODEL para conversar.")
        if effort and effort not in EFFORTS:
            raise ModelError(f"ALFRED_RAZONAMIENTO debe estar vacío o ser: {', '.join(EFFORTS)}.")
        self.model = model.strip()
        self.effort = effort
        self._uses_phases = False
        try:
            # El destino queda fijo aunque el entorno defina OPENAI_BASE_URL.
            self.client = openai.OpenAI(
                api_key=api_key.strip(), max_retries=0, base_url="https://api.openai.com/v1"
            )
        except (openai.OpenAIError, ValueError, OSError):
            raise ModelError("No pude iniciar OpenAI. Revisa la configuración local.") from None

    def close(self):
        self.client.close()

    def _input(self, items) -> list[dict]:
        result = []
        for item in items:
            if isinstance(item, Reply):
                result.extend(item.state)
            elif isinstance(item, ToolResult):
                result.append({
                    "type": "function_call_output", "call_id": item.call_id, "output": item.output,
                })
            elif isinstance(item, Message):
                entry = {"role": _ROLES[item.role], "content": item.text}
                if item.role == "assistant" and self._uses_phases:
                    entry["phase"] = "final_answer"
                result.append(entry)
            else:
                raise TypeError("Elemento de conversación desconocido.")
        return result

    def complete(
        self, instructions: str, items: list, tools: list, timeout: float, allow_tools: bool = True
    ) -> Reply:
        deadline = time.monotonic() + timeout
        request = {
            "model": self.model,
            "instructions": instructions,
            "input": self._input(items),
            "tools": [
                {"type": "function", "name": tool.name, "description": tool.description,
                 "parameters": tool.parameters, "strict": True}
                for tool in tools
            ],
            # "none" equivale a no ofrecer funciones y conserva el prefijo que OpenAI guarda en caché.
            "tool_choice": "auto" if allow_tools else "none",
            "parallel_tool_calls": False,
            "store": False,
            "include": ["reasoning.encrypted_content"],
            "max_output_tokens": MAX_OUTPUT_TOKENS_DEEP if self.effort in _DEEP else MAX_OUTPUT_TOKENS,
            **({"reasoning": {"effort": self.effort}} if self.effort else {}),
        }
        try:
            reply = _parse(self._send(request, deadline))
        except openai.OpenAIError as exc:
            logger.warning(
                "Fallo del proveedor (%s, estado %s, código %s, parámetro %s)", type(exc).__name__,
                getattr(exc, "status_code", "-"), _detail(exc, "code"), _detail(exc, "param"),
            )
            raise ModelError(_explain(exc)) from None
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            logger.warning("Respuesta del proveedor no reconocida (%s)", type(exc).__name__)
            raise ModelError(_INVALID) from None
        self._uses_phases |= any(item.get("phase") for item in reply.state or ())
        return reply

    def _send(self, request, deadline):
        """Un solo reintento ante un corte o un fallo del servidor: consultar no ejecuta acciones."""
        for last_try in (False, True):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ModelError("Se agotó el tiempo disponible para la consulta.")
            try:
                return self.client.responses.create(**request, timeout=remaining)
            except (openai.APIConnectionError, openai.InternalServerError) as exc:
                if last_try or isinstance(exc, openai.APITimeoutError):
                    raise
                logger.info("Reintento único (%s)", type(exc).__name__)
                time.sleep(RETRY_SECONDS)
