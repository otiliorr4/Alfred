"""Práctica 10. Fin de frase en vivo, solo con F8 y sin despachar órdenes."""
import argparse
from functools import partial
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.ensayo import PROMPTS, VALIDATION, load_small, measure, summary
from alfred.voice.final_frase import CALIBRATION, DICTATION_SILENCE, MAX_SECONDS, SILENCE, capture_auto

BG, NAVY, GREEN, WHITE = "#eff4f5", "#102d40", "#00654e", "#ffffff"
MUTED, RED, MINT, GOLD = "#425f73", "#9d3636", "#90f0cb", "#ffdd93"


class Practica10:
    number = "10"
    trial_timeout = 45
    prompts = PROMPTS
    report = staticmethod(summary)
    heading = "Final de frase"
    subtitle = (f"Small local    ·    Cierre tras {SILENCE:.1f} s de pausa    ·    "
                f"Máximo {MAX_SECONDS:g} s    ·    Sin ejecutar acciones")
    rate_cut = True
    recap = "Los tiempos de escucha y de cálculo se miden por separado."

    def __init__(self, root, loader=load_small, measure=measure):
        self.root, self.loader, self.measure = root, loader, measure
        self.engine = self.job = self.current = None
        self.history = []
        self.events = SimpleQueue()
        self.closed = False
        root.title(f"Alfred   ·   Práctica {self.number}")
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<F8>", lambda _: self.grabar())
        root.bind("<Escape>", lambda _: self.cancel())

        def label(parent, text="", color=NAVY, size=11, bold=False, **kwargs):
            widget = tk.Label(parent, text=text, fg=color, bg=parent["bg"], justify="left",
                              anchor="w", font=("Segoe UI", size, "bold" if bold else "normal"),
                              wraplength=590, **kwargs)
            widget.pack(fill="x")
            return widget

        def row():
            frame = tk.Frame(page, bg=BG)
            frame.pack(fill="x", pady=6)
            return frame

        def button(parent, text, action, bg=WHITE, fg=GREEN):
            b = tk.Button(parent, text=text, command=action, bg=bg, fg=fg, relief="flat",
                          font=("Segoe UI", 10, "bold"), padx=12, pady=6, cursor="hand2")
            b.pack(side="left", padx=(0, 7))
            return b

        page = tk.Frame(root, bg=BG, padx=16, pady=12)
        page.pack(fill="both", expand=True)
        label(page, f"Alfred    /    {self.number}    ·    {self.heading}", GREEN, 15, True)
        label(page, self.subtitle, MUTED, 10)
        panel = tk.Frame(page, bg=NAVY, padx=14, pady=10)
        panel.pack(fill="x", pady=(9, 2))
        self.title = label(panel, color=MINT, size=10, bold=True)
        self.phrase = label(panel, color=WHITE, size=16, bold=True)
        self.state = label(panel, color=GOLD, size=11, bold=True)
        self.bar = ttk.Progressbar(panel, maximum=MAX_SECONDS)
        self.bar.pack(fill="x", pady=(8, 1))
        self.guide = label(page, color=MUTED, size=10, height=2)
        actions = row()
        self.start = button(actions, "Grabar · F8", self.grabar, GREEN, WHITE)
        self.stop = button(actions, "Cancelar · Esc", self.cancel, WHITE, RED)
        self.repeat = button(actions, "Descartar y repetir", self.discard)
        self.output = ScrolledText(page, width=68, height=6, bg=WHITE, fg=NAVY, relief="flat",
                                   padx=10, pady=8, wrap="word", font=("Segoe UI", 11),
                                   exportselection=False, state="disabled")
        self.output.pack(fill="both", expand=True, pady=4)
        self.question = label(page, size=10, bold=True)
        choices = row()
        self.ok = button(choices, "Terminé", lambda: self.accept("terminé"), GREEN, WHITE)
        self.cut = button(choices, "Me cortó", lambda: self.accept("corte"), WHITE, RED)
        self.unsure = button(choices, "No sé", lambda: self.accept("duda"))
        if not self.rate_cut:
            self.cut.pack_forget()
            self.unsure.pack_forget()
        self.copy = button(choices, "Copiar resumen", self.copy_summary, NAVY, WHITE)
        self.info = label(page, color=MUTED, size=9)
        root.minsize(620, 500)
        self.begin(loading=True)
        root.after(30, self.poll)

    def display(self, text):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", text)
        self.output.configure(state="disabled")
        self.output.yview_moveto(0)

    def refresh(self, status=""):
        index = len(self.history)
        ready = self.current is not None
        busy = self.job is not None
        prompt = self.prompts[index] if index < len(self.prompts) else None
        voice = self.rate_cut and prompt is not None and not prompt.control
        self.info["text"] = "No se guarda audio. El resumen solo incluye métricas."
        self.bar["value"] = 0
        self.start["text"] = "Grabar · F8" if self.engine is not None else "Cargar Small"
        self.ok["text"] = "Terminé" if voice else "Continuar"
        for widget, enabled in ((self.start, prompt and not busy and not ready),
                                (self.stop, busy and not self.job.is_set()),
                                (self.repeat, ready), (self.ok, ready),
                                (self.cut, ready and voice), (self.unsure, ready and voice),
                                (self.copy, self.history and not busy and not ready)):
            widget["state"] = "normal" if enabled else "disabled"
        if prompt is None:
            self.title["text"] = f"{index} / {index}    ·    COMPLETADO"
            self.phrase["text"] = "Resumen de la práctica"
            self.state["text"] = "Micrófono cerrado"
            self.guide["text"] = "Pulsa «Copiar resumen» y pégalo en el chat antes de cerrar."
            self.question["text"] = self.recap
            self.display(self.report(self.history))
            return

        self.title["text"] = f"{index+1} / {len(self.prompts)}    ·    {prompt.title.upper()}"
        self.phrase["text"] = prompt.phrase
        self.guide["text"] = prompt.guide
        self.state["text"] = status or "Micrófono cerrado    ·    Pulsa F8 y espera la señal"
        if ready:
            self.show_result(self.current, prompt)
        else:
            self.question["text"] = "La transcripción aparecerá al cerrar el micrófono."
            cue = prompt.control or "Habla ahora"
            self.display(f"Espera en silencio la señal «{cue}» tras {CALIBRATION:.1f} s de calibración.\n\n"
                         "Conserva los errores del dictado. Repite solo si te equivocaste al leer "
                         "o hubo una interrupción externa.")

    def show_result(self, result, prompt):
        self.bar["value"] = result.seconds
        self.state["text"] = f"Micrófono cerrado    ·    {result.reason.capitalize()} a los {result.seconds:.2f} s"
        calc = "omitido" if result.inference is None else f"{result.inference:.2f} s"
        text = result.text or ("Sin actividad detectada" if result.inference is None else "Sin texto claro")
        self.display(f"{text}\n\nEscucha {result.seconds:.2f} s    ·    Cálculo {calc}    ·    Total {result.total:.2f} s")
        self.question["text"] = ("Pulsa «Continuar» incluso si apareció texto inesperado." if prompt.control
                                 else "¿Terminaste de hablar antes de que se cerrara el micrófono?")

    def begin(self, loading=False):
        token = self.job = Event()
        self.deadline = monotonic() + (90 if loading else self.trial_timeout)
        self.refresh("Cargando Small en CPU…" if loading else "Abriendo micrófono…")
        events, engine, loader, run = self.events, self.engine, self.loader, self.measure

        def emit(key, value):
            events.put((token, key, value))

        def work():
            try:
                result = loader() if loading else run(engine, token, emit)
            except CaptureCancelled:
                emit("error", "Operación cancelada.")
            except CaptureError as exc:
                emit("error", str(exc))
            except Exception:
                emit("error", "Revisa el modelo Small." if loading else "No pude medir. Revisa la entrada de audio.")
            else:
                emit("loaded" if loading else "result", result)

        Thread(target=work, daemon=True).start()

    def grabar(self):
        if self.closed or self.job or self.current or len(self.history) == len(self.prompts):
            return
        self.begin(loading=self.engine is None)

    def accept(self, verdict):
        if self.current is not None:
            self.history.append((self.current, verdict))
            self.current = None
            self.refresh()

    def discard(self):
        if self.current is not None:
            self.current = None
            self.refresh()

    def copy_summary(self):
        if self.history and not self.job and not self.current:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.report(self.history))
            self.info["text"] = f"Resumen copiado con {len(self.history)} tomas. Pégalo con Ctrl + V."

    def cancel(self):
        if self.job:
            self.job.set()
            self.stop["state"] = "disabled"
            self.state["text"] = "Cancelando…"

    def progress(self, sec, phase):
        self.bar["value"] = sec
        if phase == "fondo":
            cue = "Guarda silencio"
        elif self.prompts[len(self.history)].control:
            cue = self.prompts[len(self.history)].control
        else:
            cue = {"espera": "Habla ahora", "voz": "Escuchando", "pausa": "Pausa"}[phase]
        self.state["text"] = f"●  Grabando    ·    {cue}    ·    {sec:.1f} s"

    def poll(self):
        if self.closed:
            return
        if self.job and not self.job.is_set() and monotonic() > self.deadline:
            self.cancel()
        while True:
            try:
                token, key, value = self.events.get_nowait()
            except Empty:
                break
            if token is not self.job:
                continue
            if key in ("progress", "closed", "status"):
                if not token.is_set():
                    if key == "progress":
                        self.progress(*value)
                    elif key == "status":
                        self.state["text"] = value
                    else:
                        self.bar["value"] = value
                        self.state["text"] = "Micrófono cerrado    ·    Procesando en tu equipo…"
                continue
            self.job = None
            if token.is_set():
                self.refresh("Cancelado. Puedes volver a intentarlo.")
            elif key == "error":
                self.refresh(value)
            else:
                if key == "loaded":
                    self.engine = value
                else:
                    self.current = value
                self.refresh()
        self.root.after(30, self.poll)

    def close(self):
        self.closed = True
        if self.job:
            self.job.set()
        self.history.clear()
        self.current = None
        self.root.destroy()


class Validacion(Practica10):
    prompts = VALIDATION
    heading = "Validación en vivo"
    subtitle = (f"Small local    ·    Cierre tras {DICTATION_SILENCE:.1f} s de pausa    ·    "
                f"Máximo {MAX_SECONDS:g} s    ·    Sin ejecutar acciones")
    report = staticmethod(partial(summary, prompts=VALIDATION, silence=DICTATION_SILENCE))

    def __init__(self, root, loader=load_small):
        run = partial(measure, record=partial(capture_auto, silence=DICTATION_SILENCE))
        super().__init__(root, loader, run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validar", action="store_true", help="Tres frases en vivo con pausa de un segundo.")
    args = parser.parse_args()
    root = tk.Tk()
    window = Validacion if args.validar else Practica10
    window(root)
    root.mainloop()


if __name__ == "__main__":
    main()
