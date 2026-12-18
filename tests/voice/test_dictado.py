"""Del botón F8 a un borrador. Tk oculto, sin micrófono, pesos ni proveedor."""
import logging
from contextlib import contextmanager
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock, patch

import pytest

tk = pytest.importorskip("tkinter")
np = pytest.importorskip("numpy")
from alfred.voice import glosario, modelo, ventana
from alfred.voice.ajustes import GLOSSARY
from alfred.voice.final_frase import Endpoint
from .test_capture import device, signal
from alfred.voice.sesion import Sesion
from .test_reconocer import segment
from .test_sesion import FakeModel


@pytest.fixture
def window(tmp_path, monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args)
    engine = Mock()
    loader = Mock(return_value=engine)
    monkeypatch.setattr(ventana, "load", loader)
    monkeypatch.setattr("alfred.voice.reconocer.capture_auto",
                        Mock(return_value=Endpoint(np.ones(16000), 2.4, "pausa")))
    provider = FakeModel()
    path = tmp_path / "glosario.txt"
    session = Sesion(provider)

    def wait(app):
        limit = monotonic()+5
        while app.token is not None:
            root.update()
            assert not errors and monotonic() < limit, errors
            sleep(.01)

    def create(name="small"):
        app = ventana.Conversacion(root, session=session, model=name, glossary_path=path, voz=Mock())
        wait(app)
        return app

    try:
        yield create, wait, loader, engine, provider, path
    finally:
        root.destroy()
        session.close()


@pytest.mark.parametrize("model", ["small", "base"])
def test_frases_dictadas_solo_crean_borrador(window, model):
    create, wait, loader, engine, provider, path = window
    if model == "base":
        path.write_text("No leer", encoding="utf-8")
    app = create(model)
    loader.assert_called_once_with(*modelo.whisper(model)[:2])
    assert glosario.DEFAULT == GLOSSARY
    with patch.object(app.session, "dispatch") as send:
        for text, local in [("No habrás el programa todavía.", False),
                            ("No abras MATLAB.", False), ("Alfredo, abre MATLAB.", False),
                            ("Compara MATLAB con Simulink.", False), ("Alfred, abre MATLAB.", True)]:
            engine.transcribe.return_value = ([segment(text)], None)
            app.rec.invoke()
            wait(app)
            opts = engine.transcribe.call_args.kwargs
            assert opts["beam_size"] == 3 and opts["language"] == "es"
            assert opts.get("hotwords") == (GLOSSARY if model == "small" else None)
            assert app.text() == text and app.draft["state"] == "normal"
            assert (app.local["state"] == "normal") == local
        send.assert_not_called()
    assert not provider.requests and not app.ticket
    assert app.voz.hablar.call_count == 0


def test_dictado_correcto_no_aparece_en_registros(window, caplog):
    create, wait, _, engine, provider, _ = window
    app = create()
    private = "Borrador confidencial 67391"
    engine.transcribe.return_value = ([segment(private)], None)
    with caplog.at_level(logging.DEBUG):
        app.rec.invoke()
        wait(app)
    assert app.text() == private and not provider.requests
    assert private not in caplog.text + app.log.get("1.0", "end")


@pytest.mark.parametrize("fixed", [False, True])
def test_cerrar_durante_la_toma_libera_la_entrada(window, fixed):
    from alfred.voice.final_frase import capture_auto

    create, wait, _, engine, provider, _ = window
    app = create()
    app.fixed.set(fixed)
    context, fake = device(16000)
    opened, closed = Event(), Event()

    @contextmanager
    def stream(**kwargs):
        opened.set()
        try:
            yield
        finally:
            closed.set()

    fake.InputStream = stream
    with (context, patch("alfred.voice.reconocer.capture_auto", wraps=capture_auto),
          patch.object(app.root, "destroy") as destroy):
        app.rec.invoke()
        assert opened.wait(2)
        app.close()
        assert closed.wait(1)
        wait(app)
        destroy.assert_called_once()
    engine.transcribe.assert_not_called()
    assert not provider.requests


def test_edicion_inmediata_sin_modificar_borrador(window, caplog):
    create, wait, loader, engine, provider, path = window
    app = create()
    app.set_draft("Mensaje pendiente")
    with patch.object(tk.Toplevel, "grab_set"):
        app.glossary.invoke()
    dialog = next(w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel))
    editor = next(w for w in dialog.winfo_children() if isinstance(w, tk.Text))
    buttons = {b["text"]: b for row in dialog.winfo_children() for b in row.winfo_children()
               if isinstance(b, tk.Button)}
    editor.insert("end", ", <|es|>")
    buttons["Guardar"].invoke()
    assert dialog.winfo_exists() and not path.exists()
    editor.delete("1.0", "end")
    editor.insert("1.0", "Ejemplo privado")
    buttons["Guardar"].invoke()
    assert not dialog.winfo_exists()
    assert glosario.read(path) == "Ejemplo privado"
    assert app.text() == "Mensaje pendiente"
    engine.transcribe.return_value = ([segment("Hora")], None)
    app.rec.invoke()
    wait(app)
    assert engine.transcribe.call_args.kwargs["hotwords"] == "Ejemplo privado"
    assert "Ejemplo privado" not in caplog.text + app.log.get("1.0", "end")
    assert not provider.requests and loader.call_count == 1


def test_glosario_invalido_avisa_sin_filtrar_contenido(window, caplog):
    create, wait, _, engine, _, path = window
    path.write_bytes(b"privado\xff")
    app = create()
    engine.transcribe.return_value = ([segment("Hora")], None)
    app.rec.invoke()
    wait(app)
    log = app.log.get("1.0", "end")
    assert "sin pistas" in log and "privado" not in log + caplog.text
    assert "hotwords" not in engine.transcribe.call_args.kwargs
    with patch.object(tk.Toplevel, "grab_set"):
        app.glossary.invoke()
    dialog = next(w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel))
    assert any("Guardar lo reemplazará" in w["text"] for w in dialog.winfo_children()
               if isinstance(w, tk.Label))
    cancel = next(b for row in dialog.winfo_children() for b in row.winfo_children()
                  if isinstance(b, tk.Button) and b["text"] == "Cancelar")
    cancel.invoke()
    assert path.read_bytes() == b"privado\xff"


def test_esc_descarta_inferencia_tardia(window):
    create, wait, _, engine, provider, _ = window
    app = create()
    app.set_draft("Texto anterior")
    entered, release = Event(), Event()

    def transcribe(*args, **kwargs):
        entered.set()
        release.wait(3)
        return [segment("Alfred, abre MATLAB.")], None

    engine.transcribe.side_effect = transcribe
    app.rec.invoke()
    try:
        assert entered.wait(2)
        assert app.glossary["state"] == "disabled"
        app.cancel()
    finally:
        release.set()
    wait(app)
    assert app.text() == "Texto anterior" and not app.ticket and not provider.requests
    assert "Se conserva el borrador anterior" in app.state["text"]


@pytest.mark.parametrize("model", ["small", "base"])
def test_f8_automatico_y_fijo_misma_ventana(window, model):
    from alfred.voice.final_frase import capture_auto

    create, wait, _, engine, provider, _ = window
    app = create(model)
    assert not app.fixed.get()
    engine.transcribe.return_value = ([segment("No abras MATLAB.")], None)
    samples = signal(44100, (1.6, 2.0, .08), (2.9, 3.6, .07))
    with patch("alfred.voice.reconocer.capture_auto", wraps=capture_auto) as auto:
        for fixed, seconds in [(False, "4.60"), (True, "6.00"), (False, "4.60")]:
            if app.fixed.get() != fixed:
                app.fixed_option.invoke()
                assert ("1.5 s" if fixed else "0.5 s") in app.state["text"]
                assert "perder el inicio" in app.state["text"]
            context, fake = device(44100, samples)
            with context:
                app.rec.invoke()
                assert app.fixed_option["state"] == "disabled"
                wait(app)
            assert fake.closed and app.fixed_option["state"] == "normal"
            assert f"Escucha {seconds} s" in app.times["text"]
            assert "MICRÓFONO CERRADO" in app.mic["text"]
            assert app.text() == "No abras MATLAB." and app.local["state"] == "disabled"
            assert engine.transcribe.call_args.kwargs.get("hotwords") == (GLOSSARY if model == "small" else None)
        assert auto.call_count == 2
    assert not provider.requests and engine.transcribe.call_count == 3


def test_limite_y_sin_actividad_no_generan_acciones(window):
    create, wait, _, engine, provider, _ = window
    app = create()
    app.set_draft("Borrador pendiente")
    ends = [Endpoint(None, 6, "sin actividad"), Endpoint(np.ones(16000), 6, "límite")]
    with patch("alfred.voice.reconocer.capture_auto", side_effect=ends):
        app.rec.invoke()
        wait(app)
        assert app.text() == "Borrador pendiente" and "voz sostenida" in app.log.get("1.0", "end")
        assert "Se conserva el borrador anterior" in app.state["text"]
        engine.transcribe.assert_not_called()
        engine.transcribe.return_value = ([segment("Abre MATLAB")], None)
        app.rec.invoke()
        wait(app)
        assert "Límite" in app.state["text"] and app.text() == "Abre MATLAB"
        assert not provider.requests and not app.ticket


def test_cancelar_antes_de_whisper_no_reabre_la_entrada(window):
    create, wait, _, engine, provider, _ = window
    app = create()
    app.set_draft("Borrador anterior")
    entered, release = Event(), Event()

    def delayed(cancel, progress, *, silence):
        progress(.5, "espera")
        entered.set()
        release.wait(4)
        return Endpoint(np.ones(16000), 3.1, "pausa")

    with patch("alfred.voice.reconocer.capture_auto", side_effect=delayed) as auto:
        app.rec.invoke()
        try:
            assert entered.wait(2)
            app.stop.invoke()
            app.listen()
        finally:
            release.set()
        wait(app)
        auto.assert_called_once()
    assert app.text() == "Borrador anterior" and not provider.requests
    assert "Se conserva el borrador anterior" in app.state["text"]
    engine.transcribe.assert_not_called()
