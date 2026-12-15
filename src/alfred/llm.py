"""Adaptador sin estado. El agente decide qué contexto enviar en cada llamada."""

from dataclasses import dataclass

import openai


class ModelError(Exception):
    """Mensaje seguro para la interfaz, sin el cuerpo de la petición ni del error."""


@dataclass(frozen=True)
class Call:
    name: str
    arguments: str
    call_id: str


@dataclass(frozen=True)
class Reply:
    text: str
    calls: list[Call]
    output: list[dict]


_INVALID = "Recibí una respuesta inválida del modelo. Prueba con una petición más breve."


def _parse(response) -> Reply:
    if response.status != "completed" or response.error:
        raise ModelError("El modelo no terminó su respuesta. Prueba con una petición más breve.")

    # Reenviar todos los elementos en este turno, incluido el razonamiento cifrado.
    output = [item.to_dict() for item in response.output]
    calls = []
    texts = []
    refused = False
    for item in output:
        if item.get("status") not in (None, "completed"):
            raise ModelError(_INVALID)
        if item["type"] == "function_call":
            fields = (item["name"], item["arguments"], item["call_id"])
            if calls or not all(isinstance(v, str) and v.strip() for v in fields):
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
            raise ModelError(_INVALID)

    text = "\n".join(texts).strip()
    if (refused and calls) or (not text and not calls):
        raise ModelError(_INVALID)
    return Reply(text, calls, output)


class OpenAIModel:
    def __init__(self, model: str, api_key: str):
        if not api_key or not api_key.strip() or not model or not model.strip():
            raise ModelError("Configura OPENAI_API_KEY y OPENAI_MODEL para conversar.")
        self.model = model.strip()
        try:
            self.client = openai.OpenAI(
                api_key=api_key.strip(), max_retries=0, base_url="https://api.openai.com/v1"
            )
        except (openai.OpenAIError, ValueError, OSError):
            raise ModelError("No pude iniciar OpenAI. Revisa la configuración local.") from None

    def close(self):
        self.client.close()

    def complete(self, instructions: str, items: list, tools: list, timeout: float) -> Reply:
        if timeout <= 0:
            raise ModelError("Se agotó el tiempo disponible para la consulta.")
        try:
            response = self.client.responses.create(
                model=self.model,
                instructions=instructions,
                input=items,
                tools=tools,
                parallel_tool_calls=False,
                store=False,
                include=["reasoning.encrypted_content"],
                max_output_tokens=2048,
                timeout=timeout,
            )
            return _parse(response)
        except openai.APITimeoutError:
            raise ModelError("El modelo tardó demasiado en responder.") from None
        except openai.APIConnectionError:
            raise ModelError("No pude conectar con OpenAI. Revisa tu conexión.") from None
        except openai.RateLimitError:
            raise ModelError("OpenAI alcanzó un límite. Revisa tu cuota o espera un momento.") from None
        except (openai.AuthenticationError, openai.PermissionDeniedError):
            raise ModelError("Revisa la clave de API y los permisos del modelo.") from None
        except (openai.BadRequestError, openai.NotFoundError):
            raise ModelError("OpenAI rechazó la solicitud. Revisa el modelo y el contexto.") from None
        except openai.OpenAIError:
            raise ModelError("OpenAI no pudo completar la consulta. Inténtalo más tarde.") from None
        except (AttributeError, KeyError, TypeError, ValueError):
            raise ModelError(_INVALID) from None
