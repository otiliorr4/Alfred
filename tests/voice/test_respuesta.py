"""Copia hablada de la 16B. Sin modelos ni dispositivos."""
import re

import pytest

pytest.importorskip("numpy")
from alfred.voice import respuesta as lab
from alfred.voice.respuesta import spoken

LONG = ("El sistema oscila porque la ganancia proporcional es demasiado alta para la respuesta del motor, "
        "así que conviene bajarla poco a poco y observar cómo cambia la señal del sensor en cada prueba.")


@pytest.mark.parametrize(("text", "said"), [
    ("El sensor funciona correctamente.", None),
    ("Baja la ganancia. Vuelve a medir.", None),
    ("El sensor mide 25 °C.", "El sensor mide 25 grados Celsius."),
    ("El sensor recibe 5 V y la resistencia es de 10 kΩ.",
     "El sensor recibe 5 voltios y la resistencia es de 10 kiloohmios."),
    ("Usa **menos ganancia** y revisa la señal.", "Usa menos ganancia y revisa la señal."),
    ("No subas de 1 V ni bajes a -5 °C.", "No subas de un voltio ni bajes a menos 5 grados Celsius."),
    ("Entre −5 y −3 °C.", "Entre menos 5 y menos 3 grados Celsius."),
    ("Usa entre 5–10 V, un 45% o 200-300 ms.",
     "Usa entre 5 y 10 voltios, un 45 por ciento o 200 a 300 milisegundos."),
    ("Prueba con 1.5, 0,25 y 0.125.", "Prueba con uno punto cinco, cero coma dos cinco y cero punto uno dos cinco."),
    ("Sube 2.05 V.", "Sube dos punto cero cinco voltios."),
    ("Gira 45° a las 15:30.", "Gira 45 grados a las 15:30."),
    ("Es “simple” — casi. Dijo \"hola\"…", "Es «simple», casi. Dijo «hola»."),
    ("El módulo T-5 no cambia.", None),
])
def test_lee_completo_lo_que_tiene_una_sola_lectura(text, said):
    parts, reason = spoken(text)
    assert " ".join(parts) == (said or text) and not reason


@pytest.mark.parametrize(("text", "reason"), [
    ("Mira https://ejemplo.com", lab.LINK), ("Entra en ejemplo.com", lab.LINK), ("Usa `kp`.", lab.LINK),
    ("a" * 31, lab.LINK), ("La clave es bajarla.", lab.PROTECTED), ("La cla**ve** es esa.", lab.PROTECTED),
    ("El código es 123456.", lab.PROTECTED), ("Es 123**456**.", lab.PROTECTED),
    ("palabra " * 60, lab.LONG), ("", lab.FORMAT), ("Kp = 2", lab.FORMAT), ("Uso {llaves}.", lab.FORMAT),
    ("Sube 5 V/s.", lab.FORMAT), ("Mide 2 m².", lab.FORMAT), ("Usa 2*3 y 4*5.", lab.FORMAT),
    ("Gira a 1.500 vueltas.", lab.NUMBER), ("La red es 192.168.1.1.", lab.NUMBER), ("Resta 5-3.", lab.NUMBER),
    ("palabra " * 25 + "fin.", lab.SPLIT),
])
def test_lo_dudoso_queda_en_pantalla_con_su_motivo(text, reason):
    assert spoken(text) == ((), reason)


def test_divide_una_frase_larga_sin_perder_palabras():
    assert len(LONG) > lab.PART
    parts, _ = spoken(LONG)
    assert len(parts) == 2 and parts[0].endswith("motor,") and " ".join(parts) == LONG


def test_une_una_primera_frase_breve_con_lo_que_sigue():
    rest = LONG[:140].rsplit(" ", 1)[0] + "."
    parts, _ = spoken("Sí. " + rest)
    assert len(parts[0]) >= lab.SHORT and " ".join(parts) == "Sí. " + rest


def test_tres_tramos_como_maximo_y_todos_acotados():
    sentence = "Esta frase ocupa unas ochenta letras para llenar el tramo sin pasarse del límite."
    for count in (1, 2, 3):
        parts, reason = spoken(" ".join([sentence] * count))
        assert len(parts) == count and not reason
    # Si hace falta, tramos algo más largos antes que renunciar a la lectura.
    tight = " ".join(re.sub(r"\.$", "", "x " * n).strip() + "." for n in (30, 36, 30, 36))
    parts, reason = spoken(tight)
    assert not reason and len(parts) <= lab.PARTS and max(map(len, parts)) <= lab.PART
