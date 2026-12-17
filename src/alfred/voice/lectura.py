"""Conversión a español de resultados confirmados. No llama herramientas ni modelos."""
from datetime import datetime
import re
import unicodedata

DEMO = "Aquí estoy. ¿Qué vamos a construir hoy?"
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
DIAS = "lunes martes miércoles jueves viernes sábado domingo".split()
CORTOS = ("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce "
          "quince dieciséis diecisiete dieciocho diecinueve veinte veintiuno veintidós "
          "veintitrés veinticuatro veinticinco veintiséis veintisiete veintiocho veintinueve").split()
DECENAS = "cero diez veinte treinta cuarenta cincuenta sesenta setenta ochenta noventa".split()
CENTENAS = "cero ciento doscientos trescientos cuatrocientos quinientos seiscientos setecientos ochocientos novecientos".split()
NUM = r"([0-9]{1,5}(?:\.[0-9]{1,2})?)"
STATUS = re.compile(rf"CPU {NUM} %, RAM {NUM} % \({NUM} GiB libres\), batería (?:sin lectura|{NUM} %)")
DISK = re.compile(rf"{NUM} GiB libres de {NUM} GiB")


def numero(n):
    if not 0 <= n < 100000:
        raise ValueError("Cantidad fuera de rango.")
    if n < 30:
        return CORTOS[n]
    if n < 100:
        return DECENAS[n // 10] + (" y " + CORTOS[n % 10] if n % 10 else "")
    if n == 100:
        return "cien"
    if n < 1000:
        return CENTENAS[n // 100] + (" " + numero(n % 100) if n % 100 else "")
    miles = "mil" if n < 2000 else apocopar(numero(n // 1000)) + " mil"
    return miles + (" " + numero(n % 1000) if n % 1000 else "")


def apocopar(n):
    return re.sub(r"uno$", "un", n).replace("veintiun", "veintiún")


def cantidad(valor):
    entero, _, dec = valor.partition(".")
    dec = dec.rstrip("0")
    parte = " punto " + " ".join(CORTOS[int(c)] for c in dec) if dec else ""
    return numero(int(entero)) + parte


def porcentaje(n):
    return cantidad(n) + " por ciento"


def hora(valor, pregunta):
    when = datetime.strptime(valor, "%Y-%m-%d %H:%M:%S")
    h = when.hour % 12 or 12
    reloj = "Es la una" if h == 1 else "Son las " + numero(h)
    if when.minute:
        reloj += " y " + numero(when.minute)
    else:
        reloj += " en punto"
    if when.hour < 6:
        reloj += " de la madrugada"
    elif when.hour < 12:
        reloj += " de la mañana"
    elif when.hour < 19:
        reloj += " de la tarde"
    else:
        reloj += " de la noche"
    fecha = f"Hoy es {DIAS[when.weekday()]}, {numero(when.day)} de {MESES[when.month-1]}."
    if re.search(r"\b(fecha|día|dia)\b", pregunta.casefold()):
        return fecha + (" " + reloj + "." if "hora" in pregunta.casefold() else "")
    return reloj + "."


def local(herramienta, pregunta, valor):
    """Si cambia el formato del núcleo, conservar solo el texto en pantalla."""
    if herramienta == "obtener_fecha_hora":
        try:
            return hora(valor, pregunta)
        except ValueError:
            return ""
    if herramienta == "obtener_espacio_disco" and (m := DISK.fullmatch(valor)):
        libre, total = m.groups()
        if float(libre) > float(total):
            return ""
        if float(libre) == 1:
            return "Te queda un guibibáit libre en el disco."
        return f"Te quedan {cantidad(libre)} guibibáits libres en el disco."
    if herramienta == "obtener_estado_pc" and (m := STATUS.fullmatch(valor)):
        cpu, ram, disponible, bateria = m.groups()
        if any(float(n) > 100 for n in (cpu, ram, bateria) if n is not None):
            return ""
        nivel = ("No tengo una lectura de la batería." if bateria is None else
                 f"La batería está al {porcentaje(bateria)}.")
        if "bater" in pregunta.casefold():
            return nivel
        if re.search(r"\b(ram|memoria)\b", pregunta.casefold()):
            if float(disponible) == 1:
                return "Tienes un guibibáit de memoria libre."
            return f"Tienes {cantidad(disponible)} guibibáits de memoria libre."
        return (f"El procesador está al {porcentaje(cpu)} y la memoria al {porcentaje(ram)}. "
                + nivel)
    return ""


def chat(respuesta):
    """Solo prosa breve solicitada con F9. No cortar frases ni interpretar código o enlaces."""
    if not 0 < len(respuesta) <= 320:
        return ""
    frase = " ".join(unicodedata.normalize("NFC", respuesta).split())
    if not re.fullmatch(r"[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ0-9 .,¿?¡!;:()'«»%\-]+", frase):
        return ""
    if not re.search(r"[a-zA-Záéíóúñ]", frase) or re.search(
            r"\S{31}|\d{6}|[a-zA-Z]\.[a-zA-Z]|\b(?:claves?|contrase[nñ]as?|tokens?|secretos?|pin(?:s|es)?)\b",
            frase, re.IGNORECASE):
        return ""
    return frase


def fragmentos(frase):
    """A lo sumo 3 tramos completos, cada uno acotado para la síntesis local."""
    if not 0 < len(frase) <= 320:
        return ()
    tramos = []
    for parte in re.split(r"(?<=[.!?])\s+", frase.strip()):
        if not parte or len(parte) > 145:
            return ()
        if tramos and len(tramos[-1]) + len(parte) < 128:
            tramos[-1] += " " + parte
        else:
            tramos.append(parte)
    return tuple(tramos) if len(tramos) <= 3 else ()
