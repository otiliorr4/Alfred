import json

from .registry import TOOLS


def _unique_keys(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Argumentos repetidos.")
    return dict(pairs)


def validar_argumentos(nombre: str, argumentos_json: str) -> dict:
    if not isinstance(nombre, str) or nombre not in TOOLS:
        raise ValueError("Herramienta no autorizada.")
    if not isinstance(argumentos_json, str) or len(argumentos_json) > 1024:
        raise ValueError("Argumentos JSON inválidos.")
    try:
        argumentos = json.loads(argumentos_json, object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Argumentos JSON inválidos.") from exc

    opciones = TOOLS[nombre].choices
    esperados = {"nombre"} if opciones else set()
    if not isinstance(argumentos, dict) or set(argumentos) != esperados:
        raise ValueError("Se esperaban otros argumentos.")
    if opciones and argumentos["nombre"] not in opciones:
        raise ValueError("Nombre no autorizado.")
    return argumentos
