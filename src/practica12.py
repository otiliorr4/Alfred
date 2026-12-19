"""Comparación breve de la voz de Serena. Sin micrófono ni chat."""
from queue import Empty, Queue
from random import choice
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import ttk

from alfred.voice.continuidad import RATINGS, SCRIPT, measure, prepare, summary

NAVY, GREEN, MINT, BG = "#102d40", "#00654e", "#9ef4d3", "#eff4f5"


class Practica12:
    def __init__(self, root, loader=prepare, run=measure):
        self.root, self.loader, self.run = root, loader, run
        self.events = Queue()
        self.model = self.job = self.result = None
        self.history = []
        first = choice((False, True))
        self.order = (first, not first, not first, first)
        root.title("Alfred   ·   Práctica 12")
        root.configure(bg=BG, padx=18, pady=16)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<F8>", lambda _: self.start())
        root.bind("<Escape>", lambda _: self.cancel())

        def label(parent, text, color, size, bold=False):
            widget = tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w", justify="left",
                              font=("Segoe UI", size, "bold" if bold else "normal"), wraplength=570)
            widget.pack(fill="x", pady=3)
            return widget

        def button(parent, text, command, primary=False):
            widget = tk.Button(parent, text=text, command=command, bg=GREEN if primary else "white",
                               fg="white" if primary else GREEN, cursor="hand2", padx=13, pady=7,
                               bd=0, font=("Segoe UI", 10, "bold"))
            widget.pack(side="left", padx=(0, 8))
            return widget

        label(root, "Alfred    /    12    ·    Continuidad de la voz", GREEN, 16, True)
        label(root, "Serena local    ·    Cuatro escuchas    ·    Sin micrófono ni chat", NAVY, 10)
        panel = tk.Frame(root, bg=NAVY, padx=15, pady=10)
        panel.pack(fill="x", pady=10)
        self.step = label(panel, "", MINT, 10, True)
        self.state = label(panel, "", "white", 14, True)
        self.bar = ttk.Progressbar(panel, maximum=4)
        self.bar.pack(fill="x", pady=5)
        actions = tk.Frame(root, bg=BG)
        actions.pack(fill="x")
        self.listen = button(actions, "Escuchar  ·  F8", self.start, True)
        self.stop = button(actions, "Cancelar  ·  Esc", self.cancel)
        self.copy = button(actions, "Copiar resumen", self.copy_summary)
        self.note = label(root, "Valora cómo suena la unión entre las dos oraciones.", NAVY, 11, True)
        row = tk.Frame(root, bg=BG)
        row.pack(fill="x", pady=5)
        self.ratings = [button(row, title, lambda i=i: self.rate(i)) for i, title in enumerate(RATINGS)]
        self.detail = tk.Text(root, width=72, height=9, bg="white", fg=NAVY, relief="flat", wrap="word",
                              padx=10, pady=9, font=("Segoe UI", 10), state="disabled")
        self.detail.pack(fill="both", expand=True, pady=(9, 0))
        self.start()
        root.after(30, self.poll)

    def refresh(self, message):
        n = len(self.history)
        done = n == len(self.order)
        self.step["text"] = "COMPLETADO" if done else f"ESCUCHA   {n+1} / {len(self.order)}"
        self.state["text"] = message
        self.bar["value"] = n
        self.listen["text"] = "Escuchar  ·  F8" if self.model is not None else "Cargar Serena"
        self.listen["state"] = "disabled" if self.job or self.result or done else "normal"
        self.stop["state"] = "normal" if self.job and not self.job.is_set() else "disabled"
        self.copy["state"] = "normal" if done else "disabled"
        for b in self.ratings:
            b["state"] = "normal" if self.result else "disabled"
        if done:
            self.note["text"] = "Copia el resumen antes de cerrar."
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", summary(self.history) if done else
                           f"Texto de prueba\n{SCRIPT}\n\nAjusta el volumen. Pulsa F8 una vez por escucha. "
                           "Al terminar, elige cómo sonó la transición. Esc descarta el intento.\n\n"
                           "Verás los tiempos y los modos al final.")
        self.detail.configure(state="disabled")

    def start(self):
        if self.job or self.result or len(self.history) == len(self.order):
            return
        token = self.job = Event()
        model, mode = self.model, self.order[len(self.history)]
        loading = model is None
        self.deadline = monotonic() + (90 if loading else 45)
        self.refresh("Preparando Serena en silencio…" if loading else "Escucha hasta el final…")
        events, loader, run = self.events, self.loader, self.run

        def work():
            try:
                result = loader(token) if loading else run(model, mode, token)
            except Exception:
                result = None
            events.put(result)

        Thread(target=work, daemon=True).start()

    def poll(self):
        if self.job and not self.job.is_set() and monotonic() > self.deadline:
            self.cancel()
        try:
            value = self.events.get_nowait()
        except Empty:
            pass
        else:
            cancelled = self.job.is_set()
            self.job = None
            if cancelled:
                self.refresh("Cancelado. Pulsa F8 para repetir.")
            elif value is None:
                self.refresh("Revisa Serena y la salida de audio. Reintenta con F8.")
            elif self.model is None:
                self.model = value
                self.refresh("Pulsa F8 para empezar")
            else:
                self.result = value
                self.refresh("¿Cómo sonó la transición?")
        self.root.after(30, self.poll)

    def rate(self, index):
        if self.result is None:
            return
        self.history.append((self.result, index))
        self.result = None
        self.refresh("Resultados" if len(self.history) == len(self.order) else "Pulsa F8 para continuar")

    def copy_summary(self):
        if len(self.history) == len(self.order):
            self.root.clipboard_clear()
            self.root.clipboard_append(summary(self.history))
            self.state["text"] = "Resumen copiado"

    def cancel(self):
        if self.job:
            self.job.set()
            self.refresh("Cancelando…")

    def close(self):
        if self.job:
            self.job.set()
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Practica12(window)
    window.mainloop()
