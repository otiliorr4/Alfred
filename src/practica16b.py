"""Ventana de la práctica 16B. Conversación libre por voz en una sesión iniciada a mano."""
from collections import deque
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from alfred.model import ModelError
from alfred.text import visible
from alfred.voice import conversacion
from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.escucha import CloseError
from alfred.voice.sesion import TextoInvalido

INK, GREEN, PAPER = "#112e40", "#006451", "#eff4f5"
MINT, GOLD, RED = "#99efd3", "#ffdb86", "#963b34"
QUIET_DB, LOUD_DB = -70, -10  # Extremos de la barra de nivel.
STAGES = {
    "nombre": ("Di «Alfred»", "Llámalo y espera el saludo. F9 pregunta sin decir el nombre."),
    "pregunta": ("Pregunta ahora", "Habla con naturalidad y termina con un segundo de silencio."),
    "transcribiendo": ("Entendiendo tu pregunta…", "Small la transcribe en este equipo."),
    "pensando": ("Pensando…", "Tu pregunta está en pantalla. Esc cancela."),
    "hablando": ("Serena está hablando", "Espera a que termine. Esc la detiene."),
}
REJECTED = {
    "Alfredo": "Oí «Alfredo». Prueba con una «d» final más seca o pulsa F9.",
    "nombre dentro de una frase": "Oí el nombre dentro de una frase. Di solo «Alfred».",
    "voz dudosa": "Oí una voz, pero no distinguí el nombre. Repítelo o pulsa F9.",
}


class Practica16B:
    title = "Alfred   ·   Práctica 16B"
    header = "Alfred    /    16B    ·    Conversación libre"
    intro = ("La voz se procesa en este equipo. Lo que preguntes se envía a OpenAI como texto, tras tu "
             "permiso, y puede generar costes.")
    stages = STAGES

    def __init__(self, root, loader=conversacion.load):
        self.root, self.loader = root, loader
        self.engine = self.job = self.close_deadline = self.ticket = None
        self.closed = self.exiting = self.blocked = self.mic_pending = False
        self.waiting_name = False
        self.ask_now = Event()
        self.history = deque(maxlen=20)
        self.events = SimpleQueue()
        root.title(self.title)
        root.configure(bg=PAPER, padx=18, pady=14)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<KeyRelease-F8>", lambda _: self.start())
        root.bind("<KeyRelease-F9>", lambda _: self.ask_without_name())
        root.bind("<Escape>", lambda _: self.cancel())
        root.bind("<Unmap>", self.unmap)

        def label(parent, text, size, color=INK, bold=False):
            w = tk.Label(parent, text=text, font=("Segoe UI", size, "bold" if bold else "normal"),
                         bg=parent["bg"], fg=color, wraplength=620, anchor="w", justify="left")
            w.pack(fill="x", pady=2)
            return w

        def button(parent, text, command, color="white", ink=INK):
            w = tk.Button(parent, text=text, bg=color, fg=ink, cursor="hand2", relief="flat", padx=12,
                          pady=7, font=("Segoe UI", 10, "bold"), command=command)
            w.pack(side="left", padx=(0, 8))
            return w

        label(root, self.header, 16, GREEN, True)
        label(root, self.intro, 10)
        panel = tk.Frame(root, bg=INK, padx=15, pady=12)
        panel.pack(fill="x", pady=9)
        self.mic = label(panel, "●   MICRÓFONO CERRADO", 10, MINT, True)
        self.prompt = label(panel, "", 17, "white", True)
        self.hint = label(panel, "", 11, MINT)
        self.level_text = label(panel, "Nivel del micrófono", 10, MINT)
        self.level = ttk.Progressbar(panel, maximum=LOUD_DB - QUIET_DB)
        self.level.pack(fill="x")

        self.consent = tk.Frame(root, bg="white", padx=12, pady=10)
        self.question = label(self.consent, "", 11)
        choices = tk.Frame(self.consent, bg="white")
        choices.pack(fill="x", pady=(6, 0))
        self.deny = button(choices, "No", lambda: self.resolve(False), PAPER, RED)
        self.allow = button(choices, "Permitir en esta ventana", lambda: self.resolve(True), GREEN, "white")

        self.actions = tk.Frame(root, bg=PAPER)
        self.actions.pack(fill="x", pady=9)
        self.begin = button(self.actions, "Iniciar sesión   ·   F8", self.start, GREEN, "white")
        self.manual = button(self.actions, "Preguntar sin nombre   ·   F9", self.ask_without_name)
        self.stop = button(self.actions, "Terminar   ·   Esc", self.cancel, "white", RED)
        self.copy = button(self.actions, "Copiar resumen", self.copy_summary)
        self.status = label(root, "La conversación solo se ve aquí y se borra al cerrar. El resumen no incluye "
                                  "lo que se dijo.", 10)
        self.log = ScrolledText(root, width=78, height=13, wrap="word", font=("Segoe UI", 11), relief="flat",
                                bg="white", fg=INK, padx=10, pady=7, state="disabled", exportselection=False)
        self.log.pack(fill="both", expand=True)
        for key, color in (("Tú", INK), ("Alfred", GREEN), ("Aviso", RED), ("Tiempos", "#466274")):
            self.log.tag_configure(key, foreground=color, font=("Segoe UI", 10, "bold"), spacing1=5)
        self.start()
        root.after(30, self.poll)

    def controls(self):
        def state(widget, allowed):
            widget["state"] = "normal" if allowed else "disabled"

        self.begin["text"] = "Iniciar sesión   ·   F8" if self.engine else "Cargar modelos   ·   F8"
        state(self.begin, not self.job and not self.blocked)
        state(self.manual, self.waiting_name)
        state(self.stop, self.job and not self.job.is_set())
        state(self.copy, self.engine and not self.job and (self.history or self.engine.rejected))

    def append(self, role, text):
        self.log.configure(state="normal")
        self.log.insert("end", role + "\n", (role,))
        self.log.insert("end", visible(text) + "\n")
        self.log.configure(state="disabled")
        self.log.see("end")

    def show(self, prompt, hint=""):
        self.prompt["text"], self.hint["text"] = prompt, hint

    # Sesión

    def start(self):
        if self.closed or self.job or self.blocked:
            return
        token = self.job = Event()
        engine, loader, events, ask_now = self.engine, self.loader, self.events, self.ask_now
        self.close_deadline = None
        self.show("Abriendo la sesión…" if engine else "Preparando Small y Serena…",
                  "" if engine else "La carga no activa el micrófono ni contacta con OpenAI.")
        self.controls()

        def emit(key, value):
            events.put((token, key, value))

        def work():
            try:
                if engine is None:
                    emit("loaded", loader(token))
                else:
                    emit("done", engine.run(token, emit, ask_now))
            except CloseError:
                emit("unconfirmed", None)
            except CaptureCancelled:
                emit("cancelled", None)
            except (CaptureError, ModelError, TextoInvalido) as exc:
                emit("error", str(exc))
            except Exception:
                emit("error", "Revisa la entrada y salida de audio." if engine else
                     "Revisa los archivos locales de Small y Serena.")

        Thread(target=work, daemon=True).start()

    def ask_without_name(self):
        if self.waiting_name and self.job and not self.job.is_set():
            self.waiting_name = False
            self.ask_now.set()
            self.show("Espera el saludo…")
            self.controls()

    def cancel(self):
        if not self.job:
            return
        self.job.set()
        if self.engine is not None:
            self.engine.session.cancel()
        self.resolve(False)
        self.waiting_name = False
        if self.close_deadline is None:
            self.close_deadline = monotonic() + 2
        self.show("Terminando…")
        self.controls()

    def finish(self, prompt, hint=""):
        self.job = None
        self.waiting_name = self.mic_pending = False
        self.resolve(False)
        self.level["value"] = 0
        self.mic.configure(text="●   MICRÓFONO CERRADO", fg=MINT)
        self.show(prompt, hint)
        self.controls()

    def unconfirmed(self):
        self.job.set()
        self.blocked = True
        self.exiting = False
        self.finish("Cierra esta ventana", "Comprueba el indicador de micrófono de Windows.")
        self.mic.configure(text="●   CIERRE SIN CONFIRMAR", fg=GOLD)

    # Permiso en pantalla

    def ask(self, ticket):
        self.ticket = ticket
        self.question["text"] = visible(ticket.question.text)
        self.consent.pack(fill="x", pady=(0, 6), before=self.actions)
        self.show("Decide en pantalla", "No se envía nada hasta que lo permitas.")
        self.deny.focus_set()

    def resolve(self, allowed):
        ticket, self.ticket = self.ticket, None
        if ticket is None:
            return
        self.consent.pack_forget()
        self.root.focus_set()
        ticket.answer(allowed and self.job is not None and not self.job.is_set())
        self.show(*STAGES["pensando"])

    # Avisos del trabajador

    def handle(self, key, value):
        if key == "unconfirmed":
            self.unconfirmed()
        elif key == "opening":
            self.mic_pending = True
            self.mic.configure(text="●   ABRIENDO MICRÓFONO", fg=GOLD)
        elif key == "closed":
            self.mic_pending = self.waiting_name = False
            self.level["value"] = 0
            self.mic.configure(text="●   MICRÓFONO CERRADO", fg=MINT)
            self.controls()
        elif key in ("loaded", "done", "error", "cancelled"):
            cancelled = self.job.is_set() or key == "cancelled"
            if key == "loaded" and not cancelled:
                self.engine = value
                self.finish("Listo para empezar", "Pulsa F8 una vez y espera «Di Alfred».")
            elif cancelled:
                self.finish("Sesión terminada", "Pulsa F8 para volver a empezar.")
            elif key == "error":
                self.append("Aviso", value)
                self.finish("La sesión se detuvo", "Revisa el aviso. F8 vuelve a intentarlo.")
            else:
                self.finish("Sesión terminada", f"Motivo · {value}. F8 inicia otra.")
        elif not self.job.is_set():
            self.progress(key, value)

    def progress(self, key, value):
        if key == "device":
            self.level_text["text"] = "Nivel   ·   " + (value or "micrófono predeterminado de Windows")
        elif key == "level":
            level, heard = value
            self.level["value"] = min(max(level, QUIET_DB), LOUD_DB) - QUIET_DB
            self.mic.configure(text="●   MICRÓFONO ACTIVO" + ("   ·   TE OIGO" if heard else ""), fg=GOLD)
        elif key == "stage":
            self.show(*self.stages[value])
            self.waiting_name = value == "nombre"
            self.controls()
        elif key == "rejected":
            self.status["text"] = REJECTED.get(value, "Oí otra cosa y la descarté. Sigo esperando «Alfred».")
        elif key == "advice":
            self.append("Aviso", value)
        elif key == "question_text":
            self.append("Tú", value)
        elif key == "answer":
            self.append("Alfred", value)
        elif key == "question":
            self.ask(value)
        elif key == "notice" and value.kind != "estado":
            self.append("Aviso", value.text)
        elif key == "exchange":
            self.history.append(value)
            if value.total is not None:
                self.append("Tiempos", f"Respuesta en {value.total:.1f} s"
                            + (f" · solo en pantalla por {value.screen}" if value.screen else ""))

    def poll(self):
        if self.closed:
            return
        if self.ticket is not None and self.ticket.expired.is_set():
            self.resolve(False)
        while True:
            try:
                token, key, value = self.events.get_nowait()
            except Empty:
                break
            if token is self.job:
                self.handle(key, value)
        if self.job and self.job.is_set() and self.mic_pending and monotonic() >= self.close_deadline:
            self.unconfirmed()
        if self.exiting and (not self.job or monotonic() >= self.close_deadline):
            self.destroy()
            return
        self.root.after(30, self.poll)

    def copy_summary(self):
        if self.engine and not self.job and (self.history or self.engine.rejected):
            self.root.clipboard_clear()
            self.root.clipboard_append(self.summarize())
            self.status["text"] = "Resumen copiado"

    def summarize(self):
        return conversacion.summary(self.history, self.engine.rejected, self.engine.session.assistant.totals)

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
        if self.engine is not None and not self.job:
            self.engine.session.close()
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Practica16B(window)
    window.mainloop()
