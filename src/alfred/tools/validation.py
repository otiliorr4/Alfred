import json


def _unique_keys(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Argumentos repetidos.")
    return dict(pairs)


def _reject_constant(_):
    raise ValueError("Número no válido.")


def parse_object(raw: str, limit: int = 4096) -> dict:
    """Objeto JSON acotado, sin claves repetidas ni NaN o infinitos."""
    if not isinstance(raw, str) or len(raw) > limit:
        raise ValueError("Argumentos JSON inválidos.")
    try:
        data = json.loads(raw, object_pairs_hook=_unique_keys, parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Argumentos JSON inválidos.") from exc
    if not isinstance(data, dict):
        raise ValueError("Argumentos JSON inválidos.")
    return data
