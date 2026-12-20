"""Un minuto de escucha local iniciada a mano. Solo respuestas visuales."""
from math import ceil
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from alfred.voice.capture import CaptureCancelled, CaptureError
from alfred.voice.ensayo import load_small
from alfred.voice.escucha import CloseError
from alfred.voice.llamada import Decision
from alfred.voice.manos_libres import DURATION, GUIDE, instruction, run, summary

BG, NAVY, GREEN, MUTED = "#eff4f5", "#102d40", "#00654e", "#455f70"
GOLD, MINT = "#ffdb86", "#94ebca"
INTRO = (
    "Pulsa F8 una sola vez y sigue las indicaciones durante un minuto.\n\n"
    "Habla solo cuando aparezca AHORA. Di cada frase una vez. Habrá dos llamadas muy seguidas. "
    "No esperes a que aparezca la primera detección para hacer la segunda.\n\n"
    "La señal es visual. No se abren programas, no hay chat y no se guardan grabaciones. "
    "Evita conversaciones privadas durante la prueba."
)


class Practica15:
    def __init__(self, root, loader=load_small, session=run):
        self.root, self.loader, self.session = root, loader, session
        self.events = SimpleQueue()
        self.job = self.engine = self.report = None
        self.closed = self.blocked = False
        self.input_pending = self.exit_requested = False
        self.close_deadline = None
        root.title("Alfred   ·   Práctica 15")
        root.configure(bg=BG, padx=18, pady=15)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<F8>", lambda _: self.start())
        root.bind("<Escape>", lambda _: self.cancel())
        root.bind("<Unmap>", self.unmap)

        def label(parent, text, color, size, bold=False, **options):
            w = tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w", justify="left",
                         font=("Segoe UI", size, "bold" if bold else "normal"), **options)
            w.pack(fill="x", pady=2)
            return w

        def button(text, action, primary=False):
            w = tk.Button(actions, text=text, command=action, bg=GREEN if primary else "white",
                          fg="white" if primary else NAVY, relief="flat", bd=0, cursor="hand2",
                          font=("Segoe UI", 10, "bold"), padx=12, pady=8)
            w.pack(side="left", padx=(0, 8))
            return w

        label(root, "Alfred    /    15    ·    Un minuto manos libres", GREEN, 16, True)
        label(root, "Small local    ·    Un solo inicio    ·    Esc o minimizar para cancelar", MUTED, 10)
        panel = tk.Frame(root, bg=NAVY, padx=16, pady=12)
        panel.pack(fill="x", pady=9)
        self.mic = label(panel, "●   MICRÓFONO CERRADO", MINT, 10, True)
        self.prompt = label(panel, "Cargando Small…", "white", 17, True, wraplength=560)
        self.hint = label(panel, "La carga no activa el micrófono.", MINT, 11)
        self.bar = ttk.Progressbar(panel, maximum=DURATION)
        self.bar.pack(fill="x", pady=(7, 2))
        actions = tk.Frame(root, bg=BG)
        actions.pack(fill="x", pady=3)
        self.listen = button("Iniciar 60 s  ·  F8", self.start, True)
        self.stop = button("Cancelar  ·  Esc", self.cancel)
        self.copy = button("Copiar resumen", self.copy_summary)
        self.feedback = label(root, "El indicador de detección aparecerá aquí.", GREEN, 11, True)
        self.output = ScrolledText(root, font=("Segoe UI", 10), width=72, height=11, wrap="word",
                                   fg=NAVY, bg="white", relief="flat", padx=10, pady=8, exportselection=False)
        self.output.pack(fill="both", expand=True, pady=4)
        self.display(INTRO)
        self.begin(loading=True)
        root.after(30, self.poll)

    def display(self, text):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", text)
        self.output.configure(state="disabled")
        self.output.yview_moveto(0)

    def controls(self):
        self.listen.configure(text="Cargar Small" if self.engine is None else "Iniciar 60 s  ·  F8",
                              state="disabled" if self.job or self.blocked else "normal")
        self.stop.configure(state="normal" if self.job and not self.job.is_set() else "disabled")
        self.copy.configure(state="normal" if self.report and not self.job else "disabled")

    def start(self):
        if self.job or self.closed or self.blocked:
            return
        self.report = None
        self.bar["value"] = 0
        self.detected = 0
        self.display(INTRO)
        if self.engine is not None:
            self.mic.configure(text="●   ABRIENDO MICRÓFONO", fg=GOLD)
            self.prompt["text"] = "Guarda silencio"
            self.hint["text"] = "Preparando la entrada…"
            self.feedback["text"] = "Esperando la primera llamada"
        else:
            self.prompt["text"] = "Cargando Small…"
        self.begin(loading=self.engine is None)

    def begin(self, loading):
        token = self.job = Event()
        self.input_pending = not loading
        self.close_deadline = None
        self.deadline = monotonic() + (90 if loading else DURATION + 15)
        self.controls()
        events, loader, session, engine = self.events, self.loader, self.session, self.engine

        def emit(key, value):
            events.put((token, key, value))

        def work():
            try:
                value = loader() if loading else session(engine, token, emit)
            except CaptureCancelled:
                emit("end", None)
            except CloseError:
                emit("unconfirmed", None)
            except CaptureError as exc:
                emit("error", str(exc))
            except Exception:
                emit("error", "Revisa el modelo Small." if loading else
                     "No se completó la sesión. Revisa la entrada de audio y Small.")
            else:
                emit("loaded" if loading else "end", value)

        Thread(target=work, daemon=True).start()

    def progress(self, seconds, busy):
        self.bar["value"] = seconds
        self.mic.configure(text=f"●   MICRÓFONO ACTIVO     ·     {ceil(DURATION-seconds):02d} s restantes", fg=GOLD)
        current = instruction(seconds)
        self.prompt["text"] = current if current == "Guarda silencio" or seconds >= GUIDE[-1].end else "AHORA   ·   " + current
        following = next((c for c in GUIDE if c.start > seconds), None)
        hint = f"Siguiente señal en {ceil(following.start-seconds)} s" if following else "Último tramo"
        if 29 <= seconds < 33:
            hint += "   ·   Vienen dos llamadas seguidas"
        self.hint["text"] = hint + ("   ·   Analizando" if busy else "")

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
            if token is not self.job:
                continue
            if key == "unconfirmed":
                self.unconfirmed()
            elif key == "closed":
                self.input_pending = False
                self.mic.configure(text="●   MICRÓFONO CERRADO", fg=MINT)
                if token.is_set():
                    self.prompt["text"] = "Descartando el resultado…"
                    continue
                self.prompt["text"] = "Terminando el análisis…"
                self.hint["text"] = "Ya puedes hablar con normalidad."
            elif key in ("progress", "result"):
                if token.is_set():
                    continue
                if key == "progress":
                    self.progress(*value)
                elif value.decision is Decision.CALL:
                    self.detected += 1
                    self.feedback["text"] = f"●   Alfred detectado    ·    {self.detected} en total    ·    espera {value.latency:.2f} s"
            else:
                self.job = None
                self.input_pending = False
                self.mic.configure(text="●   MICRÓFONO CERRADO", fg=MINT)
                self.hint["text"] = "Pulsa F8 para iniciar una sesión de 60 s."
                if token.is_set():
                    self.prompt["text"] = "Sesión cancelada"
                    self.feedback["text"] = "Se descartaron los resultados."
                elif key == "error":
                    self.prompt["text"] = value
                    self.feedback["text"] = "La prueba no cuenta. Puedes volver a intentarlo."
                elif key == "loaded":
                    self.engine = value
                    self.prompt["text"] = "Listo para empezar"
                else:
                    self.report = value
                    self.bar["value"] = DURATION
                    self.prompt["text"] = "Minuto completado"
                    self.hint["text"] = "Copia el resumen antes de cerrar o iniciar otra sesión."
                    self.feedback["text"] = "Resultados estimados según el horario de las indicaciones"
                    self.display(summary(value))
                if self.engine is None:
                    self.hint["text"] = "Pulsa F8 para volver a cargar Small."
                self.controls()
        if self.input_pending and self.close_deadline is not None and monotonic() >= self.close_deadline:
            self.unconfirmed()
        if self.exit_requested and not self.input_pending:
            self.close()
            return
        self.root.after(30, self.poll)

    def unconfirmed(self):
        self.job.set()
        self.job = None
        self.blocked = True
        self.input_pending = self.exit_requested = False
        self.mic.configure(text="●   CIERRE DEL MICRÓFONO SIN CONFIRMAR", fg=GOLD)
        self.prompt["text"] = "Cierra esta ventana"
        self.hint["text"] = "Comprueba el indicador de micrófono de Windows."
        self.feedback["text"] = "Se canceló la prueba. El reinicio queda bloqueado."
        self.controls()

    def copy_summary(self):
        if self.report and not self.job:
            self.root.clipboard_clear()
            self.root.clipboard_append(summary(self.report))
            self.feedback["text"] = "Resumen copiado"

    def cancel(self):
        if self.job:
            self.job.set()
            if self.input_pending and self.close_deadline is None:
                self.close_deadline = monotonic() + 2
                self.mic.configure(text="●   CERRANDO MICRÓFONO", fg=GOLD)
            self.prompt["text"] = "Cancelando…"
            self.hint["text"] = "No se aceptarán nuevas detecciones."
            self.controls()

    def unmap(self, event):
        if event.widget is self.root and self.engine is not None:
            self.cancel()

    def close(self):
        if self.closed:
            return
        self.cancel()
        if self.input_pending:
            self.exit_requested = True
            return
        self.closed = True
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Practica15(window)
    window.mainloop()
