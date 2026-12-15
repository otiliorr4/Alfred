"""Los planes son listas de acciones validadas, nunca instrucciones ejecutables."""

import json
from dataclasses import dataclass

from alfred.llm import Call
from alfred.tools.registry import TOOLS
from alfred.tools.validation import validar_argumentos

MAX_ACTIONS = 8
PLAN = {
    "type": "function",
    "name": "ejecutar_plan",
    "description": (
        "Ejecuta entre 2 y 8 acciones independientes en orden. "
        "nombre es el destino de la apertura o null para consultas. "
        "Cada paso se valida antes de empezar. Se detiene al primer fallo."
    ),
    "strict": True,
    "parameters": {
        "type": "object",
        "properties": {
            "pasos": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "accion": {"type": "string", "enum": list(TOOLS)},
                        "nombre": {
                            "type": ["string", "null"],
                            "enum": [None, *(v for t in TOOLS.values() for v in t.choices)],
                        },
                    },
                    "required": ["accion", "nombre"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["pasos"],
        "additionalProperties": False,
    },
}


@dataclass(frozen=True)
class Action:
    name: str
    arguments: str

    def label(self) -> str:
        target = json.loads(self.arguments).get("nombre", "").replace("_", " ")
        if target:
            return f"Abrir {target}"
        return {
            "obtener_estado_pc": "Estado del equipo",
            "obtener_fecha_hora": "Fecha y hora",
            "obtener_espacio_disco": "Disco",
        }.get(self.name, self.name.replace("_", " "))


def _action(name, raw) -> Action:
    args = validar_argumentos(name, raw)
    return Action(name, json.dumps(args, sort_keys=True))


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def decompose(call: Call) -> list[Action]:
    if call.name != PLAN["name"]:
        return [_action(call.name, call.arguments)]
    if len(call.arguments) > 4096:
        raise ValueError
    try:
        args = json.loads(call.arguments, object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError from exc
    if not isinstance(args, dict) or set(args) != {"pasos"}:
        raise ValueError
    steps = args["pasos"]
    if not isinstance(steps, list) or not 2 <= len(steps) <= MAX_ACTIONS:
        raise ValueError
    actions = []
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"accion", "nombre"}:
            raise ValueError
        target = step["nombre"]
        raw = {} if target is None else {"nombre": target}
        actions.append(_action(step["accion"], json.dumps(raw)))
    return actions
