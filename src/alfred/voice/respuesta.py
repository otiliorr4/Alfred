"""Práctica 16B. Copia hablada de una respuesta. El texto de la pantalla no cambia."""
import re
import unicodedata

from .lectura import CORTOS, chat, numero

LIMIT, PARTS = 320, 3  # Los mismos límites que la lectura de la ventana principal.
PART = 145
SHORT = 40  # Un tramo más breve puede acabar antes de que el siguiente esté listo.

LONG, FORMAT, SPLIT = "longitud", "formato", "límite de tramos"
PROTECTED, LINK, NUMBER = "contenido protegido", "enlace o código", "cifra ambigua"
CODE, DOUBT = "referencia larga", "referencia dudosa"
MARK = "\x1f"  # Rodea cada referencia en los tramos de la 17. La voz la monta letra a letra.
_OPEN, _CLOSE = "\x02", "\x03"  # Delimitan cada deletreo provisional hasta repartir los tramos.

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
# Práctica 17. Modelos de componentes, como AS5600, KY-040 o 2N2222: letras en mayúscula y cifras en una
# palabra, con guiones opcionales. Empieza por letra, o por cifra si una letra va seguida de otra cifra.
# Una cantidad como 5V, 3.3V o 5-10V no lo es. Tras «modelo:» o «sensor,» sí. Dentro de una dirección,
# una versión o un decimal, como A1:B2 o LM2596-3.3, no se toca.
_CODE = re.compile(r"(?:(?<=[^\W\d_][:,])|(?<![\w.,:/-]))(?=[A-Z0-9-]*[0-9])"
                   r"(?:[A-Z][A-Z0-9]*|[0-9]+[A-Z]+[0-9][A-Z0-9]*)(?:-[A-Z0-9]+)*(?![\w/-]|[.,:]\w)")
_LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [name.replace("_", " ") for name in (
    "a be ce de e efe ge hache i jota ka ele eme ene o pe cu erre ese te u uve uve_doble equis i_griega zeta"
).split()]))
CODE_LONG, CODE_GROUPS = 14, 4  # Más caracteres o grupos no se aprenden de oído.
# Una etiqueta de dato privado seguida de su valor. «Conecta las resistencias en serie», «Esta serie tiene
# tres capítulos» o «El usuario puede elegir» no declaran ninguno. No depende de que haya un modelo.
_ID_NUMBER = r"(?:n[uú]meros?|n\.?\s?º)\s+de\s+(?:serie|cuenta|tarjeta|pasaporte|cliente|socio|pedido|tel[eé]fono)"
_LABEL = (rf"{_ID_NUMBER}"
          r"|serie(?=\s*[:=])|serial|s/n|licencia|clave\s+de\s+producto|c[oó]digo(?:\s+de\s+[^\W\d_]+)?|imei|mac"
          r"|matr[ií]cula|usuario|pasaporte|curp|rfc|dni|nif|nie|clabe|iban|folio|cuenta\s+bancaria")
# Mencionar un código de autenticación basta, aunque sea para explicarlo. No se busca el valor ni se mira el
# verbo o el orden: «1234 es tu código de verificación». «Código» a secas, «de colores» o «del programa» no lo son.
_ACCESS = (r"c[oó]digos?[^\w.!?]+de[^\w.!?]+(?:verificaci[oó]n|autenticaci[oó]n|acceso|seguridad|activaci[oó]n"
           r"|confirmaci[oó]n|desbloqueo|recuperaci[oó]n)")
# Una etiqueta que solo nombra otro identificador. Declararla basta: una palabra corriente y un código de letras
# no se distinguen, y lo que siga no lo aclara. «Puerto serial» no lo es.
_SECRET = (rf"{_ID_NUMBER}|(?<!puerto )(?<!monitor )(?<!bus )(?<!interfaz )(?<!ón )serial|s/n|imei|iban|clabe|curp"
           r"|clave\s+de\s+producto")
_DECLARED = (r"[^\w\s.,;:=!?]*(?:\s+(?!(?:y|e|o|u|ni|pero|porque|cuando|si|aunque)\b)[^\s.,;:=!?]+){0,8}?"
             r"(?:\s*[:=]|\s+(?:es|son|era|ser[aá]|ser[ií]a|queda)\b)")
# Unas palabras entre la etiqueta y el verbo: «El código de verificación que recibiste es…».
_BETWEEN = r"(?:\s+(?!(?:y|e|o|u|ni|pero|porque|cuando|si|aunque)\b)[^\W\d_]+){0,3}"
_SAID = r"(?:\s*[:=]\s*|\s+(?:es|son|era|ser[aá]|ser[ií]a|queda):?\s+)"
# Un valor con alguna cifra o en mayúsculas, como XY 0001 o QWERTY.
_VALUE = r"[«\"'(]?(?:[^\W\d_]{1,4}\s+)?(?:[^\s]*\d|(?-i:[A-Z][A-Z0-9-]{3,})(?![\w-]))"
_PRIVATE = re.compile(
    rf"\b(?:{_LABEL})\b(?:{_BETWEEN}{_SAID}{_VALUE}"
    rf"|\s+[«\"'(]?[^\s]*\d)"  # Sin verbo, el valor va justo detrás: «IMEI 35…», «licencia AbC1…».
    rf"|\b(?:{_SECRET})\b{_DECLARED}|\b{_ACCESS}\b", re.IGNORECASE)
# Una letra pegada a una cantidad, como «ab-05V»: puede ser un modelo. No se lee como voltios.
_GLUED = re.compile(rf"[^\W\d_]-?\d+(?:[.,]\d+)?(?:{'|'.join(sorted(_UNITS, key=len, reverse=True))}){_ALONE}")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_CLAUSE = re.compile(r"(?<=[,;:])\s+|\s+(?=(?:pero|porque|aunque|mientras|cuando)\b)")


def _measure(match, name, plural):
    sign, amount = match[1], match[2]
    return f"{sign}{'un' if amount == '1' else amount} {name if amount == '1' else plural}"


def _unformat(text):
    text = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", text)
    return re.sub(r'(?<!\w)"([^"\n]+)"(?!\w)', r"«\1»", text)


def units(code):
    """Grupos de nombres en orden: ("letras", [...]), ("cifras", [...]) o ("guion", ["guion"])."""
    groups = []
    for i, part in enumerate(code.split("-")):
        if i:
            groups.append(("guion", ["guion"]))
        for run in re.findall(r"[A-Z]+|[0-9]+", part):
            groups.append(("cifras", [CORTOS[int(c)] for c in run]) if run[0].isdigit() else
                          ("letras", [_LETTERS[c] for c in run]))
    return groups


def _spell(code):
    """La forma escrita del deletreo. Mide la lectura y pasa por los filtros. La voz usa units."""
    return ", ".join(" ".join(names) for _, names in units(code))


def _codes(text):
    """(texto con cada referencia deletreada entre _OPEN y _CLOSE, [referencias en orden]), o (None, motivo).

    El deletreo va sin espacios hasta el final, para que ninguna división lo corte. Cada aparición se
    identifica por su posición, no por su grafía: ESP32 no se confunde con el principio de ESP32-S3.
    """
    if _PRIVATE.search(text):
        return None, PROTECTED
    found = [m[0] for m in _CODE.finditer(text) if not re.search(r"\d-\d", m[0])]  # «12-34» sigue siendo cifra.
    if any(len(c.replace("-", "")) > CODE_LONG or c.count("-") >= CODE_GROUPS for c in found):
        return None, CODE
    spelled = []

    def spell(match):
        if match[0] not in found:
            return match[0]
        spelled.append(match[0])
        return _OPEN + _spell(match[0]).replace(" ", "\0") + _CLOSE

    text = _CODE.sub(spell, text)
    return (None, DOUBT) if _GLUED.search(text) else (text, spelled)


def _adapt(text):
    """Solo formas con una lectura posible. Lo demás lo rechaza el filtro posterior."""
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


def spoken(text, *, codes=False):
    """(tramos, ""), con la respuesta completa, o ((), motivo). El motivo no contiene texto.

    Con codes, deletrea las referencias técnicas antes que nada, para que «AB-05V» no acabe en voltios.
    """
    text = unicodedata.normalize("NFC", text).translate(_TYPOGRAPHY).strip()
    if _PROTECTED.search(text):
        return (), PROTECTED
    if _LINK.search(text):
        return (), LINK
    text = _unformat(text)
    if _PROTECTED.search(text) or _LINK.search(text):  # Un formato pudo ocultarlo.
        return (), PROTECTED if _PROTECTED.search(text) else LINK
    spelled = []
    if codes:
        text, spelled = _codes(text)
        if text is None:
            return (), spelled
    copy = _adapt(text)
    if copy is None:
        return (), NUMBER
    copy = re.sub(r"\s+,", ",", " ".join(copy.split()))
    said = re.sub(f"[{_OPEN}{_CLOSE}]", "", copy).replace("\0", " ")  # Lo que de verdad se leerá.
    if len(said) > LIMIT:
        return (), LONG
    if _PROTECTED.search(said):
        return (), PROTECTED
    phrase = chat(said)  # El filtro de siempre decide sobre lo que de verdad se leerá.
    if not phrase:
        return (), FORMAT
    if spelled:
        phrase = copy  # La misma frase, con cada deletreo aún indivisible y delimitado.
    for limit in (127, PART):  # Tramos más cortos empiezan antes. Los largos solo si hacen falta.
        parts = _split(phrase, limit)
        if len(parts) <= PARTS and all(len(part) <= PART for part in parts):
            order = iter(spelled)  # Cada deletreo vuelve a ser su referencia, en el mismo orden.
            return tuple(re.sub(f"{_OPEN}[^{_CLOSE}]*{_CLOSE}", lambda m: MARK + next(order) + MARK, part)
                         for part in parts), ""
    return (), SPLIT
