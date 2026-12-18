"""Validación del margen de un segundo con entrada de audio simulada."""
from threading import Event
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
from alfred.voice.final_frase import capture_auto, capture_margins
from .test_capture import device, signal


@pytest.mark.parametrize("rate", [16000, 44100])
def test_pausa_de_900_ms_en_vivo_coincide_con_simulacion(rate):
    samples = signal(rate, (.7, 1, .06), (1.9, 2.6, .08))
    context, _ = device(rate, samples)
    with context:
        predicted = capture_margins(Event(), Mock())
    for ms, seconds in ((800, 1.8), (1000, 3.6)):
        context, fake = device(rate, samples)
        with context:
            result = capture_auto(Event(), Mock(), silence=ms / 1000)
        assert fake.closed and result.reason == "pausa"
        assert result.seconds == predicted[ms].seconds == seconds
        np.testing.assert_array_equal(result.audio, predicted[ms].audio)
    assert predicted[800].posterior and not predicted[1000].posterior


@pytest.mark.parametrize("duration, amplitude, run_ms", [(1, .012, 0), (.06, .08, 60)])
def test_diagnostico_distingue_senal_debil_de_rafaga_breve(duration, amplitude, run_ms):
    # Un pico durante la calibración no debe contar para el diagnóstico de voz.
    samples = signal(16000, (.1, .14, .4), (1, 1 + duration, amplitude))
    context, _ = device(16000, samples)
    with context:
        result = capture_auto(Event(), Mock(), silence=1.0)
    assert result.audio is None and result.reason == "sin actividad"
    assert result.seconds == 6
    assert result.gate.max_run_ms == run_ms
    assert result.gate.threshold_db == pytest.approx(-39.03, abs=.05)
    assert result.gate.peak_db == pytest.approx(20 * np.log10(amplitude / np.sqrt(2)), abs=.05)


def test_validacion_en_ventana_usa_un_segundo_y_no_copia_textos(monkeypatch):
    tk = pytest.importorskip("tkinter")
    from time import monotonic, sleep
    from practica10 import Validacion
    from .test_reconocer import segment

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk sin pantalla disponible")
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args)
    copy = Mock()
    monkeypatch.setattr(root, "clipboard_clear", Mock())
    monkeypatch.setattr(root, "clipboard_append", copy)
    engine = Mock()
    engine.transcribe.return_value = ([segment("No habrás texto privado")], None)
    app = Validacion(root, loader=lambda: engine)

    def wait():
        limit = monotonic()+5
        while app.job:
            root.update()
            assert not errors and monotonic() < limit
            sleep(.01)

    try:
        wait()
        assert len(app.prompts) == 3
        for i in range(3):
            samples = signal(16000) if i == 0 else signal(16000, (.7, 1, .06), (1.9, 2.6, .08))
            context, fake = device(16000, samples)
            with context:
                app.start.invoke()
                wait()
            assert fake.closed and app.current.seconds == (6 if i == 0 else 3.6)
            app.ok.invoke()
        assert engine.transcribe.call_count == 2
        app.copy.invoke()
        text = copy.call_args.args[0]
        assert "pausa 1.0 s" in text and "variante con h" in text
        assert "apertura 0/80 ms" in text and "apertura 80/80 ms" in text
        assert "«no» inicial sí" in text and "privado" not in text
    finally:
        app.close()
