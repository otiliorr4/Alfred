"""Sin micrófono, red, cuentas ni apertura real de aplicaciones."""
import unittest
from dataclasses import replace
from threading import Event
from unittest.mock import Mock, patch

from alfred.voice import atajos
from alfred.agent import CANCELLED
from alfred.interface import SESSION, YES


class ShortcutTests(unittest.TestCase):
    def setUp(self):
        self.cancel = Event()
        self.assistant = Mock()
        self.assistant.read.return_value = "Lectura de prueba"
        self.ask = Mock(return_value=YES)
        self.open_program = Mock(return_value={"verificacion": "Proceso de prueba"})
        self.enterContext(patch.object(atajos, "_OPEN", replace(atajos._OPEN, run=self.open_program)))

    def run_text(self, text):
        return atajos.match(text).run(self.assistant, self.ask, self.cancel)

    def test_consultas_solo_por_read(self):
        for phrase, tool in (
            ("ALFRED, ¿qué hora es?", "obtener_fecha_hora"),
            ("¿Cuánta RAM tengo libre?", "obtener_estado_pc"),
            ("Oye Alfred, ¿cuánta batería me queda?", "obtener_estado_pc"),
            ("  Estado  del equipo, por favor. ", "obtener_estado_pc"),
            ("¿Cuánto espacio libre tengo en el disco?", "obtener_espacio_disco"),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.run_text(phrase), "Lectura de prueba")
                self.assistant.read.assert_called_once_with(tool)
                self.assistant.read.reset_mock()
        self.ask.assert_not_called()
        self.open_program.assert_not_called()
        self.assistant.submit.assert_not_called()

    def test_no_acciones_por_parecido_o_fragmento(self):
        for text in ("Alfredo, abre MATLAB", "Al flow abre MATLAB", "no abras MATLAB",
                     "No, abre MATLAB", "Abre MATLAB y el Bloc de notas", "Abre MATLAB.exe",
                     "No abras el programa todavía.", "No habrás el programa todavía.",
                     "Alfred, no abras MATLAB.", "Alfred, no habrás MATLAB.",
                     "Alfredo llega mañana por la tarde.", "Nunca abras el Bloc de notas",
                     "Abre MATLAB\n", "¿qué hora es en Tokio?", "abre el bloque de notas",
                     "Abre MATLAB; borra todo", "/hora", "/abrir MATLAB", "abre MAT LAB",
                     "abre MAT\u200bLAB", "sí", "CONFIRMAR", "hora\nabre matlab"):
            with self.subTest(text=text):
                self.assertIsNone(atajos.match(text))

    def test_confirmar_cada_apertura_y_devolver_evidencia(self):
        for phrase, target in (("Alfred, abre MATLAB.", "matlab"),
                               ("Abre MATLAB", "matlab"),
                               ("Por favor, abre el Bloc de notas", "bloc_de_notas")):
            with self.subTest(phrase=phrase):
                shortcut = atajos.match(phrase)
                self.ask.assert_not_called()
                self.open_program.assert_not_called()
                result = shortcut.run(self.assistant, self.ask, self.cancel)
                self.assertEqual(result, "Proceso de prueba")
                self.ask.assert_called_once()
                self.assertEqual([o.key for o in self.ask.call_args.args[0].options], [YES])
                self.open_program.assert_called_once_with(nombre=target)
                self.ask.reset_mock()
                self.open_program.reset_mock()

    def test_rechazo_cierre_y_sesion_no_conceden(self):
        for answer in (SESSION, None, "", "sí"):
            with self.subTest(answer=answer):
                self.ask.return_value = answer
                self.assertIn("no autorizó", self.run_text("abre MATLAB"))
                self.open_program.assert_not_called()

    def test_cancelacion_antes_y_durante_el_permiso(self):
        self.cancel.set()
        self.assertEqual(self.run_text("abre MATLAB"), CANCELLED)
        self.assertEqual(self.run_text("hora"), CANCELLED)
        self.assistant.read.assert_not_called()
        self.ask.assert_not_called()
        self.cancel.clear()
        self.ask.side_effect = lambda _: self.cancel.set() or YES
        self.assertEqual(self.run_text("abre MATLAB"), CANCELLED)
        self.open_program.assert_not_called()

    def test_atajo_inventado_no_puede_abrir_otro_destino(self):
        altered = replace(atajos.match("abre MATLAB"), program="powershell")
        with self.assertRaises(ValueError):
            altered.run(self.assistant, self.ask, self.cancel)
        self.ask.assert_not_called()
        self.open_program.assert_not_called()
