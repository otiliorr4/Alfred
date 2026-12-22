"""La ventana de la 18A sin abrir audio, pantalla visible ni portapapeles real."""
import gc
from threading import Event, Thread, get_ident
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
tk = pytest.importorskip("tkinter")
from alfred.voice.cortes import STEPS, Port, Take, TrialError
import practica18a
from practica18a import Practica18A

USB = Port("MME", "Mic USB", preferred=True)
BUILTIN = Port("MME", "Mic interno")
SHARED = Port("Windows WASAPI", "Mic USB")
OUT, OTHER, WASAPI = Port("MME", "Bocinas", preferred=True), Port("MME", "Monitor"), Port("Windows WASAPI", "Bocinas")
PORTS = [BUILTIN, USB, SHARED], [OTHER, OUT, WASAPI]
CLIP = np.zeros(5500, dtype="float32"), 1000
FIRST = Take(-60., -43., -40., None, None, None, 0.)
LATER = Take(-60., -25., -40., 2., 2.08, None, .2)


class Bench:
    def __init__(self, monkeypatch, ports=PORTS):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            pytest.skip("Tk sin pantalla disponible")
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda *exc: self.errors.append(exc)
        self.copy = Mock()
        monkeypatch.setattr(self.root, "clipboard_clear", Mock())
        monkeypatch.setattr(self.root, "clipboard_append", self.copy)
        self.run, self.scan = Mock(side_effect=[FIRST] + [LATER] * 20), Mock(return_value=ports)
        self.app = Practica18A(self.root, Mock(return_value=(CLIP, ports)), self.scan, self.run)
        self.wait()

    def wait(self, until=None):
        until = until or (lambda: self.app.job is None)
        limit = monotonic() + 4
        while not until():
            self.root.update()
            assert not self.errors and monotonic() < limit
            sleep(.005)

    def takes(self, n):
        for _ in range(n):
            self.app.start()
            self.wait()


@pytest.fixture
def make(monkeypatch):
    """Cierra cada ventana y libera Tk en este hilo, no en el de audio."""
    made = []

    def build(ports=PORTS):
        made.append(Bench(monkeypatch, ports))
        return made[-1]

    yield build
    for bench in made:
        bench.app.destroy()
        assert not bench.errors
        vars(bench).clear()
    gc.collect()


@pytest.fixture
def bench(make):
    return make()


def test_explica_que_serena_termina_y_muestra_los_equipos_antes_de_empezar(bench):
    app = bench.app
    bench.run.assert_not_called()
    assert "Serena termina la frase siempre" in app.detail.get("1.0", "end")
    assert app.chosen == (USB, OUT) and "Mic USB" in app.source.get() and "Bocinas" in app.dest.get()
    assert "CERRADO" in app.mic["text"] and app.listen["state"] == "normal"


def test_diez_tomas_con_los_equipos_elegidos_y_resumen(bench):
    app = bench.app
    for i in range(len(STEPS)):
        app.listen.invoke()
        assert "EN USO" in app.mic["text"] and str(app.source["state"]) == "disabled"
        app.start()  # Una segunda pulsación no abre otra toma.
        bench.wait()
        assert "CERRADO" in app.mic["text"] and len(app.history) == i + 1
    app.start()
    assert bench.run.call_count == 10
    assert [c.args[2] for c in bench.run.call_args_list] == [None] + [-43.] * 9
    assert all(c.args[0] is CLIP and c.args[1] == (USB, OUT) for c in bench.run.call_args_list)
    assert all(step not in map(str, c.args) for c in bench.run.call_args_list for step in STEPS)  # A ciegas.
    app.copy.invoke()
    text = bench.copy.call_args.args[0]
    assert text.count("\n") == 16 and "Ningún criterio" in text
    assert not any(name in text for name in ("Mic", "Bocinas", "MME"))


def test_la_senal_y_la_cuenta_dependen_de_la_toma(bench):
    app, go = bench.app, Event()

    def slow(clip, chosen, reference, token, notify):
        for phase in ("background", "playing", "cue"):
            notify(phase)
            go.wait(3)
            go.clear()
        return LATER

    app.history = [FIRST, FIRST]
    bench.run.side_effect = slow
    app.start()
    bench.wait(lambda: "silencio" in app.state["text"])
    go.set()
    bench.wait(lambda: "«AHORA» en" in app.count["text"])
    go.set()
    bench.wait(lambda: "AHORA" in app.state["text"] and "Quedan" in app.count["text"])
    assert "Alfred, espera" in app.state["text"] and "Toma 3 de 10" in app.count["text"]
    go.set()
    bench.wait()
    app.history = [FIRST]
    app.start()
    bench.wait(lambda: "silencio" in app.state["text"])
    go.set()
    bench.wait(lambda: "Quedan" in app.count["text"])
    go.set()
    bench.wait(lambda: app.state["text"] == "Sigue en silencio")
    go.set()
    bench.wait()


def test_repetir_y_reiniciar(bench):
    app = bench.app
    bench.takes(3)
    app.repeat.invoke()
    assert len(app.history) == 2 and app.discarded["repetidas"] == 1
    app.again.invoke()
    assert len(app.history) == 2 and "Borrar" in app.again["text"]
    app.again.invoke()
    assert not app.history and app.discarded["repetidas"] == 0
    assert str(app.source["state"]) == "readonly"
    bench.takes(1)
    assert bench.run.call_args.args[2] is None  # Vuelve a calibrar.


def test_cambiar_de_equipo_ajusta_las_bocinas_y_solo_antes_de_calibrar(bench):
    app = bench.app
    app.source.current(2)
    app.pick_source()
    assert app.chosen is None and list(app.dest["values"]) == [WASAPI.label]
    assert app.listen["state"] == "disabled"
    app.start()
    bench.run.assert_not_called()
    app.dest.current(0)
    app.refresh()
    bench.takes(1)
    assert bench.run.call_args.args[1] == (SHARED, WASAPI)
    assert str(app.source["state"]) == str(app.dest["state"]) == "disabled" and app.update["state"] == "disabled"


def test_buscar_equipos_no_cambia_de_microfono_en_silencio(bench):
    app = bench.app
    bench.scan.return_value = [USB, BUILTIN], [OUT]
    app.update.invoke()
    bench.wait()
    assert app.chosen == (USB, OUT)
    bench.scan.return_value = [Port("MME", "Mic interno", preferred=True)], [OUT]
    app.update.invoke()
    bench.wait()
    assert app.chosen is None and "ya no aparece" in app.state["text"]
    app.start()
    bench.run.assert_not_called()


def test_avisa_si_el_usb_no_es_el_elegido(make):
    bench = make(([Port("MME", "Mic interno", preferred=True), Port("MME", "Mic USB")], [OUT]))
    assert "Hay un micrófono USB" in bench.app.guide["text"]
    bench.app.source.current(1)
    bench.app.pick_source()
    assert "Hay un micrófono USB" not in bench.app.guide["text"]


def test_un_nombre_repetido_se_ve_pero_no_se_puede_usar(make):
    twins = Port("MME", "Mic USB", copies=2, preferred=True)
    bench = make(([twins, SHARED], [OUT, WASAPI]))
    app = bench.app
    assert "repetido" in app.source.get() and "Hay varios equipos" in app.guide["text"]
    assert app.chosen is None and app.listen["state"] == "disabled"
    app.start()
    bench.run.assert_not_called()
    bench.scan.return_value = [Port("MME", "Mic USB"), SHARED], [Port("MME", "Bocinas", copies=2), OTHER, WASAPI]
    app.update.invoke()  # Se desconectó el micrófono repetido, pero hay dos bocinas iguales.
    bench.wait()
    assert app.selected == (USB, OUT) and app.chosen is None and "Hay varios equipos" in app.guide["text"]
    app.dest.current(1)
    app.refresh()
    assert app.chosen == (USB, OTHER) and app.listen["state"] == "normal"
    app.source.current(1)
    app.pick_source()
    app.dest.current(0)
    bench.takes(1)
    assert bench.run.call_args.args[1] == (SHARED, WASAPI)


def test_un_error_no_avanza_ni_muestra_detalles(bench):
    app = bench.app
    bench.run.side_effect = [RuntimeError("nombre privado"), TrialError("Se perdió audio."), FIRST]
    bench.takes(1)
    assert not app.history and "privado" not in app.state["text"] and "CERRADO" in app.mic["text"]
    bench.takes(1)
    assert app.state["text"] == "Se perdió audio." and app.discarded["fallidas"] == 2
    bench.takes(1)
    assert len(app.history) == 1


@pytest.mark.parametrize("how", ["esc", "minimizar", "límite"])
def test_cancelar_descarta_aunque_llegue_un_resultado(bench, how):
    app = bench.app
    bench.takes(1)

    def late(clip, chosen, reference, token, notify):
        notify("cue")
        assert token.wait(3)
        notify("cue")
        return LATER

    bench.run.side_effect = late
    app.start()
    bench.wait(lambda: "Alfred" in app.state["text"] or "silencio" in app.state["text"])
    if how == "esc":
        app.stop.invoke()
    elif how == "minimizar":
        app.unmap(Mock(widget=app.detail))
        assert not app.job.is_set()
        app.unmap(Mock(widget=app.root))
    else:
        app.deadline = 0
    bench.wait()
    assert len(app.history) == 1 and app.discarded["canceladas"] == 1 and "Cancelado" in app.state["text"]
    assert "CERRADO" in app.mic["text"]


def test_un_cierre_sin_confirmar_bloquea_otra_toma_hasta_que_responda(bench, monkeypatch):
    app, stuck = bench.app, Event()

    def hang(clip, chosen, reference, token, notify):
        stuck.wait(3)
        return FIRST

    bench.run.side_effect = hang
    app.start()
    app.cancel()
    app.close_by = 1e-9
    bench.wait(lambda: "SIN CONFIRMAR" in app.mic["text"])
    app.start()
    assert bench.run.call_count == 1 and app.listen["state"] == "disabled"
    stuck.set()
    bench.wait()
    assert "CERRADO" in app.mic["text"] and not app.history


@pytest.mark.parametrize("again", [True, False])
def test_cerrar_espera_al_audio_y_otro_intento_sale(bench, again):
    app, stuck, started = bench.app, Event(), Event()

    def hang(clip, chosen, reference, token, notify):
        started.set()
        token.wait(3)
        stuck.wait(3)
        return FIRST

    bench.run.side_effect = hang
    app.start()
    bench.wait(started.is_set)
    app.close()
    app.close()  # Un doble clic no se salta la espera.
    assert app.job.is_set() and not app.closed
    app.close_by = 1e-9
    bench.wait(lambda: "SIN CONFIRMAR" in app.mic["text"])
    if again:
        app.close()
    else:
        stuck.set()  # El audio responde tarde: se cierra solo, como se pidió.
        bench.wait(lambda: app.closed)
    assert app.closed and not app.history
    stuck.set()


def test_cerrar_con_audio_que_responde(bench):
    app = bench.app
    bench.run.side_effect = lambda clip, chosen, reference, token, notify: token.wait(3) and FIRST
    app.start()
    app.close()
    bench.wait(lambda: app.closed)
    assert not app.history


def test_el_hilo_de_audio_no_retiene_la_ventana(monkeypatch, make):
    started = []
    monkeypatch.setattr(practica18a, "Thread", lambda **kw: started.append(kw) or Thread(**kw))
    bench = make()
    assert started[0]["args"] == (bench.app.tasks, bench.app.events)
    assert started[0]["target"] is practica18a.work and started[0]["daemon"]


def test_todo_el_audio_pasa_por_el_mismo_hilo(bench):
    threads = set()
    bench.scan.side_effect = lambda token: threads.add(get_ident()) or PORTS
    bench.run.side_effect = lambda *args: threads.add(get_ident()) or FIRST
    bench.app.rescan()
    bench.wait()
    bench.takes(2)
    assert len(threads) == 1 and get_ident() not in threads
