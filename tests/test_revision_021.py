"""Casos de la revisión independiente de Codex sobre la v0.2.1 (commit 1b83274).

Las pruebas se conservan como llegaron. En aquel commit fallaban las cinco primeras y pasaban las
dos de control. Usan los dobles de tests/conftest.py, sin claves ni llamadas de red.
"""

import io
import json
import sys
import threading
from functools import partial

import httpx2
import openai

from alfred.assistant import Assistant
from alfred.cli import Console
from alfred.interface import SESSION
from alfred.llm import OpenAIModel
from alfred.terminal import Terminal
from conftest import DONE, OFFER, WEB, FakeInterface, FakeModel, request


def test_cancelar_invalida_el_permiso_que_llega_despues(build, launchers):
    """Una respuesta tardía no debe lanzar el navegador ni conceder permisos."""
    waiting, release = threading.Event(), threading.Event()

    def late_answer():
        waiting.set()
        return SESSION if release.wait(8) else ""

    app = build(request(WEB, nombre="github"), DONE, answers=[late_answer])
    answers = []
    worker = threading.Thread(target=lambda: answers.append(app.submit("Abre GitHub")))
    worker.start()
    try:
        assert waiting.wait(5)
        app.cancel()
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive() and answers
    assert (launchers[0].call_count, tuple(app.privacy().granted)) == (0, ())


def test_cancelar_antes_de_un_error_transitorio_impide_otro_envio(memory, monkeypatch):
    """La primera consulta ya salió. Un error posterior no debe generar otra."""
    pending, release, finished = threading.Event(), threading.Event(), threading.Event()
    attempts = []

    def transport(request):
        attempts.append(json.loads(request.content)["input"])
        if len(attempts) == 1:
            pending.set()
            release.wait(10)
        return httpx2.Response(500, json={"error": {"message": "Fallo ficticio"}})

    memory.set_state("consentimiento", "OpenAI")
    with httpx2.Client(transport=httpx2.MockTransport(transport), trust_env=False) as client:
        monkeypatch.setattr(openai, "OpenAI", partial(openai.OpenAI, http_client=client))
        model = OpenAIModel("modelo-simulado", "clave-ficticia")
        complete = model.complete

        def tracked(*args, **kwargs):
            try:
                return complete(*args, **kwargs)
            finally:
                finished.set()

        monkeypatch.setattr(model, "complete", tracked)
        app = Assistant(memory, model, FakeInterface())
        answers = []
        worker = threading.Thread(target=lambda: answers.append(app.submit("Consulta de prueba")))
        worker.start()
        try:
            assert pending.wait(5)
            app.cancel()
            worker.join(3)
            assert not worker.is_alive() and answers
            app.revoke()
        finally:
            release.set()
            worker.join(5)
            assert finished.wait(6)
    assert len(attempts) == 1


def test_una_entrada_redirigida_no_puede_compartir_un_recuerdo(memory, monkeypatch):
    """El permiso general de chat no convierte en público un recuerdo privado."""
    memory.set_state("consentimiento", "OpenAI")
    key = memory.add("recuerdo", "Preferencia ficticia A", shared=False)
    model = FakeModel()
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"/compartir {key}\nHola\n/salir\n"))
    terminal = Terminal()
    assert not terminal.interactive
    ui = Console(terminal)
    ui.run(Assistant(memory, model, ui))
    assert memory.get("recuerdo", key).shared is False
    assert all("Preferencia ficticia A" not in str(req.items) for req in model.requests)


def test_un_bloque_de_comandos_locales_no_se_envia_como_chat(memory, monkeypatch):
    """Si el bloque es ambiguo, no se debe transmitir ni ejecutar por defecto."""
    memory.set_state("consentimiento", "OpenAI")
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    model = FakeModel()
    ui = Console(Terminal())
    ui.assistant = Assistant(memory, model, ui)
    ui.handle("/tarea Nota de prueba A\n/tarea Nota de prueba B")
    assert not model.requests
    assert not memory.list("tarea")


def test_el_modelo_no_puede_distinguir_un_recuerdo_privado_de_uno_ausente(memory):
    """Misma propuesta y misma negativa, con y sin coincidencia local privada."""
    memory.set_state("consentimiento", "OpenAI")
    phrase = "Prefiero los diagramas azules"

    def propose():
        model = FakeModel(request(OFFER, texto=phrase, reemplaza=None), DONE)
        app = Assistant(memory, model, FakeInterface(""))
        app.submit("Hablemos de diagramas")
        return model.results

    absent = propose()
    key = memory.add("recuerdo", phrase, shared=False)
    private = propose()
    assert memory.get("recuerdo", key).shared is False
    assert private == absent


def test_control_rechazar_una_apertura_conserva_el_contexto(build, launchers):
    app = build(request(WEB, nombre="github"), DONE, DONE, answers=[""])
    app.submit("Abre GitHub")
    app.submit("¿Por qué no se abrió?")
    launchers[0].assert_not_called()
    assert any(role == "app" and "GitHub" in text and "no autoriz" in text.lower()
               for role, text in app.model.context)


def test_control_retirar_recuerdo_limpia_el_historial_guardado(memory):
    memory.set_state("consentimiento", "OpenAI")
    key = memory.add("recuerdo", "Me gusta el color violeta", shared=True)
    app = Assistant(memory, FakeModel(), FakeInterface())
    app.set_continuity(True)
    app.submit("Mi proyecto anterior")
    assert "violeta" in str(app.model.context)
    app.share(key, False)
    new_app = Assistant(memory, FakeModel(), FakeInterface())
    assert new_app.resume() == 0
    new_app.submit("Otra pregunta")
    assert "violeta" not in str(new_app.model.context)
    assert "proyecto anterior" not in str(new_app.model.context)
