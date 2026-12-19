"""Interrupción en vivo. El micrófono solo se abre por petición explícita."""
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import ttk

from alfred.voice.interrupcion import STEPS, TrialError, measure, prepare, summary

BG, NAVY, GREEN, GOLD = "#eff4f5", "#102d40", "#00654e", "#ffda86"
CUES = {"Calibración": "Sigue en silencio", "Silencio": "Sigue en silencio",
        "Voz": "AHORA    ·    Di «Alfred, espera»", "Teclado": "AHORA    ·    Teclea ASDF varias veces"}


class Practica13:
    number = "13"
    heading = "Interrumpir a Serena"
    report = staticmethod(summary)
    instructions = ("Cinco tomas breves\n\nPrimero medimos cuánto se oye Serena en el micrófono. "
                    "Luego probamos silencio, voz, teclado y voz.\n\n"
                    "El detector reacciona al nivel del sonido. Conserva los cortes inesperados y "
                    "las veces que siga hablando. Repite solo si hubo una distracción.")

    def __init__(self, root, loader=prepare, run=measure):
        self.root, self.loader, self.run = root, loader, run
        self.clip = self.job = None
        self.history = []
        self.events = SimpleQueue()
        root.title(f"Alfred   ·   Práctica {self.number}")
        root.configure(bg=BG, padx=18, pady=14)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<F8>", lambda _: self.start())
        root.bind("<Escape>", lambda _: self.cancel())

        def label(parent, text, color, size, bold=False):
            widget = tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w", justify="left",
                              wraplength=570, font=("Segoe UI", size, "bold" if bold else "normal"))
            widget.pack(fill="x", pady=3)
            return widget

        def button(text, action, primary=False):
            widget = tk.Button(row, text=text, command=action, cursor="hand2", relief="flat",
                               font=("Segoe UI", 10, "bold"), padx=11, pady=7,
                               bg=GREEN if primary else "white", fg="white" if primary else GREEN)
            widget.pack(side="left", padx=(0, 8))
            return widget

        label(root, f"Alfred    /    {self.number}    ·    {self.heading}", GREEN, 16, True)
        label(root, "Usa las bocinas de la laptop. Mantén el mismo volumen y distancia.", NAVY, 10)
        panel = tk.Frame(root, bg=NAVY, padx=15, pady=12)
        panel.pack(fill="x", pady=9)
        self.mic = label(panel, "", "#9ef4d3", 10, True)
        self.state = label(panel, "", "white", 15, True)
        self.bar = ttk.Progressbar(panel, maximum=len(STEPS))
        self.bar.pack(fill="x", pady=6)
        self.guide = label(root, "", NAVY, 11, True)
        row = tk.Frame(root, bg=BG)
        row.pack(fill="x", pady=9)
        self.listen = button("Iniciar · F8", self.start, True)
        self.stop = button("Cancelar · Esc", self.cancel)
        self.repeat = button("Repetir última", self.retry)
        self.copy = button("Copiar resumen", self.copy_summary)
        self.detail = tk.Text(root, width=73, height=10, font=("Segoe UI", 10), wrap="word", relief="flat",
                              padx=10, pady=8, bg="white", fg=NAVY, state="disabled")
        self.detail.pack(fill="both", expand=True)
        label(root, "El micrófono se abre solo al iniciar una toma. Sin grabaciones guardadas ni chat.", GREEN, 10)
        self.start()
        root.after(25, self.poll)

    def refresh(self, message=""):
        i = len(self.history)
        done = i == len(STEPS)
        busy = self.job is not None
        active = busy and self.clip is not None
        title = "FINAL" if done else f"{i+1} / {len(STEPS)}    ·    {STEPS[i].upper()}"
        self.mic.configure(text=title + ("    ·    MICRÓFONO EN USO" if active else "    ·    MICRÓFONO CERRADO"),
                           fg=GOLD if active else "#9ef4d3")
        self.state["text"] = message or ("Prueba terminada" if done else "Pulsa F8 para esta toma")
        self.bar["value"] = i
        if done:
            self.guide["text"] = "Copia el resumen y pégalo en el chat antes de cerrar."
        elif i < 2:
            self.guide["text"] = "Deja que Serena hable. No hables ni teclees."
        else:
            self.guide["text"] = ("Espera «AHORA» y di «Alfred, espera» una vez, con voz normal."
                                  if STEPS[i] == "Voz" else "Espera «AHORA» y teclea ASDF varias veces sin hablar.")
        self.listen.configure(text="Iniciar · F8" if self.clip is not None else "Cargar Serena",
                              state="disabled" if done or busy else "normal")
        self.stop["state"] = "normal" if busy and not self.job.is_set() else "disabled"
        self.repeat["state"] = "normal" if i and not busy else "disabled"
        self.copy["state"] = "normal" if done and not busy else "disabled"
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", self.report(self.history) if i else self.instructions)
        self.detail.configure(state="disabled")

    def start(self):
        if self.job or len(self.history) == len(STEPS):
            return
        token = self.job = Event()
        clip, loader, run, events = self.clip, self.loader, self.run, self.events
        reference = self.history[0].sustained if self.history else None
        self.deadline = monotonic() + (90 if clip is None else 18)
        self.refresh("Preparando a Serena…" if clip is None else "Guarda silencio…")

        def work():
            try:
                result = loader(token) if clip is None else run(clip, reference, token, events.put)
            except TrialError as exc:
                result = TrialError(str(exc))
            except Exception:
                result = None
            events.put(result)

        Thread(target=work, daemon=True).start()

    def poll(self):
        if self.job and not self.job.is_set() and monotonic() > self.deadline:
            self.cancel()
        while self.job:
            try:
                value = self.events.get_nowait()
            except Empty:
                break
            if isinstance(value, str):
                if value == "analysis":
                    self.mic.configure(text="MICRÓFONO CERRADO", fg="#9ef4d3")
                    if not self.job.is_set():
                        self.state["text"] = "Comparando detectores en tu equipo…"
                elif not self.job.is_set():
                    self.state["text"] = {"background": "Guarda silencio…", "playing": "Escucha a Serena…",
                                          "cue": CUES[STEPS[len(self.history)]]}[value]
                continue
            cancelled = self.job.is_set()
            self.job = None
            if cancelled:
                self.refresh("Cancelado. Pulsa F8 para repetir.")
            elif isinstance(value, TrialError):
                self.refresh(str(value))
            elif value is None:
                self.refresh("Revisa el modelo de Serena." if self.clip is None else
                             "Revisa el micrófono y las bocinas. Reintenta con F8.")
            elif self.clip is None:
                self.clip = value
                self.refresh()
            else:
                self.history.append(value)
                self.refresh()
        self.root.after(25, self.poll)

    def retry(self):
        if self.history and not self.job:
            self.history.pop()
            self.refresh()

    def copy_summary(self):
        if not self.job and len(self.history) == len(STEPS):
            self.root.clipboard_clear()
            self.root.clipboard_append(self.report(self.history))
            self.state["text"] = "Resumen copiado"

    def cancel(self):
        if self.job:
            self.job.set()
            self.stop["state"] = "disabled"
            self.state["text"] = "Cancelando…"

    def close(self):
        if self.job:
            self.job.set()
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Practica13(window)
    window.mainloop()
