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
from alfred.voice.llamada import Decision

INK, GREEN, PAPER = "#112e40", "#006451", "#eff4f5"
MINT, GOLD = "#99efd3", "#ffdb86"
GUIDE = ("1 de 3    «Alfred»   →   espera el saludo y la señal   →   «La hora»",
         "2 de 3    Di «Alfred llegó temprano» de corrido. Serena debe guardar silencio.",
         "3 de 3    «Alfred»   →   espera el saludo y la señal   →   «La fecha»")
# En el paso 2 basta con que Small reciba la frase y no la tome por una llamada.
NOT_A_CALL = tuple(d.value for d in (Decision.MENTION, Decision.OTHER, Decision.UNCLEAR))
EXPECTED = (("hora",), NOT_A_CALL, ("fecha",))
PREVIEW_MS = 15000
QUIET_DB, LOUD_DB = -70, -10  # Extremos de la barra de nivel.


class Practica16A:
    def __init__(self, root, loader=dialogo.load):
        self.root, self.loader = root, loader
        self.engine = self.job = self.close_deadline = None
        self.closed = self.exiting = self.blocked = self.mic_pending = False
        self.history = deque(maxlen=20)
        self.discarded = 0
        self.step = 0
        self.inspect = tk.BooleanVar(root, value=False)
        self.soft = tk.BooleanVar(root, value=False)
        self.erase_timer = None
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
        self.level_text = label(panel, "Nivel del micrófono", 10, MINT)
        self.level = ttk.Progressbar(panel, maximum=LOUD_DB - QUIET_DB)
        self.level.pack(fill="x")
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
        self.skip = button("Saltar paso", self.next_step)
        self.sensitivity = tk.Checkbutton(root, variable=self.soft, bg=PAPER, fg=INK,
                                          text="Voz suave · prueba para ambas escuchas",
                                          font=("Segoe UI", 10, "bold"))
        self.sensitivity.pack(anchor="w")
        self.opt_in = tk.Checkbutton(root, variable=self.inspect, bg=PAPER, fg=INK,
                                    text="Mostrar lo que oyó Small si falla · solo aquí, 15 s",
                                    command=self.clear_preview, font=("Segoe UI", 10))
        self.opt_in.pack(anchor="w")
        self.preview = label(root, "", 11, GREEN, True)
        self.status = label(root, "El resumen incluye categorías, tiempos y niveles. No guarda tus palabras.", 10)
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
        self.copy["state"] = "normal" if (self.history or self.discarded) and not self.job else "disabled"
        self.skip["state"] = "disabled" if self.job or self.blocked or self.step >= len(GUIDE) else "normal"
        self.opt_in["state"] = "disabled" if self.job else "normal"
        self.sensitivity["state"] = "disabled" if self.job else "normal"

    def clear_preview(self):
        if self.erase_timer is not None:
            self.root.after_cancel(self.erase_timer)
            self.erase_timer = None
        self.preview["text"] = ""

    def next_step(self):
        self.step = min(self.step + 1, len(GUIDE))
        self.guide["text"] = (GUIDE[self.step] if self.step < len(GUIDE) else
                              "Serie terminada. Copia el resumen o prueba otra frase con F8.")
        self.status["text"] = ("Pulsa F8 para el siguiente paso." if self.step < len(GUIDE)
                               else "El resumen conserva hasta 20 intentos.")
        self.controls()

    def start(self):
        if self.closed or self.job or self.blocked:
            return
        self.clear_preview()
        inspect = self.inspect.get()
        soft = self.soft.get()
        token = self.job = Event()
        engine, loader, events = self.engine, self.loader, self.events
        self.deadline = monotonic() + (60 if engine else 90)
        self.close_deadline = None
        self.bar["value"] = self.level["value"] = 0
        self.prompt["text"] = "Preparando la entrada…" if engine else "Preparando Small y Serena…"
        self.hint["text"] = "Espera la señal en pantalla."
        if engine:
            self.status["text"] = "Intento en curso. Puedes interrumpirlo con Esc."
        self.controls()

        def emit(key, value):
            events.put((token, key, value))

        def work():
            # La vista es efímera y nunca forma parte del resultado ni del resumen.
            excerpt = ""

            def preview(text):
                nonlocal excerpt
                if not token.is_set() and text.isprintable():
                    excerpt = text[:80] + ("…" if len(text) > 80 else "")

            try:
                if engine is None:
                    emit("loaded", loader(token))
                else:
                    options = {"preview": preview} if inspect else {}
                    if soft:
                        options["soft"] = True
                    result = engine.run(token, emit, **options)
                    emit("done", (result, excerpt if not token.is_set() else ""))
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

    def show_summary(self):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", dialogo.summary(self.history, self.discarded))
        self.output.configure(state="disabled")
        self.output.see("end")

    def discard(self):
        """Cuenta una vez cada intento sin resultado. La carga de modelos no es un intento."""
        if self.engine is not None:
            self.discarded += 1
            self.show_summary()

    def show_result(self, turn, excerpt):
        self.history.append(turn)
        if excerpt and self.inspect.get():
            phase = "Nombre" if turn.greeting is None else "Pregunta"
            self.preview["text"] = f"{phase} · Small transcribió «{excerpt}»"
            self.erase_timer = self.root.after(PREVIEW_MS, self.clear_preview)
        missed = turn.call if turn.greeting is None else turn.question
        if missed in ("sin actividad", "solo sonidos breves", "frase incompleta"):
            self.prompt["text"] = {"sin actividad": "No te oí", "solo sonidos breves": "Solo oí un golpe",
                                   "frase incompleta": "No oí el final de la frase"}[missed]
            self.hint["text"] = "Small no recibió esta toma."
        elif turn.greeting is None:
            self.prompt["text"] = "No reconocí «Alfred»"
            self.hint["text"] = "No se abrió la pregunta   ·   " + turn.call
        elif turn.question in ("hora", "fecha"):
            self.prompt["text"] = "Respuesta de " + turn.question
            self.hint["text"] = "Comprueba lo que escuchaste con el reloj del equipo."
        else:
            self.prompt["text"] = "No se consultó el reloj"
            self.hint["text"] = "Pregunta   ·   " + turn.question
        if turn.advice:
            self.hint["text"] += "\n" + turn.advice
        self.show_summary()
        if self.step < len(GUIDE):
            if missed in EXPECTED[self.step]:
                if self.step == 1:
                    self.prompt["text"] = "Bien, no era una llamada"
                    self.hint["text"] = "Serena no saludó   ·   " + turn.call
                self.next_step()
            else:
                self.status["text"] = "F8 repite este paso. Para continuar sin repetirlo, pulsa «Saltar paso»."
        else:
            self.status["text"] = "Copia el resumen antes de cerrar."

    def unconfirmed(self):
        self.job.set()
        self.job = None
        self.discard()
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
            self.level["value"] = 0
            self.mic.configure(text="●   MICRÓFONO CERRADO", fg=MINT)
            self.prompt["text"] = "Procesando en la laptop…"
            self.hint["text"] = "Espera a que termine."
        elif key in ("loaded", "done", "error", "cancelled"):
            cancelled = self.job.is_set() or key == "cancelled"
            self.job = None
            if cancelled or key == "error":
                self.discard()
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
                self.show_result(*value)
            self.controls()
        elif not self.job.is_set():
            if key == "device":
                self.level_text["text"] = "Nivel   ·   " + (value or "micrófono predeterminado de Windows")
            elif key == "level":
                level, heard = value
                self.level["value"] = min(max(level, QUIET_DB), LOUD_DB) - QUIET_DB
                self.mic["text"] = "●   MICRÓFONO ACTIVO" + ("   ·   TE OIGO" if heard else "")
            elif key == "listening":
                phase, seconds = value
                if phase == "Di el nombre ahora":
                    phase = "Di «Alfred llegó temprano» ahora" if self.step == 1 else "Di «Alfred» ahora"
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
        if (self.history or self.discarded) and not self.job:
            self.root.clipboard_clear()
            self.root.clipboard_append(dialogo.summary(self.history, self.discarded))
            self.status["text"] = "Resumen copiado"

    def cancel(self):
        self.clear_preview()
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
        self.clear_preview()
        self.closed = True
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Practica16A(window)
    window.mainloop()
