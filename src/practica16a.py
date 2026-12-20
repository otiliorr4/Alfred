"""Ventana independiente para una llamada y una pregunta local por F8."""
from collections import deque
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from alfred.voice import dialogo
from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.escucha import CloseError, SINGLE_SECONDS

INK, GREEN, PAPER = "#112e40", "#006451", "#eff4f5"
MINT, GOLD = "#99efd3", "#ffdb86"
GUIDE = ("1    Di «Alfred». Después del saludo, espera «Pregunta ahora» y di «¿Qué hora es?»",
         "2    Di «Alfredo». Comprueba que Serena guarde silencio.",
         "3    Di «Alfred». Espera «Pregunta ahora» y di «Dime la fecha».")


class Practica16A:
    def __init__(self, root, loader=dialogo.load):
        self.root, self.loader = root, loader
        self.engine = self.job = self.close_deadline = None
        self.closed = self.exiting = self.blocked = self.mic_pending = False
        self.history = deque(maxlen=20)
        self.events = SimpleQueue()
        root.title("Alfred   ·   Práctica 16A")
        root.configure(bg=PAPER, padx=18, pady=14)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<KeyRelease-F8>", lambda _: self.start())
        root.bind("<Escape>", lambda _: self.cancel())
        root.bind("<Unmap>", self.unmap)

        def label(parent, text, size, color=INK, bold=False):
            w = tk.Label(parent, text=text, font=("Segoe UI", size, "bold" if bold else "normal"),
                         bg=parent["bg"], fg=color, wraplength=590, anchor="w", justify="left")
            w.pack(fill="x", pady=2)
            return w

        label(root, "Alfred    /    16A    ·    Primera conversación", 16, GREEN, True)
        label(root, "Small + Serena    ·    Local    ·    F8 por intento    ·    Esc o minimizar para cancelar", 10)
        panel = tk.Frame(root, bg=INK, padx=15, pady=12)
        panel.pack(fill="x", pady=9)
        self.mic = label(panel, "●   MICRÓFONO CERRADO", 10, MINT, True)
        self.prompt = label(panel, "Preparando Small y Serena…", 17, "white", True)
        self.hint = label(panel, "La carga no activa el micrófono ni las bocinas.", 11, MINT)
        self.bar = ttk.Progressbar(panel, maximum=SINGLE_SECONDS)
        self.bar.pack(fill="x", pady=(6, 0))
        self.guide = label(root, GUIDE[0], 11, GREEN, True)
        label(root, "Cada intento permite dos escuchas de hasta 8 s y respuestas en voz alta. "
                    "Espera la indicación antes de hablar. Solo se consulta el reloj de Windows.", 10)
        actions = tk.Frame(root, bg=PAPER)
        actions.pack(fill="x", pady=9)

        def button(text, command, first=False):
            w = tk.Button(actions, text=text, bg=GREEN if first else "white", fg="white" if first else INK,
                          cursor="hand2", relief="flat", padx=12, pady=7, font=("Segoe UI", 10, "bold"),
                          command=command)
            w.pack(side="left", padx=(0, 8))
            return w

        self.begin = button("Iniciar   ·   F8", self.start, True)
        self.stop = button("Cancelar   ·   Esc", self.cancel)
        self.copy = button("Copiar resumen", self.copy_summary)
        self.status = label(root, "El resumen incluye categorías y tiempos. No guarda tus palabras.", 10)
        self.output = ScrolledText(root, width=76, height=7, wrap="word", font=("Segoe UI", 10),
                                   relief="flat", bg="white", fg=INK, padx=10, pady=7,
                                   state="disabled", exportselection=False)
        self.output.pack(fill="both", expand=True)
        self.start()
        root.after(30, self.poll)

    def controls(self):
        self.begin.configure(text="Iniciar   ·   F8" if self.engine else "Cargar modelos",
                             state="disabled" if self.job or self.blocked else "normal")
        self.stop["state"] = "normal" if self.job and not self.job.is_set() else "disabled"
        self.copy["state"] = "normal" if self.history and not self.job else "disabled"

    def start(self):
        if self.closed or self.job or self.blocked:
            return
        token = self.job = Event()
        engine, loader, events = self.engine, self.loader, self.events
        self.deadline = monotonic() + (60 if engine else 90)
        self.close_deadline = None
        self.bar["value"] = 0
        self.prompt["text"] = "Preparando la entrada…" if engine else "Preparando Small y Serena…"
        self.hint["text"] = "Espera la señal en pantalla."
        if engine:
            self.status["text"] = "Intento en curso. Puedes interrumpirlo con Esc."
        self.controls()

        def emit(key, value):
            events.put((token, key, value))

        def work():
            try:
                if engine is None:
                    emit("loaded", loader(token))
                else:
                    emit("done", engine.run(token, emit))
            except CloseError:
                emit("unconfirmed", None)
            except CaptureCancelled:
                emit("cancelled", None)
            except CaptureError as exc:
                emit("error", str(exc))
            except Exception:
                emit("error", "Revisa la entrada y salida de audio." if engine else
                     "Revisa los archivos locales de Small y Serena.")

        Thread(target=work, daemon=True).start()

    def show_result(self, turn):
        self.history.append(turn)
        self.prompt["text"] = "Fin del intento"
        self.hint["text"] = ("Sin saludo   ·   " + turn.call if turn.greeting is None else
                             "Resultado de la pregunta   ·   " + turn.question)
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", dialogo.summary(self.history))
        self.output.configure(state="disabled")
        self.output.see("end")
        n = len(self.history)
        self.guide["text"] = GUIDE[n] if n < len(GUIDE) else "Serie terminada. Copia el resumen o prueba otra frase con F8."
        self.status["text"] = "Pulsa F8 para el siguiente intento." if n < 3 else "El resumen conserva hasta 20 intentos."

    def unconfirmed(self):
        self.job.set()
        self.job = None
        self.blocked = True
        self.exiting = self.mic_pending = False
        self.mic.configure(text="●   CIERRE SIN CONFIRMAR", fg=GOLD)
        self.prompt["text"] = "Cierra esta ventana"
        self.hint["text"] = "Comprueba el indicador de micrófono de Windows."
        self.controls()

    def handle(self, key, value):
        if key == "unconfirmed":
            self.unconfirmed()
        elif key == "opening":
            self.mic_pending = True
            self.bar["value"] = 0
            self.mic.configure(text="●   ABRIENDO MICRÓFONO", fg=GOLD)
            self.prompt["text"] = "Espera la señal…"
        elif key == "closed":
            self.mic_pending = False
            self.mic.configure(text="●   MICRÓFONO CERRADO", fg=MINT)
            self.prompt["text"] = "Procesando en la laptop…"
            self.hint["text"] = "Espera a que termine."
        elif key in ("loaded", "done", "error", "cancelled"):
            cancelled = self.job.is_set() or key == "cancelled"
            self.job = None
            if cancelled:
                self.prompt["text"] = "Intento cancelado"
                self.status["text"] = "Se conservan solo los intentos anteriores."
                self.hint["text"] = "Se descartó el intento. Pulsa F8 para repetir."
            elif key == "error":
                self.prompt["text"] = value
                self.status["text"] = "No se añadió un resultado."
                self.hint["text"] = "Intento descartado. Pulsa F8 para repetir."
            elif key == "loaded":
                self.engine = value
                self.prompt["text"] = "Listo para empezar"
                self.hint["text"] = "Lee la indicación y pulsa F8 una vez."
            else:
                self.show_result(value)
            self.controls()
        elif not self.job.is_set():
            if key == "listening":
                phase, seconds = value
                self.mic.configure(text="●   MICRÓFONO ACTIVO", fg=GOLD)
                self.bar["value"] = seconds
                self.prompt["text"] = phase
                self.hint["text"] = "Habla una sola vez y deja una pausa." if phase != "Guarda silencio" else "Midiendo el fondo…"
            elif key == "speaking":
                self.prompt["text"] = value
                self.hint["text"] = "Serena está hablando. Espera a que termine."
            elif key == "pause":
                self.prompt["text"] = "Preparando la pregunta…"
            elif key == "preparing":
                self.prompt["text"] = "Preparando la respuesta…"

    def poll(self):
        if self.closed:
            return
        if self.job and not self.job.is_set() and monotonic() >= self.deadline:
            self.cancel()
        while True:
            try:
                token, key, value = self.events.get_nowait()
            except Empty:
                break
            if token is self.job:
                self.handle(key, value)
        if self.job and self.job.is_set():
            self.prompt["text"] = "Cancelando…"
            if self.mic_pending:
                self.mic.configure(text="●   CERRANDO MICRÓFONO", fg=GOLD)
                if monotonic() >= self.close_deadline:
                    self.unconfirmed()
        if self.exiting and (not self.job or monotonic() >= self.close_deadline):
            self.destroy()
            return
        self.root.after(30, self.poll)

    def copy_summary(self):
        if self.history and not self.job:
            self.root.clipboard_clear()
            self.root.clipboard_append(dialogo.summary(self.history))
            self.status["text"] = "Resumen copiado"

    def cancel(self):
        if self.job:
            self.job.set()
            if self.close_deadline is None:
                self.close_deadline = monotonic() + 2
            self.hint["text"] = "Descartando el intento…"
            self.controls()

    def unmap(self, event):
        if event.widget is self.root and self.engine is not None:
            self.cancel()

    def close(self):
        if self.closed:
            return
        if self.job and self.engine is not None:
            self.exiting = True
            self.cancel()
        else:
            self.destroy()

    def destroy(self):
        self.closed = True
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Practica16A(window)
    window.mainloop()
