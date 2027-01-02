"""Ventana de la práctica 18B.3. Interrumpes a Serena con otra pregunta, revisas lo que se entendió y decides si se envía."""
from functools import partial
from math import ceil
import sys
from time import monotonic
import tkinter as tk

from alfred.text import visible
from alfred.voice import cortes, redireccion as lab
from alfred.voice.frase import LIMIT
from alfred.voice.intervencion import CALIBRATION, REFERENCE
from alfred.voice.observacion import LISTENING
from alfred.voice.redireccion import CONFIRM, CONTROL, DISCARD, REAL, Review, Said, Trial
from alfred.voice.sesion import TextoInvalido
from practica18a import BG, GOLD, GREEN, MINT, NAVY
from practica18a3 import QUIET
from practica18b2 import Practica18B2

EXAMPLE = "Espera, ¿qué es la ganancia proporcional de ese controlador?"
TALK = f"Al ver «Ya puedes interrumpir», di «{EXAMPLE}» u otra pregunta. Luego calla, "
RED = "#963b34"


class Practica18B3(Practica18B2):
    NAME = "18B.3"
    HEADING = "Cambiar de rumbo mientras Serena habla"
    LINES = 8
    SHOWN = {}
    GUIDES = {
        CALIBRATION: QUIET, REFERENCE: QUIET,
        CONFIRM: TALK + "revisa el texto y confírmalo.",
        DISCARD: TALK + "y esta vez descarta el texto.",
        CONTROL: "No hables ni teclees. Serena debería terminar sola. Si se calla, pulsa «Yo no hablé».",
        REAL: TALK + "revisa el texto y decide si lo envías."}

    LONGEST = lab.LIMIT  # Segundos de un ensayo entero.
    KIND = Trial  # Lo que devuelve un ensayo terminado.
    BEGIN = "El micrófono sigue cerrado. Se abrirá cuando Serena vaya a leer la respuesta."
    PREPARED = "Preparación lista. Puedes cambiar la pregunta de arriba antes de empezar."

    def __init__(self, root, loader=None, scanner=cortes.scan, run=lab.measure, real=False):
        self.real = real
        self.write(real)
        self.review = self.entry = None
        self.asked, self.talk, self.before = lab.QUESTION, [], 0
        super().__init__(root, loader or partial(lab.load, simulated=not real), scanner, run)
        root.title(root.title() + ("   ·   MODO REAL" if real else "   ·   SIMULACIÓN"))
        banner = tk.Label(root, text="MODO REAL   ·   Cada envío a OpenAI se confirma aparte y puede generar costes" if real else
                          "SIMULACIÓN   ·   Respuestas de prueba, sin red ni costes", bg=RED if real else GOLD,
                          fg="white" if real else NAVY, font=("Segoe UI", 10, "bold"), pady=3)
        banner.pack(fill="x", before=root.winfo_children()[0])

    def write(self, real):
        """Los textos de cada modo."""
        self.STEPS = lab.REAL_STEPS if real else lab.STEPS
        self.DONE = f"{len(self.STEPS)} de {len(self.STEPS)}"
        self.NOTE = ("Un ensayo real con OpenAI, después de dos tomas de preparación." if real else
                     "Tres ensayos sin coste, después de dos tomas de preparación.")
        self.PRIVACY = ("El micrófono se abre solo durante la primera lectura. El audio no se guarda ni sale de este equipo. "
                        + ("A OpenAI solo va el texto que confirmes. " if real else "") + "La conversación se borra al cerrar.")
        self.INTRO = (
            "Escribes una pregunta y Serena lee la respuesta. Mientras lee, el micrófono está abierto y puedes interrumpirla con "
            "otra pregunta. Ella se calla, tú terminas y aquí aparece lo que se entendió. No se envía nada hasta que lo confirmes "
            "con el botón. Entonces llega la respuesta nueva y Serena la lee con el micrófono cerrado.\n\n"
            + ("Cada envío a OpenAI puede generar costes. Verás el texto antes de cada uno. Son dos como máximo en esta ventana.\n\n"
               if real else
               "Es una simulación: las respuestas son de prueba y no entienden lo que dices. Sirve para comprobar la interrupción, "
               "la confirmación y qué contexto recibiría la IA.\n\n")
            + "Elige el micrófono USB y las bocinas, con un volumen algo mayor de lo habitual, y no los cambies después. Las dos "
              "primeras tomas son en silencio.")

    # La pregunta y la decisión, siempre en el mismo sitio

    def ask_in(self, box):
        box.columnconfigure(1, weight=1)

        def name(row, text):
            tk.Label(box, text=text, bg=BG, fg=NAVY, anchor="nw", width=15, font=("Segoe UI", 10, "bold")).grid(
                row=row, column=0, sticky="nw", pady=2)

        def field(row, height):
            widget = tk.Text(box, height=height, width=20, wrap="word", font=("Segoe UI", 11), relief="flat", bg="white", fg=NAVY,
                             padx=8, pady=3)
            widget.grid(row=row, column=1, sticky="ew", pady=2)
            widget.bind("<Return>", lambda _: "break")  # Enter no envía ni parte la frase.
            widget.bind("<Tab>", lambda _: "break")
            return widget

        self.first_row(box, name, field)
        name(1, "Por confirmar")
        self.edit = field(1, 2)
        row = tk.Frame(box, bg=BG)
        row.grid(row=2, column=1, sticky="ew", pady=2)

        def button(text, action, color):
            # Sin foco de teclado: ninguna tecla decide por la persona.
            widget = tk.Button(row, text=text, command=action, takefocus=0, relief="flat", bg="white", fg=color,
                               font=("Segoe UI", 10, "bold"), padx=10, pady=5, state="disabled")
            widget.pack(side="left", padx=(0, 7))
            return widget

        self.drop = button("Descartar", self.discard, RED)
        self.alone = button("Yo no hablé", self.not_me, NAVY)
        self.send = button("", self.confirm, GREEN)
        self.hint = tk.Label(box, text="", bg=BG, fg=NAVY, anchor="w", justify="left", wraplength=690, font=("Segoe UI", 10))
        self.hint.grid(row=3, column=0, columnspan=2, sticky="ew")
        self.show()

    def first_row(self, box, name, field):
        name(0, "Tu pregunta")
        self.entry = field(0, 1)
        self.entry.insert("1.0", lab.QUESTION)

    pending = False  # Aquí no se valora: se decide dentro del ensayo.

    def offer(self, pending):
        if self.entry is not None:
            self.show()

    def show(self, error=""):
        """La decisión pendiente, si la hay."""
        review = self.review
        self.drop["text"] = "No enviar" if review and review.question else "Descartar"
        self.send["text"] = ("Confirmar   ·   simulación" if not self.real else
                             "Enviar esta pregunta a OpenAI" if review and review.question else "Enviar a OpenAI texto y contexto")
        self.drop["state"] = self.send["state"] = "normal" if review else "disabled"
        self.alone["state"] = "normal" if review and not review.question or self.excusable else "disabled"
        self.send.configure(bg=GREEN if review else "white", fg="white" if review else GREEN)
        note = "que la cortaste" if review and review.cut else "que hablaste al final"
        what = ("Se envía tu pregunta, con la fecha y la hora." if review and review.question else
                f"Se envía este texto con tu pregunta inicial, la respuesta anterior, el aviso de {note} y la fecha y hora."
                ) if self.real else "El texto pasa al proveedor de prueba, dentro de este equipo."
        self.hint["text"] = error or (what + (" Puede generar costes. No se envía audio." if self.real else "") if review else
                                      self.sorry if self.excusable else "Aquí aparecerá el texto. Sin tu clic no se envía nada.")
        self.hint["fg"] = RED if error else NAVY
        self.entry["state"] = "disabled" if self.job else "normal"

    @property
    def sorry(self):
        long = self.history[-1].take.phrase.refusal == LIMIT
        return (f"No hay texto que confirmar.{' Repite con una frase más corta.' if long else ''} Si no habías hablado, pulsa «Yo no "
                "hablé».")

    @property
    def excusable(self):
        """Una detección de la que no salió texto también pudo ser espontánea."""
        last = self.history[-1] if self.history and not self.job else None
        return isinstance(last, Trial) and last.end == lab.REFUSED and not last.alone

    def fill(self, text):
        self.edit.configure(state="normal")
        self.edit.delete("1.0", "end")
        self.edit.insert("1.0", text)
        if self.review is None or self.review.question:
            self.edit.configure(state="disabled")

    def decide(self, review):
        self.review = review
        self.fill(visible(review.text or ""))
        self.state["text"] = "¿Envío tu pregunta?" if review.question else "¿Esto querías decir?"
        self.guide["text"] = (
            "El micrófono está cerrado. Decide abajo si la pregunta sale hacia OpenAI." if review.question else
            "El micrófono está cerrado. Corrige el texto si hace falta y elige: confirmar o descartar." if review.cut else
            "Te detecté al final: no consta que la lectura se acortara. Corrige si hace falta y elige.")
        self.show()

    def settled(self):
        self.review = None
        self.fill("")
        self.show()

    def confirm(self):
        review = self.review
        if review is None:
            return
        try:
            review.confirm(self.edit.get("1.0", "end-1c"))
        except TextoInvalido as exc:
            return self.show(str(exc))
        self.settled()

    def discard(self):
        if self.review is None:
            return
        if self.review.question:
            return self.cancel()  # Sin pregunta no hay ensayo.
        self.review.discard()
        self.settled()

    def not_me(self):
        if self.review is not None and not self.review.question:
            self.review.discard(alone=True)
            self.settled()
        elif self.excusable:
            self.history[-1] = self.clip.mark(len(self.history) - 1, self.history[-1])
            self.refresh()

    # Pantalla

    @property
    def essay(self):
        """Si el trabajo en curso es un ensayo y no una preparación."""
        return self.job is not None and self.kind == "take" and len(self.history) >= 2

    def refresh(self, message=""):
        super().refresh(message)
        if self.essay and self.shut:
            self.mic.configure(text="●   MICRÓFONO CERRADO", fg=MINT)
        if self.clip is not None and 2 <= len(self.history) < len(self.STEPS):
            self.listen["text"] = "Empezar · F8"
            if self.chosen and not self.job and not message:
                self.state["text"] = "Pulsa F8 para este ensayo"

    def report(self):
        """La conversación de este ensayo. El resumen, que es lo único que se copia, va detrás al terminar."""
        parts = [f"{who}: {visible(text)}" for who, text in self.talk]
        if self.history and isinstance(self.history[-1], self.KIND) and not self.job:
            parts.append(f"Resultado: {self.result(len(self.history) - 1)}.")
        if self.reportable and (len(self.history) == len(self.STEPS) or self.unclosed or self.hung):
            parts.append(self.summary())
        if not parts and len(self.history) >= 2:
            parts.append(self.PREPARED)
        return "\n\n".join(parts) or self.INTRO

    def say(self, who, text):
        self.talk.append((who, text))
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", self.report())
        self.detail.configure(state="disabled")
        self.detail.see("end")

    def summary(self):
        return lab.summary(self.history, self.clip, self.STEPS, self.discarded, self.failures, self.redone, self.unclosed, self.hung)

    def unusable(self, take):
        return False

    def result(self, step):
        last = self.history[-1]
        return lab.told(self.STEPS[step], last) if isinstance(last, Trial) else "preparación"

    # Trabajo

    def start(self):
        if self.job is None and self.clip is not None and 2 <= len(self.history) < len(self.STEPS) and not self.allowed():
            return
        super().start()

    def allowed(self):
        """Si el ensayo puede empezar. Si no, dice por qué."""
        try:
            self.asked = lab.checked(self.entry.get("1.0", "end-1c"))
        except TextoInvalido as exc:
            self.state["text"], self.guide["text"] = "Revisa tu pregunta", str(exc)
            return False
        if why := self.clip.short(self.asked):
            self.state["text"], self.guide["text"] = "Faltan consultas", why
            return False
        return True

    def action(self, notify):
        engine, chosen, run, step, question = self.clip, self.chosen, self.run, len(self.history), self.asked
        prepared, marks = tuple(self.history[:2]), self.MARKS()
        self.marks = marks
        return lambda token: run(engine, step, question, chosen, prepared, marks, token, lambda phase: notify(token, phase))

    def submit(self, kind, *args):
        if kind == "take":
            self.talk.clear()
            self.before = self.clip.gate.sent
        super().submit(kind, *args)
        if self.essay:
            self.deadline = monotonic() + self.LONGEST
            self.shut = True  # Un ensayo empieza con el micrófono cerrado.
            self.refresh("Un momento…")
            self.guide["text"] = self.BEGIN

    def tick(self, now):
        super().tick(now)
        if self.review and self.job and not self.job.is_set():
            self.count["text"] = f"Si no decides en {ceil(self.review.left)} s, no se envía"

    def phase(self, value, now):
        live = not self.job.is_set()
        if value == "opening":  # Importa también si se canceló: el cierre vuelve a estar por confirmar.
            self.shut = False
            self.mic.configure(text="●   MICRÓFONO EN USO", fg=GOLD)
            if live:
                self.state["text"] = "Se abre el micrófono…"
                self.guide["text"] = self.advice(len(self.history))
            else:
                self.close_by = now + 2
                self.state["text"] = "Cancelando…"
        elif isinstance(value, Said):
            if live:
                self.say(value.who, value.text)
        elif isinstance(value, Review):
            if live:
                self.decide(value)
        elif value in ("thinking", "preparing", "speaking"):
            if live:
                self.count["text"] = f"Toma {len(self.history) + 1} de {len(self.STEPS)}    ·    {self.STEPS[len(self.history)]}"
                self.state["text"] = {"thinking": "Consultando a OpenAI…" if self.real else "Consultando al proveedor de prueba…",
                                      "preparing": "Serena prepara la lectura…", "speaking": "Serena responde"}[value]
                self.guide["text"] = "El micrófono está cerrado. Esc cancela."
        else:
            super().phase(value, now)
            if not live or not self.essay:
                return
            if value in ("background", "playing"):
                self.state["text"] = "Escucha a Serena…"
            elif isinstance(value, tuple) and value[2] == LISTENING and self.STEPS[len(self.history)] != CONTROL:
                self.state["text"] = "Ya puedes interrumpir"

    def finish(self, value):
        lost = self.essay and (self.job.is_set() or not isinstance(value, self.KIND))
        self.review = None
        self.fill("")
        super().finish(value)
        if lost and not (self.closed or self.unclosed or self.hung) and self.clip.gate.sent > self.before:
            self.guide["text"] = lab.gone(not self.real) + self.again_note()

    def again_note(self):
        engine = self.clip
        return (" Repetir el ensayo con la misma pregunta no la envía otra vez." if engine.kept(self.asked) and not engine.short(self.asked)
                else "")

    def cancel(self):
        super().cancel()
        if self.review is not None:
            self.settled()

    def restart(self):
        super().restart()
        if not self.history:
            self.talk.clear()
            self.refresh()

    def destroy(self):
        if self.closed:
            return
        self.talk.clear()
        self.review = None
        if self.clip is not None:  # Lo cierra el hilo que lo usa, cuando acabe lo que tenga entre manos.
            session = self.clip.session
            self.tasks.put((None, lambda _: session.close()))
        super().destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Practica18B3(window, real="--real" in sys.argv[1:])
    window.mainloop()
