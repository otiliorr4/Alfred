"""Práctica 16B. Copia hablada de una respuesta. El texto de la pantalla no cambia."""
import re
import unicodedata

from .lectura import CORTOS, chat, numero

LIMIT, PARTS = 320, 3  # Los mismos límites que la lectura de la ventana principal.
PART = 145
SHORT = 40  # Un tramo más breve puede acabar antes de que el siguiente esté listo.

LONG, FORMAT, SPLIT = "longitud", "formato", "límite de tramos"
PROTECTED, LINK, NUMBER = "contenido protegido", "enlace o código", "cifra ambigua"

_PROTECTED = re.compile(r"\d{6}|\b(?:claves?|contrase[nñ]as?|tokens?|secretos?|pin(?:s|es)?)\b", re.IGNORECASE)
_LINK = re.compile(r"`|://|\bwww\.|[a-z]\.[a-z]|\S{31}", re.IGNORECASE)
_TYPOGRAPHY = str.maketrans({"“": "«", "”": "»", "‘": "'", "’": "'", "—": ",", "–": "-", "−": "-", "…": "."})
_UNITS = {
    "V": "voltio", "mV": "milivoltio", "A": "amperio", "mA": "miliamperio", "W": "vatio", "kW": "kilovatio",
    "Ω": "ohmio", "kΩ": "kiloohmio", "MΩ": "megaohmio", "Hz": "hercio", "kHz": "kilohercio",
    "MHz": "megahercio", "ms": "milisegundo", "mm": "milímetro", "cm": "centímetro", "km": "kilómetro",
    "kg": "kilogramo",
}
_NUMBER = r"(?<![\w.,])(-?)(\d+(?:[.,]\d+)?)"
_ALONE = r"(?![\w/·*^+=])"  # «5 V/s» no es una cantidad de voltios.
_UNIT = re.compile(_NUMBER + rf"\s?({'|'.join(sorted(_UNITS, key=len, reverse=True))})" + _ALONE)
_DEGREES = re.compile(_NUMBER + r"\s?(?:°|º(?=C))(\s?C)?" + _ALONE)
_PERCENT = re.compile(r"(?<=\d)\s?%" + _ALONE)
_MEASURE = rf"(?:{'|'.join(_UNITS)}|°\s?C|ºC|°|%)"
_RANGE = re.compile(rf"(?<![\w.,-])(\bentre )?(\d+(?:[.,]\d+)?)\s?-\s?(?=\d+(?:[.,]\d+)?\s?{_MEASURE}{_ALONE})", re.IGNORECASE)
_GROUPED = re.compile(r"(?<![\w.,])(?!0[.,])\d+[.,]\d{3}(?!\d)|\d[.,]\d+[.,]\d|\d\s?-\s?\d")
_DECIMAL = re.compile(r"(?<![\w.,])(\d{1,5})([.,])(\d{1,4})(?![\w])")

# Ganancias del PID. Serena las leía como una sílaba y «Ki y» se fundía en una sola «i».
_GAINS = {"p": "ka pe", "i": "ka i", "d": "ka de"}
_GAIN = re.compile(r"(?<![\w-])[Kk]([PpIiDd])(?![\w-])(?:(?<=[Ii])(,?)(\s+y)(?=\s))?")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_CLAUSE = re.compile(r"(?<=[,;:])\s+|\s+(?=(?:pero|porque|aunque|mientras|cuando)\b)")


def _measure(match, name, plural):
    sign, amount = match[1], match[2]
    return f"{sign}{'un' if amount == '1' else amount} {name if amount == '1' else plural}"


def _adapt(text):
    """Solo formas con una lectura posible. Lo demás lo rechaza el filtro posterior."""
    text = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", text)
    text = re.sub(r'(?<!\w)"([^"\n]+)"(?!\w)', r"«\1»", text)
    text = _GAIN.sub(lambda m: _GAINS[m[1].lower()] + ("," + m[3] if m[3] else ""), text)
    text = _RANGE.sub(lambda m: f"{m[1] or ''}{m[2]} {'y' if m[1] else 'a'} ", text)
    if _GROUPED.search(text):
        return None
    text = _DEGREES.sub(lambda m: _measure(m, "grado", "grados") + (" Celsius" if m[3] else ""), text)
    text = _UNIT.sub(lambda m: _measure(m, _UNITS[m[3]], _UNITS[m[3]] + "s"), text)
    text = _PERCENT.sub(" por ciento", text)
    # Serena omite el signo menos y confunde los decimales escritos con cifras.
    text = re.sub(r"(?<![\w.,)])-(?=\d|un\b)", "menos ", text)
    return _DECIMAL.sub(lambda m: f"{numero(int(m[1]))} {'punto' if m[2] == '.' else 'coma'} "
                                  + " ".join(CORTOS[int(d)] for d in m[3]), text)


def _split(phrase, limit):
    """Une frases mientras quepan. Solo divide una frase si es larga o sigue a un tramo muy corto."""
    parts = []

    def add(piece):
        if parts and len(parts[-1]) + 1 + len(piece) <= limit:
            parts[-1] += " " + piece
            return True
        return False

    for sentence in _SENTENCE.split(phrase):
        if add(sentence):
            continue
        if len(sentence) > PART or (parts and len(parts[-1]) < SHORT):
            for clause in _CLAUSE.split(sentence):
                if not add(clause):
                    parts.append(clause)
        else:
            parts.append(sentence)
    return tuple(parts)


def spoken(text):
    """(tramos, ""), con la respuesta completa, o ((), motivo). El motivo no contiene texto."""
    text = unicodedata.normalize("NFC", text).translate(_TYPOGRAPHY).strip()
    if _PROTECTED.search(text):
        return (), PROTECTED
    if _LINK.search(text):
        return (), LINK
    copy = _adapt(text)
    if copy is None:
        return (), NUMBER
    copy = re.sub(r"\s+,", ",", " ".join(copy.split()))
    if len(copy) > LIMIT:
        return (), LONG
    if _PROTECTED.search(copy):
        return (), PROTECTED
    phrase = chat(copy)  # El filtro de siempre decide sobre lo que de verdad se leerá.
    if not phrase:
        return (), FORMAT
    for limit in (127, PART):  # Tramos más cortos empiezan antes. Los largos solo si hacen falta.
        parts = _split(phrase, limit)
        if len(parts) <= PARTS and all(len(part) <= PART for part in parts):
            return parts, ""
    return (), SPLIT
