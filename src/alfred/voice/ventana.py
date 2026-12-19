"""Ventana de Alfred. Solo el hilo principal modifica Tk y autoriza turnos."""
import logging
import tkinter as tk
from tkinter import ttk
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic

from alfred.config import data_folder
from alfred.voice import glosario
from alfred.voice.modelo import whisper
from alfred.voice.lectura import DEMO, chat, fragmentos, local
from alfred.voice.serena import Serena
from alfred.interface import ALWAYS
from alfred.assistant import memory_request
from alfred.logging_config import origin
from alfred.model import ModelError
from alfred.text import visible
from alfred.voice.atajos import match
from alfred.voice.capture import FPS, REFERENCE, SECONDS, CaptureCancelled, CaptureError
from alfred.voice.final_frase import CALIBRATION, DICTATION_SILENCE
from alfred.voice.reconocer import load, take
from alfred.voice.sesion import Sesion, TextoInvalido, local_label, validated

logger = logging.getLogger(__name__)

BG, PAPER, INK, MUTED = "#eff4f5", "#ffffff", "#142b3c", "#466274"
GREEN, NAVY, MINT, GOLD, RED = "#006550", "#10253b", "#72ebc5", "#ffd283", "#963b34"


def label(parent, value, color=INK, size=11, bold=False, **kwargs):
    return tk.Label(parent, text=value, fg=color, bg=parent["bg"], anchor="w", justify="left",
                    font=("Segoe UI", size, "bold" if bold else "normal"), **kwargs)


def button(parent, value, func, background=PAPER, color=GREEN):
    return tk.Button(parent, text=value, command=func, relief="flat", bd=0,
                     bg=background, fg=color, activebackground="#215673", activeforeground=PAPER,
                     disabledforeground="#81939c" if background == PAPER else "#bdd4d3",
                     font=("Segoe UI", 10, "bold"), padx=14, pady=8, cursor="hand2")


def load_engine(model):
    folder, files, _ = whisper(model)
    return load(folder, files)


class Conversacion:
    section = "VOZ LOCAL"

    def __init__(self, root, session=None, loader=load_engine, record=take, voz=None,
                 *, model="small", glossary_path=None):
        self.root, self.session, self.record = root, session or Sesion(), record
        self.model = model
        self.glossary_path = glossary_path if model == "small" else None
        self.hotwords = glosario.DEFAULT if model == "small" else ""
        self.invalid_glossary = False
        if self.glossary_path is not None:
            try:
                self.hotwords = glosario.read(self.glossary_path)
            except (ValueError, OSError):
                self.invalid_glossary = True
                self.hotwords = ""
        self.voz = voz if voz is not None else Serena()
        self.pregunta = ""
        self.ultimo = fragmentos(DEMO)
        self.rechazado = False
        self.events = SimpleQueue()
        self.token = self.engine = self.prompt = self.ticket = None
        self.slow_loader = None
        self.mode, self.closing = "", False
        root.title("Alfred   ·   Serena")
        root.bind("<F9>", lambda event: self.escuchar())
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda event: self.cancel())
        root.bind("<F8>", lambda event: self.listen())

        page = tk.Frame(root, bg=BG, padx=18, pady=14)
        page.pack(fill="both", expand=True)
        head = tk.Frame(page, bg=BG)
        head.pack(fill="x", pady=(0, 9))
        label(head, "Alfred", INK, 19, True).pack(side="left")
        label(head, f"{self.section}  ·  {model.upper()}", GREEN, 10, True).pack(side="left", padx=10)
        self.reset = button(head, "Nueva sesión", self.restart)
        self.reset.pack(side="right")
        self.glossary = button(head, "Glosario", self.edit_glossary)
        if self.glossary_path is not None:
            self.glossary.pack(side="right", padx=8)

        panel = tk.Frame(page, bg=NAVY, padx=16, pady=10)
        panel.pack(fill="x")
        self.mic = label(panel, "●  MICRÓFONO CERRADO", MINT, 9, True)
        self.mic.pack(fill="x")
        self.state = label(panel, "Preparando Whisper…", PAPER, 13, True)
        self.state.pack(fill="x")
        self.progress = ttk.Progressbar(panel, maximum=SECONDS)
        self.progress.pack(fill="x", pady=(5, 0))

        row = tk.Frame(page, bg=BG)
        row.pack(fill="x", pady=(9, 6))
        self.rec = button(row, "Grabar   ·   F8", self.listen, GREEN, PAPER)
        self.rec.pack(side="left")
        self.stop = button(row, "Cancelar   ·   Esc", self.cancel, PAPER, RED)
        self.stop.pack(side="left", padx=8)
        self.fixed = tk.BooleanVar(root, False)
        self.fixed_option = tk.Checkbutton(
            row, text=f"Grabación fija · {SECONDS} s", variable=self.fixed, cursor="hand2",
            command=self.mode_notice,
            bg=BG, fg=NAVY, activebackground=BG, activeforeground=GREEN, selectcolor=PAPER,
            font=("Segoe UI", 10), bd=0, highlightthickness=0)
        self.fixed_option.pack(side="right")
        row = tk.Frame(page, bg=BG)
        row.pack(fill="x")
        label(row, "Revisa o escribe tu mensaje", INK, 11, True).pack(side="left")
        self.times = label(row, "", MUTED, 9)
        self.times.pack(side="right")
        self.draft = tk.Text(page, height=2, width=59, pady=7, padx=10, relief="flat", bg=PAPER,
                             fg=INK, font=("Segoe UI", 12), wrap="word", undo=False, exportselection=False)
        self.draft.pack(fill="x", pady=5)
        self.draft.bind("<<Modified>>", self.edited)
        self.draft.bind("<Return>", lambda event: "break")
        self.draft.bind("<KP_Enter>", lambda event: "break")

        routes = tk.Frame(page, bg=BG)
        routes.pack(fill="x")
        self.local = button(routes, "Consulta local", lambda: self.send("local"), GREEN, PAPER)
        self.local.pack(side="left", fill="x", expand=True)
        self.chat = button(routes, "Enviar a OpenAI", lambda: self.send("chat"), NAVY, PAPER)
        self.chat.pack(side="left", padx=(8, 0))
        self.clear = button(routes, "Borrar", lambda: self.set_draft(""))
        self.clear.pack(side="right", padx=(8, 0))
        self.hint = label(page, "", MUTED, 10, height=2)
        self.hint.pack(fill="x", pady=(2, 4))
        box = tk.Frame(page, bg=PAPER, padx=10, pady=7)
        box.pack(fill="both", expand=True)
        self.log = tk.Text(box, width=55, height=9, relief="flat", wrap="word", bg=PAPER,
                           fg=INK, font=("Segoe UI", 11), state="disabled", exportselection=False)
        scrollbar = ttk.Scrollbar(box, command=self.log.yview)
        scrollbar.pack(side="right", fill="y")
        self.log.configure(yscrollcommand=scrollbar.set)
        self.log.pack(fill="both", expand=True)
        for key, color in (("Tú", MUTED), ("Local", GREEN), ("Alfred", NAVY), ("Aviso", RED)):
            self.log.tag_configure(key, foreground=color, font=("Segoe UI", 10, "bold"), spacing1=5)
        self.auto = tk.BooleanVar(root, False)
        panel = tk.Frame(page, bg=BG)
        panel.pack(fill="x", pady=(9, 0))
        label(panel, "Serena", GREEN, 11, True).pack(side="left", padx=(0, 12))
        self.leer = button(panel, "", self.escuchar, NAVY, PAPER)
        self.leer.pack(side="left")
        self.opcion = tk.Checkbutton(
            panel, text="Leer hora, estado y disco", variable=self.auto, cursor="hand2",
            bg=BG, fg=NAVY, activebackground=BG, activeforeground=GREEN, selectcolor=PAPER,
            font=("Segoe UI", 10), bd=0, highlightthickness=0)
        self.opcion.pack(side="right")
        self.footer = label(page, "Voz local   ·   El chat se lee solo a petición   ·   Enviar a OpenAI puede generar costes", MUTED, 9)
        self.footer.pack(fill="x", pady=(7, 0))
        self.welcome()
        if self.invalid_glossary:
            self.append("Aviso", "Glosario vacío o ilegible. Dictado sin pistas. Revisa «Sin glosario».")
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), min(root.winfo_reqheight(), int(root.winfo_screenheight()*.8)))
        self.hint.configure(wraplength=self.draft.winfo_reqwidth()-10)
        self.begin("load", lambda token, emit: loader(model))
        root.after(40, self.poll)

    def edit_glossary(self):
        if self.glossary_path is None or self.token or self.closing:
            return
        dialog = tk.Toplevel(self.root, bg=BG, padx=16, pady=14)
        dialog.title("Alfred   ·   Glosario de Small")
        dialog.transient(self.root)
        label(dialog, "Vocabulario del dictado", GREEN, 14, True).pack(fill="x")
        if self.invalid_glossary:
            label(dialog, "El archivo está vacío o no se pudo leer. Guardar lo reemplazará.\n"
                  "Pulsa Cancelar para conservarlo.", RED, 10, True).pack(fill="x")
        label(dialog, "Separa términos con comas o saltos de línea. Vacío desactiva las pistas.\n"
              "Se guarda en texto local para todas las sesiones. Evita datos privados.", MUTED, 10).pack(fill="x")
        editor = tk.Text(dialog, width=55, height=5, wrap="word", font=("Segoe UI", 11),
                         exportselection=False, undo=False)
        editor.pack(fill="x", pady=8)
        editor.insert("1.0", self.hotwords)
        status = label(dialog, "Máximo 24 términos y 240 caracteres.", MUTED, 10, wraplength=455)
        status.pack(fill="x")

        def reset():
            editor.delete("1.0", "end")
            editor.insert("1.0", glosario.DEFAULT)

        def apply():
            try:
                self.hotwords = glosario.save(self.glossary_path, editor.get("1.0", "end-1c"))
            except ValueError as exc:
                status.configure(text=str(exc), fg=RED)
                return
            except OSError:
                status.configure(text="No pude guardar. Se conservan los ajustes anteriores.", fg=RED)
                return
            self.invalid_glossary = False
            dialog.destroy()
            self.controls()

        row = tk.Frame(dialog, bg=BG)
        row.pack(fill="x", pady=(8, 0))
        button(row, "Predeterminado", reset).pack(side="left")
        button(row, "Guardar", apply, GREEN, PAPER).pack(side="right")
        button(row, "Cancelar", dialog.destroy).pack(side="right", padx=6)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.grab_set()
        editor.focus_set()

    def welcome(self):
        self.append("Local", f"F8 espera {DICTATION_SILENCE:g} s de pausa para cerrar. Si necesitas pausas "
                    f"más largas, marca «Grabación fija». El máximo es de {SECONDS} s en ambos modos.")
        self.append("Local", "Prueba la voz con F9. Marca «Leer hora, estado y disco» para escuchar esas "
                    "respuestas al hacer una consulta local. Con Esc puedes detener la voz.")
        self.append("Local", "El micrófono solo se abre al grabar. Sesión temporal sin recuerdos del perfil. "
                    "Solo «Enviar a OpenAI» comparte texto y contexto con el proveedor.")

    def append(self, role, text):
        self.log.configure(state="normal")
        self.log.insert("end", role + "\n", (role,))
        self.log.insert("end", visible(text) + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_draft(self, value):
        self.draft.configure(state="normal")
        self.draft.delete("1.0", "end")
        self.draft.insert("1.0", value)
        self.draft.edit_modified(False)
        self.controls()

    def text(self):
        return self.draft.get("1.0", "end-1c")

    def edited(self, event):
        if self.draft.edit_modified():
            self.draft.edit_modified(False)
            self.controls()

    def controls(self):
        busy = self.token is not None or self.closing
        value = self.text()
        try:
            clean = validated(value)
            shortcut = local_label(clean)
            hint = ("Solo en la laptop. Esta petición queda fuera del contexto de OpenAI." if shortcut else
                    "Sin atajo local. Enviar comparte el texto y contexto con OpenAI y puede consumir saldo.")
            if memory_request(clean):
                hint = "Recuerdo temporal. Tú decides si se comparte en futuras consultas del chat."
        except TextoInvalido as exc:
            clean, shortcut = "", None
            hint = str(exc) if value.strip() else "Puedes corregir la transcripción. Grabar otra vez sustituye el borrador."
        self.hint.configure(text=hint)
        self.local.configure(text=shortcut + "   ·   Local" if shortcut else "Sin atajo local")
        self.draft.configure(state="disabled" if busy else "normal")
        for control, allow in ((self.reset, not busy), (self.clear, value and not busy),
                               (self.local, not busy and shortcut), (self.chat, not busy and clean and not shortcut),
                               (self.rec, not busy and self.engine is not None),
                               (self.stop, busy and self.mode != "load" and self.token and not self.token.is_set())):
            control.configure(state="normal" if allow else "disabled")

        libre = not busy
        self.glossary.configure(text="Glosario" if self.hotwords else "Sin glosario",
                                state="normal" if libre else "disabled")
        leyenda = "Escuchar   ·   F9" if self.ultimo else "Solo en pantalla"
        if self.ultimo == (DEMO,):
            leyenda = "Probar voz   ·   F9"
        self.leer.configure(text=leyenda, state="normal" if libre and self.ultimo else "disabled")
        self.opcion.configure(state="normal" if libre else "disabled")
        self.fixed_option.configure(state="normal" if libre else "disabled")
        self.stop.configure(text="Detener voz   ·   Esc" if self.mode == "speech" else "Cancelar   ·   Esc")

    def begin(self, mode, operation):
        self.mode, self.token = mode, Event()
        token, events = self.token, self.events
        self.deadline = monotonic() + {"chat": 630, "local": 310, "speech": 120}.get(mode, 45)
        self.controls()

        def emit(key, value):
            events.put((token, key, value))

        def work():
            try:
                result = operation(token, emit)
            except CaptureCancelled:
                emit("end", None)
            except (CaptureError, TextoInvalido, ModelError) as exc:
                logger.warning("Operación %s: %s", mode, origin(exc))
                emit("error", str(exc))
            except Exception as exc:
                logger.error("Operación %s: %s", mode, origin(exc))
                emit("error", "No pude completar la operación. Revisa la configuración local.")
            else:
                emit("end", result)
        Thread(target=work, daemon=True).start()

    def calibration_seconds(self):
        return REFERENCE / FPS if self.fixed.get() else CALIBRATION

    def mode_notice(self):
        self.state.configure(text=f"Espera la señal ({self.calibration_seconds():g} s) para no perder el inicio")

    def listen(self):
        if self.token or self.engine is None or self.closing:
            return
        self.state.configure(text="Abriendo el micrófono…")
        self.mic.configure(text="●  PREPARANDO ENTRADA", fg=GOLD)
        self.times.configure(text="")
        hints = self.hotwords or None
        fixed = self.fixed.get()
        self.begin("capture", lambda token, emit: self.record(self.engine, token, emit, hotwords=hints, fixed=fixed))

    def send(self, channel):
        if self.token or self.closing:
            return
        try:
            message = validated(self.text())
        except TextoInvalido:
            return
        if (channel == "local") != bool(local_label(message)):
            return
        self.pregunta, self.ultimo, self.rechazado = message, (), False
        self.append("Tú", message)
        self.set_draft("")
        self.state.configure(text="Consultando en el equipo…" if channel == "local" else "Preparando conversación…")
        self.begin(channel, lambda token, emit: self.session.dispatch(message, channel, token, emit))

    def ask(self, ticket):
        if self.ticket is not None:
            self.resolve(False)
        if ticket.expired.is_set():
            return
        self.ticket = ticket
        dialog = self.prompt = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title("Alfred   ·   Permiso")
        dialog.transient(self.root)
        dialog.configure(bg=PAPER, padx=16, pady=14)
        label(dialog, "Decide en pantalla", GREEN, 13, True).pack(fill="x")
        question = ticket.question
        body = tk.Text(dialog, width=53, height=7, font=("Segoe UI", 11), wrap="word", bg=PAPER,
                       fg=INK, relief="flat", exportselection=False)
        body.insert("1.0", visible(question.text))
        body.configure(state="disabled")
        body.pack(fill="both", expand=True, pady=7)
        consent = memory_request(self.pregunta) is not None or any(o.key == ALWAYS for o in question.options)
        buttons = tk.Frame(dialog, bg=PAPER)
        buttons.pack(fill="x")
        deny = button(buttons, "No", lambda: self.resolve(False), BG, RED)
        deny.pack(side="left")
        yes = button(buttons, "Permitir en esta sesión" if consent else "Permitir esta vez",
                     lambda: self.resolve(True), GREEN, PAPER)
        yes.pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", lambda: self.resolve(False))
        dialog.bind("<Escape>", lambda event: self.cancel())
        dialog.update_idletasks()
        dialog.geometry(f"+{max(0,self.root.winfo_rootx()+25)}+{max(0,self.root.winfo_rooty()+40)}")
        dialog.deiconify()
        dialog.grab_set()
        deny.focus_set()

    def resolve(self, yes):
        if self.ticket is None:
            return
        if not yes:
            self.rechazado = True
        ticket = self.ticket
        self.ticket = None
        self.prompt.destroy()
        self.prompt = None
        ticket.answer(yes and self.token is not None and not self.token.is_set())

    def escuchar(self):
        if not self.ultimo or self.token or self.closing:
            return
        partes = self.ultimo
        self.state.configure(text="Preparando la voz de Serena…")
        self.begin("speech", lambda stop, emit: self.voz.hablar(partes, stop, emit))

    def cancel(self):
        if not self.token or self.mode == "load":
            return
        self.token.set()
        if self.mode == "speech":
            self.state.configure(text="Deteniendo la voz…")
            self.controls()
            return
        self.session.cancel()
        self.resolve(False)
        self.state.configure(text="Cancelando…")
        self.controls()

    def receive(self, key, value):
        if self.mode == "speech":
            if key == "voz":
                self.state.configure(text=value)
                return
            cancelado = self.token.is_set()
            self.token, self.mode = None, ""
            if cancelado:
                self.state.configure(text="Lectura detenida")
            elif key == "error":
                self.state.configure(text="La voz no está disponible")
                self.append("Aviso", "No pude leerlo. Verifica los modelos y la salida de Windows o prueba una frase "
                            "más corta. Puedes seguir usando el texto.")
            else:
                self.state.configure(text="Listo para otra pregunta")
            self.controls()
            return

        if key == "progress":
            sec, phase = value
            self.mic.configure(text="●  GRABANDO", fg=GOLD)
            self.progress.configure(value=sec)
            status = {"fondo": f"Guarda silencio hasta {self.calibration_seconds():g} s", "espera": "Habla ahora",
                      "voz": "Escuchando", "pausa": "Pausa"}[phase]
            self.state.configure(text=f"{status}   ·   {sec:.1f} / {SECONDS} s")
            return
        if key == "transcribing":
            self.mic.configure(text="●  MICRÓFONO CERRADO", fg=MINT)
            self.state.configure(text="Transcribiendo en tu equipo…")
            return
        if key == "question":
            self.state.configure(text="Esperando tu decisión…")
            self.ask(value)
            return
        if key == "notice":
            if value.kind == "estado":
                self.state.configure(text=visible(value.text)[:48])
            else:
                self.append("Local", value.text)
            return
        mode, cancelled = self.mode, self.token.is_set()
        self.resolve(False)
        self.token, self.mode = None, ""
        self.mic.configure(text="●  MICRÓFONO CERRADO", fg=MINT)
        self.progress.configure(value=0)
        self.state.configure(text="Listo para otra pregunta")
        retained = " · Se conserva el borrador anterior" if mode == "capture" and self.text().strip() else ""
        if cancelled:
            self.state.configure(text="Toma descartada" + retained if mode == "capture" else "Turno cancelado")
            if mode in ("local", "chat"):
                self.append("Aviso", "Cancelar no revierte mensajes ni acciones ya iniciadas.")
        elif key == "error":
            self.state.configure(text="Revisa el aviso" + retained)
            self.append("Aviso", value)
        elif mode == "load":
            self.engine = value
            self.state.configure(text="Listo para grabar o escribir")
        elif mode == "capture":
            self.set_draft(value.text)
            self.state.configure(text="Límite de grabación. Revisa si falta el final." if value.at_limit
                                 else "Revisa el texto antes de continuar")
            timing = (f"Escucha {value.listening:.2f} s" if value.listening is not None
                      else f"Recorte {value.seconds:.2f} s")
            self.times.configure(text=f"{timing}   ·   Cálculo {value.latency:.2f} s")
            self.draft.focus_set()
        else:
            self.append("Local" if mode == "local" else "Alfred", value)
            if not self.rechazado and not self.closing:
                if mode == "local":
                    atajo = match(self.pregunta)
                    frase = local(atajo.tool, self.pregunta, value) if atajo else ""
                else:
                    frase = chat(value)
                self.ultimo = fragmentos(frase)
                if mode == "local" and self.auto.get() and self.ultimo:
                    self.escuchar()
        self.pregunta = ""
        self.controls()

    def poll(self):
        if self.ticket is not None and self.ticket.expired.is_set():
            self.resolve(False)
            self.state.configure(text="El permiso caducó")
        if self.token and not self.token.is_set() and monotonic() > self.deadline:
            if self.mode == "load":
                self.slow_loader, self.token, self.mode = self.token, None, ""
                self.state.configure(text="Whisper sigue cargando. Puedes escribir.")
                self.controls()
            else:
                self.cancel()
                self.append("Aviso", "Se agotó el tiempo. Si la ventana no vuelve a responder, ciérrala y vuelve a abrir.")
        while True:
            try:
                token, key, value = self.events.get_nowait()
            except Empty:
                break
            if token is self.slow_loader and token is not None:
                self.slow_loader = None
                if key == "end":
                    self.engine = value
                else:
                    self.append("Aviso", value)
                if not self.token:
                    self.state.configure(text="Listo para grabar o escribir" if self.engine is not None
                                         else "Puedes seguir escribiendo")
                self.controls()
                continue
            if token is not self.token or (token.is_set() and key not in ("end", "error")):
                continue
            self.receive(key, value)
        if self.closing and not self.token:
            self.root.destroy()
            return
        self.root.after(40, self.poll)

    def restart(self):
        if self.token or self.closing:
            return
        self.auto.set(False)
        self.pregunta, self.ultimo, self.rechazado = "", fragmentos(DEMO), False
        self.session.close()
        self.session = Sesion()
        self.set_draft("")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.times.configure(text="")
        self.state.configure(text="Sesión nueva")
        self.welcome()

    def close(self):
        self.closing = True
        if self.token is None or self.mode == "load":
            self.root.destroy()
            return
        self.cancel()
        self.root.withdraw()
        self.root.after(1800, self.root.destroy)


def iniciar(model="small"):
    ventana = tk.Tk()
    app = Conversacion(ventana, model=model, glossary_path=data_folder() / "glosario.txt")
    try:
        ventana.mainloop()
    finally:
        if app.token is None or app.mode in ("load", "capture", "speech"):
            app.session.close()
