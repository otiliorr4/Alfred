"""Los planes son listas de acciones validadas, nunca instrucciones ejecutables."""

import json
from collections.abc import Mapping

from alfred.model import Call, ToolSpec
from alfred.tools import Action, Permission, Tool
from alfred.tools.validation import parse_object

MAX_ACTIONS = 8
PLAN = "ejecutar_plan"


def _plannable(tool: Tool) -> bool:
    """Un paso es una consulta o una acción con un destino enumerado.

    Las demás herramientas se encadenan llamada a llamada: así el esquema sigue siendo plano.
    """
    if tool.permission is Permission.OFFER:
        return False
    return not tool.params or (
        len(tool.params) == 1 and tool.params[0].name == "nombre" and bool(tool.params[0].choices)
    )


def plan_spec(tools: Mapping[str, Tool]) -> ToolSpec:
    steps = [tool for tool in tools.values() if _plannable(tool)]
    targets = [choice for tool in steps for param in tool.params for choice in param.choices]
    return ToolSpec(
        PLAN,
        f"Ejecuta entre 2 y {MAX_ACTIONS} acciones independientes en orden. "
        "nombre es el destino de la apertura o null para consultas. "
        "Cada paso se valida antes de empezar. Se detiene al primer fallo.",
        {
            "type": "object",
            "properties": {
                "pasos": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "accion": {"type": "string", "enum": [tool.name for tool in steps]},
                            "nombre": {"type": ["string", "null"], "enum": [None, *targets]},
                        },
                        "required": ["accion", "nombre"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["pasos"],
            "additionalProperties": False,
        },
    )


def _action(tools, name, raw) -> Action:
    if not isinstance(name, str) or name not in tools:
        raise ValueError("Herramienta no autorizada.")
    return Action.parse(tools[name], raw)


def decompose(call: Call, tools: Mapping[str, Tool]) -> list[Action]:
    """Convierte una llamada en acciones. Si una sola es inválida, se descartan todas."""
    if call.name != PLAN:
        return [_action(tools, call.name, call.arguments)]
    data = parse_object(call.arguments)
    steps = data.get("pasos")
    if set(data) != {"pasos"} or not isinstance(steps, list) or not 2 <= len(steps) <= MAX_ACTIONS:
        raise ValueError(f"Un plan necesita entre 2 y {MAX_ACTIONS} pasos.")
    actions = []
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"accion", "nombre"}:
            raise ValueError("Cada paso necesita accion y nombre.")
        raw = "{}" if step["nombre"] is None else json.dumps({"nombre": step["nombre"]})
        action = _action(tools, step["accion"], raw)
        if not _plannable(action.tool):
            raise ValueError("Esa herramienta no puede formar parte de un plan.")
        actions.append(action)
    return actions
