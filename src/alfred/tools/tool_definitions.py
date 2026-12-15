from .registry import TOOLS, Tool


def _definition(name: str, tool: Tool) -> dict:
    properties = {}
    if tool.choices:
        properties["nombre"] = {"type": "string", "enum": list(tool.choices)}
    return {
        "type": "function",
        "name": name,
        "description": tool.description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
        "strict": True,
    }


TOOL_DEFINITIONS = [_definition(name, tool) for name, tool in TOOLS.items()]
