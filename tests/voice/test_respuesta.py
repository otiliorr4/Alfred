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


@pytest.mark.parametrize(("text", "said"), [
    ("Las tres ganancias son Kp, Ki y Kd.", "Las tres ganancias son ka pe, ka i, y ka de."),
    ("No subas Ki. Mantén Kd.", "No subas ka i. Mantén ka de."),
    ("Primero Kd, luego Ki y al final Kp.", "Primero ka de, luego ka i, y al final ka pe."),
    ("Usa **Kd** y **KI**, y luego kp.", "Usa ka de y ka i, y luego ka pe."),
    ("Kp y Ki, y Kd.", "ka pe y ka i, y ka de."),
    ("En Kioto, el kit de KiCad usa K-i y Kd-2.", None),
])
def test_deletrea_las_ganancias_del_pid_una_vez_y_en_orden(text, said):
    parts, reason = spoken(text)
    assert " ".join(parts) == (said or text) and not reason


def test_una_ganancia_junto_a_un_cambio_de_tramo_no_se_pierde():
    text = ("Si la respuesta oscila mucho cuando cambias la referencia del controlador, baja Kp un poco "
            "y sube Kd, luego revisa Ki y mide otra vez la señal del sensor.")
    parts, _ = spoken(text)
    assert len(parts) == 2 and parts[0].endswith("revisa ka i,") and parts[1].startswith("y mide")
    said = " ".join(parts)
    assert [said.count(g) for g in ("ka pe", "ka i", "ka de")] == [1, 1, 1]
    assert said.index("ka pe") < said.index("ka de") < said.index("ka i")


@pytest.mark.parametrize("text", ["Usa Kp = 2.", "Mira https://ejemplo.com/Kd", "La clave de Ki es esa.", "Usa `Kd`."])
def test_las_ganancias_no_saltan_los_filtros(text):
    assert spoken(text)[0] == ()
