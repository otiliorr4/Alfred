"""Limpieza de texto compartida por el almacén, las herramientas y las interfaces."""

import unicodedata

_ZWJ = "‍"  # Une emojis compuestos, como 👨‍💻. Los demás invisibles se rechazan.
_HIDDEN = {"Cc", "Cf", "Cs", "Zl", "Zp"}


def single_line(text: str, limit: int) -> str:
    """Devuelve una línea breve y visible, o ValueError con una explicación."""
    if not isinstance(text, str):
        raise ValueError("Se esperaba texto.")
    clean = text.replace("\t", " ").strip()
    hidden = any(unicodedata.category(c) in _HIDDEN and c not in "\t" + _ZWJ for c in text)
    if hidden or len(clean) > limit or not clean.strip(_ZWJ + " "):
        raise ValueError(f"Usa de 1 a {limit} caracteres en una sola línea, sin controles.")
    return clean


def visible(text: str) -> str:
    """Conserva saltos, tabuladores y emojis. Sustituye los controles de terminal."""
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n"))
    return "".join(c if c in "\n\t" + _ZWJ or c.isprintable() else " " for c in text)


def clip(text: str, limit: int) -> str:
    """Recorta por el centro para conservar el planteamiento y el final."""
    mark = "\n[… texto recortado …]\n"
    if len(text) <= limit:
        return text
    head = (limit - len(mark)) * 2 // 3
    return text[:head] + mark + text[head + len(mark) - limit:]
