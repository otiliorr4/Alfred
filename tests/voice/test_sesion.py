"""El Assistant real con personas, proveedor y efectos simulados."""
import sqlite3
from concurrent.futures import Future
from queue import Queue
from threading import Event, Thread
import unittest
from unittest.mock import patch

from alfred.agent import CANCELLED
from alfred.config import Settings
from alfred.interface import Question
from alfred.model import Message, Reply
from alfred.prompts import STYLES
from alfred.voice.sesion import Sesion, TextoInvalido


class FakeModel:
    provider = "OpenAI"

    def __init__(self):
        self.requests = []
        self.reply = lambda: Reply(text="Respuesta simulada")

    def complete(self, instructions, items, tools, timeout, allow_tools=True):
        self.requests.append([(m.role, m.text) for m in items if isinstance(m, Message)])
        return self.reply()

    def close(self):
        pass


class SesionTests(unittest.TestCase):
    def test_accion_fuerte_se_bloquea_sin_ofrecer_un_si(self):
        def ask_strong(*args, **kwargs):
            return self.session.ask(Question("¿Activar actuador?", strong=True))
        with patch.object(self.session.assistant, "submit", ask_strong):
            result = self.session.dispatch("Activa", "chat", self.cancel, self.approve)
        self.assertEqual(result, "")
        self.assertFalse(self.prompts)
        self.assertFalse(self.model.requests)

    def test_cancelacion_tras_pensando_antes_del_hilo_de_consulta(self):
        def interrumpir(kind, item):
            if kind == "notice" and item.text == "Pensando":
                self.cancel.set()
            else:
                self.approve(kind, item)
        result = self.session.dispatch("Explica", "chat", self.cancel, interrumpir)
        self.assertTrue(self.cancel.is_set())
        self.assertEqual(result, CANCELLED)
        self.assertFalse(self.model.requests)

    def test_recuerdo_privado_sin_clave_ni_configuracion(self):
        sesion = Sesion()
        self.addCleanup(sesion.close)
        orden = "Recuerda que uso un motor"
        with patch("alfred.config.load_settings") as config:
            with self.assertRaises(TextoInvalido):
                sesion.dispatch(orden, "chat", self.cancel, self.approve)
            result = sesion.dispatch(orden, "local", self.cancel, lambda k, t: t.answer(False))
            config.assert_not_called()
        self.assertIn("Guardado solo", result)
        self.assertEqual(sesion.assistant.privacy().private, 1)
        with self.assertRaises(TextoInvalido):
            sesion.dispatch("¿Recuerda que uso un motor?", "local", self.cancel, self.approve)

    def test_tono_del_chat_al_preparar_el_modelo(self):
        for estilo in ("directo", "sobrio", "error"):
            with self.subTest(estilo=estilo):
                sesion = Sesion()
                self.addCleanup(sesion.close)
                settings = Settings("modelo", "ficticia", estilo, "")
                with patch("alfred.config.load_settings", return_value=settings), \
                        patch("alfred.llm.OpenAIModel", return_value=self.model), \
                        patch.object(self.model, "complete", wraps=self.model.complete) as call:
                    sesion.dispatch("Explica", "chat", Event(), self.approve)
                    prompt = call.call_args.args[0]
                    self.assertIn(STYLES.get(estilo, STYLES["clasico"]), prompt)
                    self.assertIn(sesion.guidance, prompt)

    def setUp(self):
        # Fallar incluso si el núcleo intercepta una excepción del doble.
        for target in ("socket.socket.connect", "subprocess.Popen", "webbrowser.open",
                       "dotenv.main.DotEnv.dict"):
            blocked = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(blocked.assert_not_called)

        connect = sqlite3.connect

        def ephemeral(database, *args, **kwargs):
            self.assertEqual(str(database), ":memory:")
            return connect(database, *args, **kwargs)

        self.enterContext(patch("sqlite3.connect", side_effect=ephemeral))
        self.model = FakeModel()
        self.session = Sesion(model=self.model)
        self.addCleanup(self.session.close)
        self.cancel = Event()
        self.prompts = []

    def approve(self, kind, ticket):
        if kind == "question":
            self.prompts.append(ticket.question)
            ticket.answer(True)

    def test_solo_texto_revisado_e_historial_de_esta_ventana(self):
        for text in ("Calcula el doble de siete", "¿Y la mitad?"):
            answer = self.session.dispatch(text, "chat", self.cancel, self.approve)
            self.assertIn("Respuesta simulada", answer)
        self.assertEqual(len(self.model.requests), 2)
        self.assertIsInstance(self.prompts[0], Question)
        self.assertIn("OpenAI", self.prompts[0].text)
        dialog = [m for m in self.model.requests[1] if m[0] in ("assistant", "user")]
        self.assertEqual(dialog, [("user", "Calcula el doble de siete"),
                                  ("assistant", "Respuesta simulada"),
                                  ("user", "¿Y la mitad?")])
        other = Sesion(model=self.model)
        self.addCleanup(other.close)
        other.dispatch("Otro tema", "chat", Event(), self.approve)
        self.assertNotIn(("user", "¿Y la mitad?"), self.model.requests[-1])

    def test_rechazar_consentimiento_no_envia_y_vuelve_a_preguntar(self):
        def deny(kind, ticket):
            if kind == "question":
                self.prompts.append(ticket.question)
                ticket.answer(False)

        for _ in range(2):
            self.session.dispatch("Explícame el voltaje", "chat", self.cancel, deny)
        self.assertEqual(len(self.prompts), 2)
        self.assertFalse(self.model.requests)

    def test_un_si_en_texto_no_equivale_a_pulsar_autorizar(self):
        def dictated(kind, ticket):
            if kind == "question":
                ticket.answer("sí")

        self.session.dispatch("Dime un dato curioso", "chat", self.cancel, dictated)
        self.assertFalse(self.model.requests)

    def test_no_hay_cambio_automatico_de_canal(self):
        for channel, text in [("local", "Cuéntame algo"), ("chat", "Alfred, ¿qué hora es?"),
                              ("chat", "Abre MATLAB"), ("chat", "  /salir"),
                              ("chat", "  "), ("chat", "Uno\nDos"), ("chat", "a" * 501)]:
            with self.subTest(channel=channel, length=len(text)):
                with self.assertRaises(TextoInvalido):
                    self.session.dispatch(text, channel, self.cancel, self.approve)
        self.assertFalse(self.model.requests)
        self.assertFalse(self.prompts)

    def test_modo_local_no_carga_credenciales_ni_pide_red(self):
        local = Sesion()
        self.addCleanup(local.close)
        value = local.dispatch("¿Qué hora es?", "local", Event(), self.approve)
        self.assertRegex(value, r"\d\d:\d\d")
        self.assertFalse(self.prompts)

    def background(self, emit, session=None):
        result = Future()

        def run():
            try:
                result.set_result((session or self.session).dispatch(
                    "Dime un dato curioso", "chat", self.cancel, emit))
            except Exception as exc:
                result.set_exception(exc)

        Thread(target=run, daemon=True).start()
        return result

    def test_cancelar_durante_preparacion_no_lanza_peticion_tardia(self):
        lazy = Sesion()
        self.addCleanup(lazy.close)
        started, release = Event(), Event()

        def constructor(*args, **kwargs):
            started.set()
            release.wait(timeout=5)
            return self.model

        fake_settings = Settings("modelo-ficticio", "clave-ficticia", "clasico", "")
        with patch("alfred.config.load_settings", return_value=fake_settings), \
                patch("alfred.llm.OpenAIModel", side_effect=constructor):
            result = self.background(self.approve, lazy)
            try:
                self.assertTrue(started.wait(timeout=3))
                lazy.cancel()
            finally:
                release.set()
            self.assertEqual(result.result(timeout=3), CANCELLED)
        self.assertFalse(self.model.requests)

        self.assertFalse(self.prompts)

    def test_esc_justo_antes_de_submit_con_permiso_previo(self):
        self.session.dispatch("Primera pregunta", "chat", Event(), self.approve)
        submit = self.session.assistant.submit
        def interrupcion(text, **options):
            self.session.cancel()
            return submit(text, **options)
        with patch.object(self.session.assistant, "submit", interrupcion):
            result = self.session.dispatch("No enviar", "chat", self.cancel, self.approve)
        self.assertEqual(result, CANCELLED)
        self.assertEqual(len(self.model.requests), 1)
        self.session.dispatch("Siguiente", "chat", Event(), self.approve)
        self.assertEqual(len(self.model.requests), 2)
        self.assertNotIn(("user", "No enviar"), self.model.requests[-1])
        self.assertEqual(len(self.prompts), 1)

    def test_cancelar_mientras_espera_permiso_invalida_si_tardio(self):
        questions = Queue()
        result = self.background(lambda k, item: questions.put(item) if k == "question" else None)
        ticket = questions.get(timeout=3)
        self.cancel.set()
        self.session.cancel()
        self.assertEqual(result.result(timeout=3), CANCELLED)  # Sin clic adicional.
        ticket.answer(True)
        self.assertFalse(self.model.requests)
        self.session.dispatch("Pregunta nueva", "chat", Event(), self.approve)
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(len(self.model.requests), 1)

    def test_cancelar_durante_inferencia_descarta_respuesta_tardia(self):
        started, release, finished = Event(), Event(), Event()

        def late():
            started.set()
            release.wait(timeout=5)
            finished.set()
            return Reply(text="Respuesta tardía")

        self.model.reply = late
        result = self.background(self.approve)
        try:
            self.assertTrue(started.wait(timeout=3))
            self.cancel.set()
            self.session.cancel()
            self.assertEqual(result.result(timeout=3), CANCELLED)
        finally:
            release.set()
        self.assertTrue(finished.wait(timeout=3))
        self.model.reply = lambda: Reply(text="Turno nuevo")
        self.session.dispatch("Siguiente pregunta", "chat", Event(), self.approve)
        self.assertNotIn(("assistant", "Respuesta tardía"), self.model.requests[-1])
