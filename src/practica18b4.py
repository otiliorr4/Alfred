"""Ventana de la práctica 18B.4. Llamas a Alfred, preguntas, lo interrumpes y sigues hablando sin perder el hilo."""
from functools import partial
from math import ceil
from threading import Event
import sys
import tkinter as tk

from alfred.text import visible
from alfred.voice import charla as lab, cortes
from alfred.voice.charla import CHAT, CONTROL, CUT_IN, Cue, Talk
from alfred.voice.continua import FOLLOW
from alfred.voice.frase import LIMIT
from alfred.voice.intervencion import CALIBRATION, REFERENCE
from alfred.voice.observacion import LISTENING
from practica18a import BG, GOLD, GREEN, MINT, NAVY
from practica18a3 import QUIET
from practica18b3 import RED, Practica18B3

ONE, TWO, THREE = ("¿Cómo mide la posición un encoder incremental en un motor?", "Espera, ¿y si fuera magnético?",
                   "¿Cómo conectaría ese último al ESP32?")
STAGES = {
    "nombre": ("Di «Alfred»", "El micrófono está abierto para oír tu llamada. F9 pregunta sin decir el nombre."),
    "pregunta": ("Haz tu pregunta", "Habla y luego calla. El micrófono se cierra solo tras la pausa."),
    "seguimiento": ("Puedes seguir", f"Habla sin decir «Alfred». Tienes {FOLLOW} segundos para empezar. Si no dices nada, la "
                                     "conversación termina."),
}
SILENT = {  # En el control no se invita a hablar.
    "seguimiento": ("Sigue en silencio", "El micrófono está abierto por si quisieras seguir. Se cerrará solo."),
}
REJECTED = {"Alfredo": "Oí «Alfredo». Prueba con una «d» final más seca, o pulsa F9.",
            "voz dudosa": "Oí una voz, pero no distinguí el nombre. Repítelo o pulsa F9."}
FEW = {1: "una consulta", 2: "dos consultas", 3: "tres consultas"}


class Practica18B4(Practica18B3):
    NAME = "18B.4"
    HEADING = "Una conversación con interrupciones"
    LINES = 7
    KIND, LONGEST = Talk, lab.LIMIT
    BEGIN = "Se abre el micrófono para oír «Alfred». Esc termina en cualquier momento."
    PREPARED = (
        "Al pulsar F8, el micrófono se abrirá solo en estos momentos. El panel siempre dice si está abierto.\n"
        "· Para oír «Alfred», un minuto como máximo, y tras el saludo para tu pregunta.\n"
        "· Mientras Serena lee, para que puedas interrumpirla.\n"
        f"· Cuando termina, {FOLLOW} segundos para que sigas sin llamarla, si el seguimiento está activado.\n"
        "Tras la pregunta puedes continuar dos veces. El saludo, la transcripción, tu decisión, la consulta y la última respuesta van "
        "con el micrófono cerrado.")
    GUIDES = {
        CALIBRATION: QUIET, REFERENCE: QUIET,
        CHAT: f"Di «Alfred», espera el saludo y pregunta «{ONE}» Interrumpe la lectura con «{TWO}» y confirma. Deja terminar la "
              f"segunda respuesta y, con «Puedes seguir», pregunta «{THREE}»",
        CONTROL: "Llama y haz una pregunta. Después no hables ni teclees: Serena termina y la escucha se cierra sola. Si se calla sin "
                 "que hables, pulsa «Yo no hablé»."}

    def __init__(self, root, loader=None, scanner=cortes.scan, run=lab.measure, real=False):
        self.follow, self.ask_now, self.stage, self.cut_in = True, None, None, False
        super().__init__(root, loader or partial(lab.load, simulated=not real), scanner, run, real)
        root.bind("<KeyRelease-F9>", lambda _: self.ask())

    def write(self, real):
        self.STEPS = lab.REAL_STEPS if real else lab.STEPS
        self.DONE = f"{len(self.STEPS)} de {len(self.STEPS)}"
        self.NOTE = ("Una conversación real con OpenAI, después de dos tomas de preparación." if real else
                     "Una conversación y un control sin coste, después de dos tomas de preparación.")
        self.PRIVACY = ("El audio no se guarda ni sale de este equipo. " + ("A OpenAI solo va el texto que confirmes, con esta "
                        "conversación. " if real else "") + "La conversación se borra al empezar otra o al cerrar.")
        self.INTRO = (
            "Llamas a Alfred una vez y conversas en tres turnos. Puedes interrumpir a Serena mientras lee o seguir cuando termina.\n"
            + ("Verás cada texto antes de enviarlo a OpenAI y decides con el botón, también la primera pregunta. Son tres consultas "
               "como máximo en esta ventana, aunque fallen o empieces otra conversación. Cada una puede generar costes.\n" if real else
               "Es una simulación: las respuestas son de prueba, no entienden lo que dices y cuentan qué mensajes llegaron. Lo que digas "
               "al interrumpir espera siempre tu confirmación.\n")
            + "Elige el micrófono USB y las bocinas, con un volumen algo mayor de lo habitual, y no los cambies después. Las dos primeras "
              "tomas son en silencio.")

    # Antes de empezar y la decisión

    def first_row(self, box, name, field):
        name(0, "Seguimiento")
        row = tk.Frame(box, bg=BG)
        row.grid(row=0, column=1, sticky="ew", pady=2)

        def button(action, color):
            widget = tk.Button(row, command=action, takefocus=0, relief="flat", bg="white", fg=color, font=("Segoe UI", 10), padx=10, pady=3)
            widget.pack(side="left", padx=(0, 7))
            return widget

        self.entry = button(self.flip, GREEN)
        self.by_hand = button(self.ask, NAVY)
        self.by_hand.configure(text="Preguntar sin llamar   ·   F9", state="disabled")

    def flip(self):
        """Se elige antes de cada conversación. Durante una, el botón está apagado."""
        self.follow = not self.follow
        self.show()

    def ask(self):
        if self.stage == "nombre" and self.job and not self.job.is_set():
            self.ask_now.set()
            self.by_hand["state"] = "disabled"

    def show(self, error=""):
        review = self.review
        mine = review is not None and review.origin == CUT_IN
        self.entry.configure(text="Activado: podrás seguir sin repetir «Alfred»" if self.follow else "Desactivado: solo podrás interrumpir",
                             state="disabled" if self.job else "normal")
        self.drop["text"] = "Descartar" if mine or review is None else "No enviar"
        self.send["text"] = ("Confirmar   ·   simulación" if not self.real else
                             "Enviar a OpenAI texto y contexto" if review is None or review.before else "Enviar esta pregunta a OpenAI")
        self.drop["state"] = self.send["state"] = "normal" if review else "disabled"
        self.alone["state"] = "normal" if mine or self.excusable else "disabled"
        self.send.configure(bg=GREEN if review else "white", fg="white" if review else GREEN)
        self.hint["text"] = error or (self.carried(review) if review else self.sorry if self.excusable else
                                      "Aquí aparecerá lo que haya que confirmar. Eso no se envía sin tu clic.")
        self.hint["fg"] = RED if error else NAVY

    def carried(self, review):
        """Qué viaja con el texto si se confirma."""
        if not self.real:
            return "El texto pasa al proveedor de prueba, dentro de este equipo."
        with_it = [] if not review.before else [
            "tu mensaje anterior y su respuesta" if review.before == 1 else f"tus {review.before} mensajes anteriores y sus respuestas"]
        with_it += ["un aviso de que cortaste la lectura" if review.cuts == 1 else f"{review.cuts} avisos de que cortaste la lectura"] if review.cuts else []
        with_it += ["un aviso de que hablaste al final" if review.lates == 1 else f"{review.lates} avisos de que hablaste al final"
                    ] if review.lates else []
        return f"Se envía este texto con {', '.join([*with_it, 'la fecha y la hora'])}. Puede generar costes. No se envía audio."

    def fill(self, text):
        super().fill(text)
        if self.review is not None:
            self.edit.configure(state="normal")  # Aquí todos los textos salen de un dictado y se pueden corregir.

    def decide(self, review):
        self.review, self.cut_in = review, review.origin == CUT_IN
        self.fill(visible(review.text or ""))
        self.state["text"] = "¿Esto querías decir?" if review.origin == CUT_IN or not self.real else "¿Envío esto a OpenAI?"
        self.guide["text"] = ("El micrófono está cerrado. Corrige el texto si hace falta y elige con un botón." if review.cut or
                              review.origin != CUT_IN else
                              "Te detecté al final: no consta que la lectura se acortara. Corrige si hace falta y elige.")
        self.show()

    def discard(self):
        if self.review is not None:
            self.review.discard()
            self.settled()

    @property
    def excusable(self):
        last = self.history[-1] if self.history and not self.job else None
        return isinstance(last, Talk) and lab.excusable(last)

    @property
    def sorry(self):
        take = self.history[-1].steps[-2].take
        return ("Te oí, pero no hay un texto que confirmar y no envié nada."
                + (" La próxima vez, prueba con una frase más corta." if take.phrase.refusal == LIMIT else "")
                + " Si no habías hablado, pulsa «Yo no hablé».")

    # Pantalla

    def advice(self, step):
        text = super().advice(step)
        left = self.clip.gate.left if self.real and self.clip is not None else lab.SENDS
        return text if step < 2 or left in (0, lab.SENDS) else f"{text} En esta ventana queda{'' if left == 1 else 'n'} {FEW[left]}."

    @property
    def place(self):
        return f"Toma {len(self.history) + 1} de {len(self.STEPS)}"

    def refresh(self, message=""):
        super().refresh(message)
        last = self.history[-1] if self.history else None
        if self.job or message or self.unclosed or self.hung or not self.chosen or len(self.history) < 2:
            return
        done = len(self.history) == len(self.STEPS)
        if isinstance(last, Talk):
            self.state["text"] = "La conversación falló" if last.end == lab.FAILED else f"Terminó por {last.end}"
            self.count["text"] = self.DONE if done else f"{self.place}    ·    Pulsa F8 para el control"
        else:
            self.state["text"] = "Pulsa F8 para conversar"
            self.count["text"] = f"{self.place}    ·    {self.STEPS[len(self.history)]}"

    def summary(self):
        return lab.summary(self.history, self.clip, self.STEPS, self.discarded, self.failures, self.redone, self.unclosed, self.hung)

    def result(self, step):
        last = self.history[-1]
        if not isinstance(last, Talk):
            return "preparación"
        return ". ".join(filter(None, (lab.told(self.STEPS[step], last), lab.gap(self.STEPS[step], last))))

    # Trabajo

    def allowed(self):
        if self.clip.gate.left:
            return True
        self.state["text"], self.guide["text"] = "No quedan consultas", lab.NO_MORE
        return False

    def again_note(self):
        return ""

    def action(self, notify):
        engine, chosen, run, step, follow = self.clip, self.chosen, self.run, len(self.history), self.follow
        prepared, marks, ask_now = tuple(self.history[:2]), self.MARKS(), Event()
        self.marks, self.ask_now, self.cut_in = marks, ask_now, False
        return lambda token: run(engine, step, follow, ask_now, chosen, prepared, marks, token, lambda phase: notify(token, phase))

    def quiet(self):
        """Ya no espera el nombre."""
        self.stage = None
        self.by_hand["state"] = "disabled"

    def phase(self, value, now):
        live = not self.job.is_set()
        if isinstance(value, Cue):
            if live:
                self.cue(value)
            return
        if value in ("opening", "closing", "closed", "unclosed"):
            self.quiet()
        if value == "closed":  # Importa también si se canceló.
            self.shut, self.watch = True, None
            self.mic.configure(text="●   MICRÓFONO CERRADO", fg=MINT)
            if live:
                self.state["text"] = "Un momento…"
                self.guide["text"] = "El micrófono está cerrado. Esc cancela."
            else:
                self.close_by = None
        elif value == "greeting":
            if live:
                self.state["text"] = "Serena te saluda"
        else:
            if value == "opening":  # Cada escucha empieza de cero, también una segunda lectura.
                self.talking, self.playing, self.waiting = False, None, ""
                self.rest()
            super().phase(value, now)
            if not live or not self.essay:
                return
            if value == "opening":
                self.count["text"] = f"{self.place}    ·    {self.STEPS[len(self.history)]}"
                self.guide["text"] = "Espera la señal para hablar."
            elif isinstance(value, tuple) and value[2] == LISTENING:
                opened = "El micrófono está abierto mientras Serena lee. "
                if self.still:
                    self.state["text"], self.guide["text"] = "Escucha a Serena en silencio…", opened + "No hables ni teclees."
                elif self.cut_in and self.follow:  # Falta probar el seguimiento. Es un consejo: otra interrupción también vale.
                    self.state["text"] = "Deja que Serena termine"
                    self.guide["text"] = f"Para esta prueba, espera a «Puedes seguir». {opened}Si le hablas, también se calla y te escucha."
                else:
                    self.state["text"], self.guide["text"] = "Ya puedes interrumpir", opened + "Si le hablas, se calla y te escucha."
            elif value == "analysis":
                self.guide["text"] = "El micrófono está cerrado. Esc cancela."

    def cue(self, cue):
        """Las escuchas breves: qué se puede decir ahora y si llega sonido."""
        if cue.kind in STAGES:
            self.stage = cue.kind
            self.state["text"], self.guide["text"] = (STAGES | SILENT if self.still else STAGES)[cue.kind]
            self.by_hand["state"] = "normal" if cue.kind == "nombre" else "disabled"
            self.mic.configure(text="●   MICRÓFONO ABIERTO", fg=GOLD)
        elif cue.kind == "rejected":
            self.guide["text"] = REJECTED.get(cue.value, "No oí «Alfred» a solas. Dilo una vez y espera el saludo, o pulsa F9.")
        elif self.stage and cue.kind == "level":
            bars = min(8, max(0, round((cue.value[0] + 65) / 6)))
            self.level = "Sonido  " + "▮" * bars + "▯" * (8 - bars)
            self.count["text"] = self.level if self.stage != "seguimiento" else f"{self.level}{self.waiting}"
            self.waiting = "" if cue.value[1] else self.waiting
        elif cue.kind == "window":
            self.waiting = f"    ·    {'Se cierra en' if self.still else 'Empieza a hablar antes de'} {max(1, ceil(cue.value))} s"

    level = waiting = ""

    @property
    def still(self):
        return self.STEPS[len(self.history)] == CONTROL

    def cancel(self):
        super().cancel()
        self.quiet()


if __name__ == "__main__":
    window = tk.Tk()
    Practica18B4(window, real="--real" in sys.argv[1:])
    window.mainloop()
