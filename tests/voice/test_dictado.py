"""Del botón F8 a un borrador. Tk oculto, sin micrófono, pesos ni proveedor."""
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock, patch

import pytest

tk = pytest.importorskip("tkinter")
np = pytest.importorskip("numpy")
from alfred.voice import glosario, modelo, ventana
from alfred.voice.ajustes import GLOSSARY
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
    monkeypatch.setattr("alfred.voice.reconocer.capture", Mock(return_value=np.ones(16000)))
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
