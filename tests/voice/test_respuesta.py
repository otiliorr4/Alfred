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


# Práctica 17. Referencias técnicas, solo con codes=True.

M = lab.MARK


def heard(parts):
    """Lo que dirá la voz, con el deletreo escrito en lugar de cada referencia."""
    return tuple(re.sub(f"{M}(.*?){M}", lambda m: lab._spell(m[1]), part) for part in parts)


@pytest.mark.parametrize(("text", "marked", "said"), [
    ("El modelo es AS5600.", "El modelo es ·AS5600·.", "El modelo es a ese, cinco seis cero cero."),
    ("El encoder KY-040 funciona a 5 V.", "El encoder ·KY-040· funciona a 5 voltios.",
     "El encoder ka i griega, guion, cero cuatro cero funciona a 5 voltios."),
    ("El modelo es AB-05V.", "El modelo es ·AB-05V·.", "El modelo es a be, guion, cero cinco, uve."),
    ("El modelo es A-10A.", "El modelo es ·A-10A·.", "El modelo es a, guion, uno cero, a."),
    ("Compara EC11 y E6B2-CWZ6C.", "Compara ·EC11· y ·E6B2-CWZ6C·.",
     "Compara e ce, uno uno y e, seis, be, dos, guion, ce uve doble zeta, seis, ce."),
    ("Un 2N2222 o un 74HC595.", "Un ·2N2222· o un ·74HC595·.",
     "Un dos, ene, dos dos dos dos o un siete cuatro, hache ce, cinco nueve cinco."),
    ("Pulsa F8 y usa un tornillo M3.", "Pulsa ·F8· y usa un tornillo ·M3·.", "Pulsa efe, ocho y usa un tornillo eme, tres."),
    ("Usa el **AS**5600.", "Usa el ·AS5600·.", "Usa el a ese, cinco seis cero cero."),
    ("El modelo:AB-05V.", "El modelo:·AB-05V·.", "El modelo:a be, guion, cero cinco, uve."),
    ("El AS5600: un sensor.", "El ·AS5600·: un sensor.", "El a ese, cinco seis cero cero: un sensor."),
    ("La licencia del AS5600 no importa.", "La licencia del ·AS5600· no importa.",
     "La licencia del a ese, cinco seis cero cero no importa."),
])
def test_marca_las_referencias_tecnicas_en_orden(text, marked, said):
    parts, reason = spoken(text, codes=True)
    assert not reason and parts == (marked.replace("·", M),) and heard(parts) == (said,)
    assert M not in "".join(spoken(text)[0])  # La 16B no cambia.


def test_cada_referencia_se_lee_por_grupos():
    assert lab.units("E6B2-CWZ6C") == [("letras", ["e"]), ("cifras", ["seis"]), ("letras", ["be"]),
                                        ("cifras", ["dos"]), ("guion", ["guion"]),
                                        ("letras", ["ce", "uve doble", "zeta"]), ("cifras", ["seis"]),
                                        ("letras", ["ce"])]
    assert lab.units("KY-040")[0] == ("letras", ["ka", "i griega"])


@pytest.mark.parametrize("text", [
    "No superes 5 V. Prueba entre 5-10 V, a -5 °C y con 0.25 A.", "Alimenta el módulo a 5 V.",
    "Mide 3.3V y 12V.", "Kp, Ki y Kd en KiCad, Kioto.", "Sube la ganancia, ka i, 3D y 4K.",
    "El esp32 y el Python3 no son referencias.", "La dirección es A1:B2:C3.",
    "Conecta las resistencias en serie.", "El usuario puede elegir el idioma.",
    "Revisa el código antes de cargarlo.", "El código del programa tiene dos funciones.",
    "Es un código de colores de cuatro bandas.", "El código de accesorios va en la caja.",
    "Guarda el código. De acceso libre solo hay dos.",
    "Pon dos resistencias en serie y la total es 20 kΩ.", "El código de colores es marrón y negro.",
    "Activa la licencia y el ajuste es 5 V.", "Esta serie tiene tres capítulos.", "La licencia es GPL.",
    "La licencia es libre.", "El usuario es quien decide.", "Busca el número de serie en la caja.",
    "El número de serie está en la etiqueta.",
    "El número de resistencias es alto.",
    "Anota el número de serie y comprueba que el cable es corto.",
    "El número de serie y el modelo van en la caja.", "El puerto serial es útil para depurar.",
    "La comunicación serial es sencilla y usa dos hilos.",
])
def test_las_cantidades_y_lo_demas_se_leen_como_en_la_16b(text):
    assert spoken(text, codes=True) == spoken(text) and spoken(text)[0]


@pytest.mark.parametrize(("text", "reason"), [
    ("El número de serie es AB12CD34.", lab.PROTECTED),
    ("El número de serie es ab12cd34.", lab.PROTECTED),
    ("El número de serie es XY 0001.", lab.PROTECTED),
    ("Tu código de verificación es 123 456.", lab.PROTECTED),
    ("Tu código de verificación es 01234.", lab.PROTECTED),
    ("La licencia es AbC1dE2.", lab.PROTECTED),
    ("El número de serie de tu placa es: QX7K2.", lab.PROTECTED),
    ("Su IMEI 3567 8901 aparece abajo.", lab.PROTECTED),
    ("El usuario es **ana**1990.", lab.PROTECTED),
    ("Tu código\nde verificación es 4 4 1.", lab.PROTECTED),
    ("Serie: AB12CD34.", lab.PROTECTED),
    ("El número de serie es ABCDEFGH.", lab.PROTECTED),
    ("El número de serie es abcdefgh.", lab.PROTECTED),
    ("El número de serie es **abcdefgh**.", lab.PROTECTED),
    ("Número de serie: abcdefgh", lab.PROTECTED),
    ("Tu número de cuenta es «abcdefgh».", lab.PROTECTED),
    ("El IMEI es abcdefgh.", lab.PROTECTED),
    # Lo que siga al valor no lo desprotege, sea cual sea la conjunción, la puntuación o el formato.
    ("El número de serie es abcdefgh y está en la caja.", lab.PROTECTED),
    ("El número de serie es «abcdefgh» y está en la caja.", lab.PROTECTED),
    ("El número de serie es **abcdefgh** y está en la caja.", lab.PROTECTED),
    ("Tu código de verificación es abcdefgh y caduca pronto.", lab.PROTECTED),
    ("Tu código de verificación es abcdefgh. Caduca pronto.", lab.PROTECTED),
    ("El número de serie es abcdefgh (está en la caja).", lab.PROTECTED),
    ("El número de serie es abcdefgh - revisa la caja.", lab.PROTECTED),
    ("Número de serie: abcdefgh según la etiqueta.", lab.PROTECTED),
    ("El número de serie es:abcdefgh aunque no se ve bien.", lab.PROTECTED),
    ("El número de serie es ab cd ef gh según la caja.", lab.PROTECTED),
    ("El «número de serie» es abcdefgh según la caja.", lab.PROTECTED),
    ("El serial es abcdefgh según la caja.", lab.PROTECTED),
    ("Tus códigos de verificación son abcdefgh y hgfedcba.", lab.PROTECTED),
    ("Los números de cuenta son abcdefgh y hgfedcba.", lab.PROTECTED),
    ("El código de verificación que te acaban de mandar es abcdefgh.", lab.PROTECTED),
    ("El número de serie de la placa ESP32 es abcdefgh.", lab.PROTECTED),
    # Falsos positivos aceptados: una palabra corriente no se distingue de un código de letras.
    ("El código de verificación es temporal y caduca pronto.", lab.PROTECTED),
    ("El número de serie es el que viene en la etiqueta.", lab.PROTECTED),
    ("El IMEI es un identificador del teléfono.", lab.PROTECTED),
    # Mencionar un código de autenticación basta, sin valor, verbo ni orden.
    ("1234 es tu código de verificación.", lab.PROTECTED),
    ("123 456 es tu código de verificación.", lab.PROTECTED),
    ("123456 es tu código de verificación.", lab.PROTECTED),
    ("abcdefgh es tu código de verificación.", lab.PROTECTED),
    ("**1234** es tu **código de verificación**.", lab.PROTECTED),
    ("1234 es tu código de **acceso**.", lab.PROTECTED),
    ("1234 es tu «código» de «acceso».", lab.PROTECTED),
    ("El código de verificación, que caduca pronto, es 1234.", lab.PROTECTED),
    ("El código de verificación, que caduca pronto, es 123 456.", lab.PROTECTED),
    ("El código de verificación, que caduca pronto, es abcdefgh.", lab.PROTECTED),
    ("Escribe 1234. Es tu codigo de verificacion.", lab.PROTECTED),
    ("1234 y 5678 son tus códigos de recuperación.", lab.PROTECTED),
    ("1234 es tu código de seguridad.", lab.PROTECTED),
    ("1234 es tu código de activación.", lab.PROTECTED),
    ("1234 es tu código de confirmación.", lab.PROTECTED),
    ("1234 es tu código de desbloqueo.", lab.PROTECTED),
    ("1234 es tu código de autenticación.", lab.PROTECTED),
    ("Un código de acceso sirve para entrar en una cuenta.", lab.PROTECTED),  # Coste aceptado.
    ("**Serie:** AB12CD34.", lab.PROTECTED),
    ("Tu código de verificación es QWERTY.", lab.PROTECTED),
    ("Tu código de verificación es **qwerty**.", lab.PROTECTED),
    ("El código de verificación que recibiste es XY01.", lab.PROTECTED),
    ("La clave de producto es «ABCD-EFGH».", lab.PROTECTED),
    ("El PIN es AB1234.", lab.PROTECTED),
    ("Usa la clave XK-12.", lab.PROTECTED),
    ("Escribe 12**34**56 en el AS5600.", lab.PROTECTED),
    ("La cuenta AKIA1234ABCD5678WXYZ.", lab.CODE),
    ("El AB-1-C-2-D sirve.", lab.CODE),
    ("El modelo es ab-05V.", lab.DOUBT),
    ("El modelo AB12-34 no existe.", lab.NUMBER),
    ("Prueba el LM2596-3.3.", lab.NUMBER),
    ("Mira `AS5600` en la hoja.", lab.LINK),
    ("Mira www.ejemplo.com sobre el AS5600.", lab.LINK),
])
def test_el_deletreo_no_salta_los_filtros(text, reason):
    assert spoken(text, codes=True) == ((), reason)


def test_una_referencia_nunca_se_reparte_entre_dos_tramos():
    text = ("Para medir el ángulo del eje te recomiendo un sensor magnético y una placa sencilla, "
            "por ejemplo E6B2-CWZ6C, con un ESP32-S3 y un MPU-6050 que ya tengas en el taller.")
    parts, reason = spoken(text, codes=True)
    assert not reason and len(parts) > 1 and "\0" not in "".join(parts)
    for code in ("E6B2-CWZ6C", "ESP32-S3", "MPU-6050"):
        assert sum(M + code + M in part for part in parts) == 1
    assert "".join(parts).count(M) == 6


def test_un_deletreo_demasiado_largo_queda_en_pantalla_sin_recortar():
    text = " ".join(["Compara el STM32F103C8T6 con el E6B2-CWZ6C."] * 3)
    assert spoken(text, codes=True) == ((), lab.LONG)


@pytest.mark.parametrize(("text", "codes"), [
    ("Compara el ESP32 y el ESP32-S3.", ["ESP32", "ESP32-S3"]),
    ("Compara el ESP32-S3 y el ESP32.", ["ESP32-S3", "ESP32"]),
    ("Compara el EC1 y el EC11.", ["EC1", "EC11"]),
    ("Compara el EC11 y el EC1.", ["EC11", "EC1"]),
    ("El AS5600 y otro AS5600.", ["AS5600", "AS5600"]),
    ("Usa el EC11, o sea e ce, uno uno.", ["EC11"]),  # La prosa que coincide con el deletreo sigue siendo prosa.
])
def test_cada_aparicion_llega_entera_y_en_orden(text, codes):
    parts, reason = spoken(text, codes=True)
    assert not reason and re.findall(f"{M}(.*?){M}", "".join(parts)) == codes
    assert re.sub(f"{M}(.*?){M}", r"\1", "".join(parts)) == text  # Sin restos fuera de la marca.


def test_las_apariciones_repetidas_conservan_su_orden_entre_tramos():
    text = ("Primero prueba el ESP32 con el sensor apagado y revisa que la placa arranque sin errores, "
            "luego cambia al ESP32-S3. Si falla el ESP32-S3, vuelve al ESP32 y compara las dos lecturas.")
    parts, reason = spoken(text, codes=True)
    assert not reason and len(parts) > 1
    assert [c for part in parts for c in re.findall(f"{M}(.*?){M}", part)] == ["ESP32", "ESP32-S3", "ESP32-S3", "ESP32"]
    assert all(part.count(M) % 2 == 0 for part in parts)  # Ninguna referencia cruza un cambio de tramo.
