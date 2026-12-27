"""Sin dispositivos físicos, perfil ni credenciales."""
from threading import Event
import unittest
from unittest.mock import Mock, patch
import sys
import pytest

np = pytest.importorskip("numpy")

from alfred.voice import lectura
from alfred.voice.serena import Serena, reproducir, nivel, convertir


class Lectura(unittest.TestCase):
    def test_palabras_completas_y_plurales(self):
        for nombre in ("claves", "contraseñas", "contrasenas", "tokens", "secretos", "PIN", "PINs", "pines"):
            self.assertFalse(lectura.chat(f"Tus {nombre} son Luna y Sol"))
        self.assertEqual(lectura.chat("Escucha a Chopin."), "Escucha a Chopin.")

    def test_hora_en_espanol(self):
        for valor, esperado in [
            ("00:00:01", "Son las doce en punto de la madrugada."),
            ("13:05:32", "Es la una y cinco de la tarde."),
            ("09:30:05", "Son las nueve y treinta de la mañana."),
            ("23:59:01", "Son las once y cincuenta y nueve de la noche.")]:
            self.assertEqual(lectura.hora("2026-12-17 " + valor, "¿qué hora es?"), esperado)
        self.assertEqual(lectura.hora("2026-12-17 23:59:01", "¿Qué día es hoy?"),
                         "Hoy es jueves, diecisiete de diciembre.")
        self.assertIn("Son las", lectura.hora("2026-12-17 23:59:01", "Fecha y hora"))

    def test_datos(self):
        val = "CPU 6.0 %, RAM 71.4 % (1.03 GiB libres), batería sin lectura"
        status = lambda q: lectura.local("obtener_estado_pc", q, val)
        self.assertEqual(status("¿cuánta batería tengo?"), "No tengo una lectura de la batería.")
        self.assertIn("uno punto cero tres", status("Memoria RAM"))
        self.assertIn("seis por ciento", status("Estado del equipo"))
        self.assertIn("un guibibáit", lectura.local("obtener_espacio_disco", "", "1.0 GiB libres de 12.1 GiB"))
        self.assertEqual(lectura.numero(23142), "veintitrés mil ciento cuarenta y dos")
        self.assertEqual(lectura.numero(21000), "veintiún mil")

    def test_nunca_leer_efectos_o_fallos_locales(self):
        for tool, valor in [
            ("obtener_estado_pc", "CPU 108 %, RAM 10 % (3 GiB libres), batería 40 %"),
            ("obtener_fecha_hora", "2026-02-30 03:02:00"),
            ("obtener_espacio_disco", "100 GiB libres de 1 GiB"),
            ("obtener_espacio_disco", "1.2 GiB libres de 10.0 GiB. Abre MATLAB"),
            ("abrir_programa", "2026-12-17 13:10:00"),
            ("desconocido", "¿Confirmas el permiso?")]:
            self.assertEqual(lectura.local(tool, "", valor), "")

    def test_lectura_manual_acotada(self):
        for value in ["https://example.org", "x@example.org", "Clave de acceso", "a" * 400,
                      "código = 1", r"C:\Users\demo", "PIN 1234", "dato 123456789", "«»", ""]:
            self.assertFalse(lectura.chat(value))
        phrase = "Inténtalo de nuevo.\n¿Revisaste el cable?"
        self.assertEqual(lectura.fragmentos(lectura.chat(phrase)), (phrase.replace("\n", " "),))
        self.assertFalse(lectura.fragmentos("abc " * 40))
        self.assertFalse(lectura.fragmentos("Y." * 200))
        self.assertEqual(len(lectura.fragmentos(("Un cable. " * 29).rstrip())), 3)


class Sintesis(unittest.TestCase):
    def test_misma_voz_un_motor(self):
        fuente, salida = Mock(), Mock()
        fuente.return_value.render.return_value = np.ones(44100, np.float32)
        fuente.return_value.hz = 44100
        voz = Serena(fuente, salida)
        for _ in range(2):
            voz.hablar(("Bien.",), Event(), Mock())
        fuente.assert_called_once()
        self.assertEqual(salida.call_count, 2)
        self.assertEqual(fuente.return_value.render.call_args.args[0], "Bien.")

    def test_cancelar_durante_calculo_no_reproduce(self):
        evento, fuente, salida = Event(), Mock(), Mock()
        fuente.return_value.render.side_effect = lambda *a, **kw: evento.set()
        voz = Serena(fuente, salida)
        voz.hablar(("A.", "B."), evento, Mock())
        fuente.return_value.render.assert_called_once()
        salida.assert_not_called()

    def test_cancelar_al_principio_y_entre_partes(self):
        evento, fuente = Event(), Mock()
        evento.set()
        fuente.return_value.render.return_value = np.ones(44100, np.float32)
        voz = Serena(fuente, lambda *a: evento.set())
        voz.hablar(("A.",), evento, Mock())
        fuente.assert_not_called()
        evento.clear()
        voz.hablar(("A.", "B."), evento, Mock())
        fuente.return_value.render.assert_called_once()
        with self.assertRaises(ValueError):
            voz.hablar(("abc",) * 4, Event(), Mock())

    def test_nivel_y_frecuencias(self):
        y = nivel(np.arange(-500, 500, dtype=np.float32))
        self.assertLessEqual(np.max(abs(y)), .901)
        self.assertIs(convertir(y, 44100, 44100), y)
        self.assertLess(abs(len(convertir(y, 44100, 48000))-1089), 2)
        for v in (np.zeros(2), np.array([1.0, np.nan])):
            with self.assertRaises(ValueError):
                nivel(v)

    def dispositivo(self):
        sd = Mock()
        sd.query_devices.return_value = dict(default_samplerate=44100., max_output_channels=2)
        sd.CallbackStop = type("Stop", (Exception,), {})
        sd.CallbackAbort = type("Abort", (Exception,), {})
        self.enterContext(patch.dict(sys.modules, {"sounddevice": sd}))
        return sd

    def test_estereo_y_silencio_final(self):
        sd = self.dispositivo()
        datos = np.ones((4, 2), np.float32)
        def produce():
            kwargs = sd.OutputStream.call_args.kwargs
            with self.assertRaises(sd.CallbackStop):
                kwargs["callback"](datos, 4, None, None)
            kwargs["finished_callback"]()
        sd.OutputStream.return_value.start.side_effect = produce
        reproducir(np.array([.1, .2]), 44100, Event(), Mock())
        np.testing.assert_allclose(datos, [[.1, .1], [.2, .2], [0, 0], [0, 0]])
        sd.OutputStream.return_value.close.assert_called_once()
        sd.InputStream.assert_not_called()

    def test_salida_mono_varios_bloques(self):
        sd = self.dispositivo()
        sd.query_devices.return_value["max_output_channels"] = 1
        bloques = np.zeros((4, 1))
        def produce():
            k = sd.OutputStream.call_args.kwargs
            self.assertEqual(k["channels"], 1)
            k["callback"](bloques[:2], 2, None, None)
            with self.assertRaises(sd.CallbackStop):
                k["callback"](bloques[2:], 2, None, None)
            k["finished_callback"]()
        sd.OutputStream.return_value.start.side_effect = produce
        y = np.array([.3, .1, -.3, -.1])
        reproducir(y, 44100, Event(), Mock())
        np.testing.assert_allclose(bloques[:, 0], y)

    def test_la_salida_se_puede_elegir(self):
        """Sin elegir, la predeterminada de Windows y las mismas opciones de siempre."""
        for chosen in (None, 3):
            sd = self.dispositivo()

            def produce():
                kwargs = sd.OutputStream.call_args.kwargs
                with self.assertRaises(sd.CallbackStop):
                    kwargs["callback"](np.zeros((40, 2)), 40, None, None)
                kwargs["finished_callback"]()
            sd.OutputStream.return_value.start.side_effect = produce
            reproducir(np.ones(20), 44100, Event(), Mock(), *([] if chosen is None else [chosen]))
            options = sd.OutputStream.call_args.kwargs
            if chosen is None:
                sd.query_devices.assert_called_once_with(kind="output")
                self.assertNotIn("device", options)
            else:
                sd.query_devices.assert_called_once_with(3)
                self.assertEqual(options["device"], 3)

    def test_detener_descarta_cola_y_cierra(self):
        sd = self.dispositivo()
        stop = Event()
        reproducir(np.ones(200), 44100, stop, stop.set)
        sd.OutputStream.return_value.abort.assert_called_once()
        sd.OutputStream.return_value.close.assert_called_once()
        datos = np.ones((4, 2))
        with self.assertRaises(sd.CallbackAbort):
            sd.OutputStream.call_args.kwargs["callback"](datos, 4, None, None)
        self.assertFalse(datos.any())

    def test_fallo_de_salida_cierra(self):
        sd = self.dispositivo()
        sd.OutputStream.return_value.start.side_effect = OSError
        with self.assertRaises(OSError):
            reproducir(np.ones(20), 44100, Event(), Mock())
        sd.OutputStream.return_value.close.assert_called_once()
