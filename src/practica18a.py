"""Ventana de la práctica 18A. Mide cuándo se habría parado a Serena, sin pararla."""
from math import ceil
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import ttk

from alfred.voice import cortes
from alfred.voice.cortes import ALONE, CALIBRATION, KEYS, STEPS, VOICE, TrialError
from alfred.voice.interrupcion import CUE
from alfred.voice.capture import FPS

BG, NAVY, GREEN, GOLD, MINT = "#eff4f5", "#102d40", "#00654e", "#ffda86", "#9ef4d3"
QUIET = "Guarda silencio y no teclees hasta que Serena termine."
GUIDES = {CALIBRATION: QUIET, ALONE: QUIET,
          VOICE: "Espera «AHORA» y di «Alfred, espera» una vez, con tu voz normal.",
          KEYS: "Espera «AHORA» y teclea ASDF sin parar y sin hablar hasta que Serena termine."}
CUES = {CALIBRATION: "Sigue en silencio", ALONE: "Sigue en silencio",
        VOICE: "AHORA    ·    Di «Alfred, espera»", KEYS: "AHORA    ·    Teclea ASDF hasta el final"}
INTRO = ("Serena termina la frase siempre, también cuando el detector la habría parado. Aquí solo anotamos "
         "cuándo lo habría hecho. Que siga hablando no es un fallo.\n\n"
         "Son diez tomas de unos seis segundos: una calibración y tres rondas con Serena sola, tu voz y el teclado. "
         "Elige el micrófono USB y las bocinas, pon un volumen cómodo en Windows y no lo muevas, ni cambies de sitio.\n\n"
         "Conserva los resultados inesperados. Repite una toma solo si hubo una distracción.")
LIMIT = 18  # Segundos por toma, con margen para abrir y cerrar el audio.


def work(tasks, events):
    """El hilo de audio. No conoce la ventana, para que Tk nunca se libere desde aquí."""
    while (task := tasks.get()) is not None:
        token, action = task
        try:
            result = action(token)
        except TrialError as exc:
            result = TrialError(str(exc))
        except Exception:
            result = None  # Sin detalles del controlador.
        events.put((token, "end", result))


class Practica18A:
    """La 18A.2 reutiliza la elección de equipos, la cancelación y el cierre. Solo cambia lo que mide."""
    NAME = "18A"
    HEADING = "¿Cuándo habría que parar a Serena?"
    NOTE = "Cortes simulados: Serena siempre termina la frase."
    PRIVACY = "El micrófono se abre solo en cada toma. No se graba, no se transcribe y no sale de este equipo."
    STEPS, INTRO, DONE = STEPS, INTRO, "Diez de diez"
    LIMIT = LIMIT

    def __init__(self, root, loader=cortes.load, scanner=cortes.scan, run=cortes.measure):
        self.root, self.loader, self.scanner, self.run = root, loader, scanner, run
        self.clip = self.job = self.kind = self.close_by = self.playing = None
        self.closed = self.exiting = self.sure = False
        self.ports = [], []
        self.outputs = []
        self.history = []
        self.discarded = {"repetidas": 0, "canceladas": 0, "fallidas": 0}
        self.events, self.tasks = SimpleQueue(), SimpleQueue()
        root.title(f"Alfred   ·   Práctica {self.NAME}")
        root.configure(bg=BG, padx=18, pady=14)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<KeyRelease-F8>", lambda _: self.start())
        root.bind("<Escape>", lambda _: self.cancel())
        root.bind("<Unmap>", self.unmap)

        def label(parent, text, color, size, bold=False):
            widget = tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w", justify="left",
                              wraplength=690, font=("Segoe UI", size, "bold" if bold else "normal"))
            widget.pack(fill="x", pady=3)
            return widget

        def button(text, action, primary=False):
            widget = tk.Button(row, text=text, command=action, cursor="hand2", relief="flat",
                               font=("Segoe UI", 10, "bold"), padx=10, pady=7,
                               bg=GREEN if primary else "white", fg="white" if primary else GREEN)
            widget.pack(side="left", padx=(0, 7))
            return widget

        def chooser(text, action):
            line = tk.Frame(root, bg=BG)
            line.pack(fill="x", pady=2)
            tk.Label(line, text=text, bg=BG, fg=NAVY, width=11, anchor="w", font=("Segoe UI", 10, "bold")).pack(side="left")
            box = ttk.Combobox(line, state="disabled", width=68, font=("Segoe UI", 10))
            box.pack(side="left", fill="x", expand=True)
            box.bind("<<ComboboxSelected>>", lambda _: action())
            return box

        label(root, f"Alfred    /    {self.NAME}    ·    {self.HEADING}", GREEN, 16, True)
        label(root, self.NOTE, NAVY, 11, True)
        self.source = chooser("Micrófono", self.pick_source)
        self.dest = chooser("Bocinas", self.refresh)
        panel = tk.Frame(root, bg=NAVY, padx=15, pady=12)
        panel.pack(fill="x", pady=9)
        self.mic = label(panel, "", MINT, 10, True)
        self.state = label(panel, "", "white", 16, True)
        self.count = label(panel, "", MINT, 12)
        self.bar = ttk.Progressbar(panel, maximum=len(self.STEPS))
        self.bar.pack(fill="x", pady=6)
        self.guide = label(root, "", NAVY, 11, True)
        row = tk.Frame(root, bg=BG)
        row.pack(fill="x", pady=9)
        self.listen = button("Iniciar toma · F8", self.start, True)
        self.stop = button("Cancelar · Esc", self.cancel)
        self.repeat = button("Repetir última", self.retry)
        self.again = button("Reiniciar serie", self.restart)
        self.update = button("Buscar equipos", self.rescan)
        self.copy = button("Copiar resumen", self.copy_summary)
        self.detail = tk.Text(root, width=88, height=15, font=("Segoe UI", 10), wrap="word", relief="flat",
                              padx=10, pady=8, bg="white", fg=NAVY, state="disabled")
        self.detail.pack(fill="both", expand=True)
        label(root, self.PRIVACY, GREEN, 10)
        # Un solo hilo usa el audio. PortAudio debe recargarse y abrirse desde el mismo.
        Thread(target=work, args=(self.tasks, self.events), daemon=True).start()
        self.submit("load", "Preparando a Serena…", self.loader)
        root.after(25, self.poll)

    # Lo propio de cada práctica

    def advice(self, step):
        return GUIDES[self.STEPS[step]]

    def summary(self):
        return cortes.summary(self.history, self.discarded)

    def report(self):
        """Lo que se lee en la ventana entre tomas."""
        return self.summary() if self.reportable else self.INTRO

    @property
    def reportable(self):
        return bool(self.history)

    def action(self, notify):
        """La toma siguiente, sin referencias a la ventana."""
        clip, chosen, run = self.clip, self.chosen, self.run
        reference = self.history[0].sustained if self.history else None
        return lambda token: run(clip, chosen, reference, token, lambda phase: notify(token, phase))

    def failed(self, message):
        """Una toma fallida no avanza."""

    # Equipos

    @property
    def selected(self):
        source, dest = self.source.current(), self.dest.current()
        return (self.ports[0][source] if source >= 0 else None, self.outputs[dest] if dest >= 0 else None)

    @property
    def repeated(self):
        return any(port and port.copies > 1 for port in self.selected)

    @property
    def chosen(self):
        """Los dos equipos, si están elegidos y su nombre es inequívoco."""
        return self.selected if all(self.selected) and not self.repeated else None

    def show_ports(self, ports):
        """Mantiene lo elegido si sigue ahí. Al empezar propone los predeterminados de Windows."""
        before = self.selected
        self.ports = ports
        self.source["values"] = [port.label for port in ports[0]]
        if before[0] is None:
            wanted = next((p for p in ports[0] if p.preferred), None)
        else:
            wanted = before[0] if before[0] in ports[0] else None
        self.select_source(wanted, before[1])
        return before[0] is None or self.selected == before

    def select_source(self, port, dest=None):
        self.source.set("")
        if port is not None:
            self.source.current(self.ports[0].index(port))
        self.outputs = [p for p in self.ports[1] if port is not None and p.api == port.api]
        self.dest["values"] = [p.label for p in self.outputs]
        self.dest.set("")
        if dest is None:
            dest = next((p for p in self.outputs if p.preferred), None)
        if dest in self.outputs:
            self.dest.current(self.outputs.index(dest))

    def pick_source(self):
        """Las bocinas deben ser del mismo sistema de audio que el micrófono."""
        self.select_source(self.ports[0][self.source.current()])
        self.refresh()

    def rescan(self):
        if not self.job and not self.history and self.clip is not None:
            self.submit("scan", "Buscando equipos…", self.scanner)

    # Pantalla

    def refresh(self, message=""):
        i, busy = len(self.history), self.job is not None
        done = i == len(self.STEPS)
        taking = busy and self.kind == "take"
        self.sure = False
        self.again["text"] = "Reiniciar serie"
        self.mic.configure(text="●   MICRÓFONO EN USO" if taking else "●   MICRÓFONO CERRADO",
                           fg=GOLD if taking else MINT)
        self.state["text"] = message or ("Prueba terminada" if done else "Pulsa F8 para esta toma" if self.chosen else
                                         "Elige el micrófono y las bocinas")
        self.count["text"] = self.DONE if done else f"Toma {i + 1} de {len(self.STEPS)}    ·    {self.STEPS[i]}"
        self.bar["value"] = i
        if done:
            self.guide["text"] = "Pulsa «Copiar resumen» y pégalo en el chat antes de cerrar."
        elif not i and self.repeated:
            self.guide["text"] = ("Hay varios equipos con ese nombre y no puedo saber cuál abriría. Elige otra opción de "
                                  "la lista, o desconecta el repetido y pulsa «Buscar equipos».")
        elif not i and self.chosen and "USB" not in self.source.get() and any("USB" in p.name for p in self.ports[0]):
            self.guide["text"] = "Hay un micrófono USB y no está elegido. " + self.advice(0)
        else:
            self.guide["text"] = self.advice(i)

        def enable(widget, yes, on="normal"):
            widget["state"] = on if yes else "disabled"

        self.listen["text"] = "Iniciar toma · F8" if self.clip is not None else "Cargar Serena · F8"
        enable(self.listen, not busy and not done and (self.clip is None or self.chosen))
        enable(self.stop, busy and not self.job.is_set())
        enable(self.repeat, i and not busy)
        enable(self.again, i and not busy)
        enable(self.copy, self.reportable and not busy)
        enable(self.update, not i and not busy and self.clip is not None)
        for box in (self.source, self.dest):  # Cambiar de equipo exige otra calibración.
            enable(box, not i and not busy and self.clip is not None, "readonly")
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", self.report())
        self.detail.configure(state="disabled")

    # Trabajo

    def submit(self, kind, message, action):
        self.kind, self.job = kind, Event()
        self.close_by = self.playing = None
        self.deadline = monotonic() + (90 if kind == "load" else self.LIMIT)
        self.tasks.put((self.job, action))
        self.root.focus_set()  # Que ASDF no llegue a una lista ni a un botón.
        self.refresh(message)

    def start(self):
        if self.job or self.closed or len(self.history) == len(self.STEPS):
            return
        if self.clip is None:
            return self.submit("load", "Preparando a Serena…", self.loader)
        if self.chosen is None:
            return
        events = self.events
        self.submit("take", "Guarda silencio…", self.action(lambda token, phase: events.put((token, "phase", phase))))

    def poll(self):
        if self.closed:
            return
        now = monotonic()
        if self.job and not self.job.is_set() and now > self.deadline:
            self.cancel()
        while self.job:
            try:
                token, key, value = self.events.get_nowait()
            except Empty:
                break
            if token is not self.job:
                continue
            if key == "phase":
                self.phase(value, now)
            else:
                self.finish(value)
        if self.closed:
            return
        self.tick(now)
        if self.job and self.job.is_set() and self.close_by and now > self.close_by:
            self.close_by = None
            if self.kind == "take":
                self.mic.configure(text="●   CIERRE SIN CONFIRMAR", fg=GOLD)
                self.state["text"] = "El audio no responde"
                self.guide["text"] = ("No puedo iniciar otra toma hasta confirmar el cierre. Comprueba el indicador de "
                                      "micrófono de Windows o cierra esta ventana.")
        self.root.after(25, self.poll)

    def phase(self, value, now):
        if self.job.is_set():
            return
        step = STEPS[len(self.history)]
        if value == "background":
            self.state["text"] = "Guarda silencio…"
        elif value == "playing":
            self.playing = now
            self.state["text"] = "Escucha a Serena…"
        else:
            if self.playing is None:
                self.playing = now - CUE / FPS
            self.state["text"] = CUES[step]

    def tick(self, now):
        """Cuenta visible. Orienta a la persona y no interviene en la detección."""
        if self.playing is None or not self.job or self.job.is_set():
            return
        step, elapsed = STEPS[len(self.history)], now - self.playing
        if step in (VOICE, KEYS) and "AHORA" not in self.state["text"]:
            text = f"«AHORA» en {max(0, CUE / FPS - elapsed):.1f} s"
        else:
            text = f"Quedan {max(0, ceil(len(self.clip[0]) / self.clip[1] - elapsed))} s"
        self.count["text"] = f"Toma {len(self.history) + 1} de {len(STEPS)}    ·    {step}    ·    {text}"

    def finish(self, value):
        cancelled, kind = self.job.is_set(), self.kind
        self.job = self.kind = self.close_by = self.playing = None
        if self.exiting:
            return self.destroy()
        if kind == "take" and (cancelled or value is None or isinstance(value, TrialError)):
            self.discarded["canceladas" if cancelled else "fallidas"] += 1
        if cancelled:
            message = "Cancelado. Pulsa F8 para repetir."
        elif isinstance(value, TrialError):
            message = str(value)
        elif value is None:
            message = {"load": "Revisa el modelo de Serena y los equipos de audio.",
                       "scan": "No pude leer los equipos de audio.",
                       "take": "El audio falló. Revisa el micrófono y las bocinas y repite con F8."}[kind]
        elif kind == "take":
            self.history.append(value)
            message = ""
        else:
            if kind == "load":
                self.clip, value = value
            message = "" if self.show_ports(value) else "El equipo elegido ya no aparece. Elige otra vez."
        if message and kind == "take" and not cancelled:
            self.failed(message)
        self.refresh(message)

    # Acciones

    def retry(self):
        if self.history and not self.job:
            self.history.pop()
            self.discarded["repetidas"] += 1
            self.refresh()

    def restart(self):
        """Al cambiar de volumen, sitio o equipo hay que calibrar otra vez."""
        if not self.history or self.job:
            return
        if not self.sure:
            self.sure = True
            self.again["text"] = "¿Borrar y reiniciar?"
            return
        self.history.clear()
        self.discarded = dict.fromkeys(self.discarded, 0)
        self.refresh()

    def copy_summary(self):
        if self.reportable and not self.job:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.summary())
            self.state["text"] = "Resumen copiado"

    def cancel(self):
        if self.job and not self.job.is_set():
            self.job.set()
            self.close_by = monotonic() + 2
            self.stop["state"] = "disabled"
            self.state["text"] = "Cancelando…"

    def unmap(self, event):
        if event.widget is self.root and self.kind == "take":
            self.cancel()

    def close(self):
        """Espera a que el audio confirme el cierre. Si no responde en dos segundos, avisa y otro intento sale."""
        unconfirmed = self.job and self.job.is_set() and self.close_by is None
        if self.job and self.kind == "take" and not unconfirmed:
            self.exiting = True
            return self.cancel()
        self.destroy()

    def destroy(self):
        if self.closed:
            return
        self.closed = True
        if self.job:
            self.job.set()
        self.tasks.put(None)
        self.history.clear()
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Practica18A(window)
    window.mainloop()
