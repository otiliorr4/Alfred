"""Qué es una herramienta para Alfred. El esquema, la validación y los textos salen de aquí."""

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType

from alfred.model import ToolSpec
from alfred.text import single_line

from .validation import parse_object


class Permission(Enum):
    """Intervención que exige una acción, de menor a mayor."""

    AUTOMATIC = "automática"  # Solo consulta. La cubre el permiso para conversar
    OFFER = "propuesta"  # Sugerencia de Alfred. Un «no» es una respuesta normal
    SESSION = "por sesión"  # Efecto reversible. Puede concederse hasta la próxima conversación
    ALWAYS = "cada vez"  # Irreversible, físico o delicado. Confirmación reforzada siempre


class ToolError(Exception):
    """Fallo previsto. Su mensaje es apto para la persona y para el modelo."""


_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


@dataclass(frozen=True)
class Param:
    name: str
    kind: type = str
    description: str = ""
    choices: tuple[str, ...] = ()
    low: float | None = None
    high: float | None = None
    limit: int = 400  # Largo máximo del texto libre
    optional: bool = False

    def schema(self) -> dict:
        kind = _TYPES[self.kind]
        schema = {"type": [kind, "null"] if self.optional else kind}
        if self.description:
            schema["description"] = self.description
        if self.choices:
            schema["enum"] = [*self.choices, None] if self.optional else list(self.choices)
        if self.low is not None:
            schema["minimum"] = self.low
        if self.high is not None:
            schema["maximum"] = self.high
        return schema

    def parse(self, value):
        """Valor validado o ValueError. No convierte tipos ni ajusta valores fuera de rango."""
        if value is None and self.optional:
            return None
        if self.kind is float and type(value) is int and abs(value) < 1e300:
            value = float(value)
        if type(value) is not self.kind:
            raise ValueError(f"Tipo incorrecto en {self.name}.")
        if self.choices:
            if value not in self.choices:
                raise ValueError(f"Valor no permitido en {self.name}.")
        elif self.kind is str:
            return single_line(value, self.limit)
        elif self.kind is not bool:
            if self.kind is float and not math.isfinite(value):
                raise ValueError(f"Valor fuera de rango en {self.name}.")
            if (self.low is not None and value < self.low) or (
                self.high is not None and value > self.high
            ):
                raise ValueError(f"Valor fuera de rango en {self.name}.")
        return value


@dataclass(frozen=True)
class Tool:
    name: str
    description: str  # Lo lee el modelo
    run: Callable[..., dict]
    permission: Permission
    label: Callable[..., str]  # «Abrir MATLAB». Recibe los argumentos
    evidence: Callable[[dict], str]  # Resultado legible sin pasar por el modelo
    params: tuple[Param, ...] = ()
    question: Callable[..., str] | None = None  # Pregunta propia. ValueError descarta la acción

    def spec(self) -> ToolSpec:
        return ToolSpec(self.name, self.description, {
            "type": "object",
            "properties": {param.name: param.schema() for param in self.params},
            "required": [param.name for param in self.params],
            "additionalProperties": False,
        })

    def parse(self, raw: str) -> dict:
        data = parse_object(raw)
        if set(data) != {param.name for param in self.params}:
            raise ValueError("Se esperaban otros argumentos.")
        return {param.name: param.parse(data[param.name]) for param in self.params}


@dataclass(frozen=True)
class Action:
    """Herramienta con argumentos ya validados, en forma canónica y comparable."""

    tool: Tool
    arguments: str

    @classmethod
    def parse(cls, tool: Tool, raw: str) -> "Action":
        return cls(tool, json.dumps(tool.parse(raw), sort_keys=True, ensure_ascii=False))

    @property
    def args(self) -> dict:
        return json.loads(self.arguments)

    @property
    def key(self) -> tuple[str, str]:
        # Una sola propuesta por turno, aunque cambie el texto, para no insistir.
        offer = self.tool.permission is Permission.OFFER
        return self.tool.name, "" if offer else self.arguments

    @property
    def has_effect(self) -> bool:
        return self.tool.permission is not Permission.AUTOMATIC

    def label(self) -> str:
        return self.tool.label(**self.args)


def catalog(*tools: Tool) -> Mapping[str, Tool]:
    """Conjunto cerrado de herramientas. El modelo solo puede elegir entre sus nombres."""
    result = {tool.name: tool for tool in tools}
    if len(result) != len(tools):
        raise ValueError("Hay herramientas con el mismo nombre.")
    return MappingProxyType(result)
