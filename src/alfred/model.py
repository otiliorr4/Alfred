"""Contrato entre el núcleo y cualquier proveedor. Este módulo no importa ningún SDK."""

from dataclasses import dataclass
from typing import Protocol


class ModelError(Exception):
    """Mensaje seguro para la interfaz, sin el cuerpo de la petición ni del error."""


class TransientError(ModelError):
    """Fallo pasajero que otra consulta puede resolver. El adaptador no la repite: lo decide el núcleo."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict  # JSON Schema estricto


@dataclass(frozen=True)
class Message:
    role: str  # "user", "assistant" o "app" (texto generado por la propia aplicación)
    text: str


@dataclass(frozen=True)
class Call:
    name: str
    arguments: str
    call_id: str


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    output: str


@dataclass(frozen=True)
class Usage:
    input: int = 0
    cached: int = 0
    output: int = 0
    reasoning: int = 0


@dataclass(frozen=True)
class Reply:
    text: str = ""
    calls: tuple[Call, ...] = ()
    complete: bool = True  # False si se agotó el límite de salida: el texto es parcial
    usage: Usage = Usage()
    state: object = None  # Opaco. Solo lo interpreta el adaptador que lo creó.


class Model(Protocol):
    """Cada llamada a `complete` envía una sola petición, aunque falle.

    `items` contiene Message, ToolResult y las Reply previas de este mismo turno.
    """

    provider: str  # Nombre que verá la persona al autorizar el envío

    def complete(
        self, instructions: str, items: list, tools: list[ToolSpec],
        timeout: float, allow_tools: bool = True,
    ) -> Reply: ...
