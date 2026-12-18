"""Pistas de dictado locales. Se guardan solo por decisión explícita."""
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from unicodedata import normalize

DEFAULT = "Alfred, MATLAB, Simulink, Arduino, ESP32, STM32"
MAX_BYTES = 2048


def clean(text: str) -> str:
    if len(text) > MAX_BYTES:
        raise ValueError("El glosario es demasiado largo.")
    terms = {}
    for raw in normalize("NFC", text).replace("\r\n", "\n").replace("\n", ",").split(","):
        word = raw.strip(" ")
        if not word:
            continue
        if (len(word) > 40 or not any(c.isalnum() for c in word)
                or any(not (c.isalnum() or c in " ._+#-/'") for c in word)):
            raise ValueError("Usa términos de hasta 40 caracteres, sin controles ni símbolos especiales.")
        word = " ".join(word.split())
        terms.setdefault(word.casefold(), word)
    result = ", ".join(terms.values())
    if len(terms) > 24 or len(result) > 240:
        raise ValueError("Máximo 24 términos y 240 caracteres en total.")
    return result


def read(path: Path) -> str:
    try:
        with path.open("rb") as source:
            data = source.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return DEFAULT
    if not data:
        raise ValueError("El archivo del glosario está vacío.")
    if len(data) > MAX_BYTES:
        raise ValueError("El glosario es demasiado largo.")
    return clean(data.decode("utf-8-sig"))


def save(path: Path, text: str) -> str:
    value = clean(text)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(tmp.name)
    try:
        with tmp:
            # Una línea vacía desactiva las pistas de forma explícita. Un archivo
            # de cero bytes puede ser el resultado de una escritura interrumpida.
            tmp.write(value.encode("utf-8") or b"\n")
            tmp.flush()
            os.fsync(tmp.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return value
