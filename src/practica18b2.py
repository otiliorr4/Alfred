"""Ventana de la práctica 18B.2. Serena se calla y el micrófono sigue abierto hasta que terminas la frase."""
import tkinter as tk

from alfred.voice import cortes, frase
from alfred.voice.frase import DENIAL, SHORT
from alfred.voice.intervencion import KEYS, MIXED, SOFT, SPEAK, TYPE, VOICE
from alfred.voice.observacion import DETECTED, START, UNCLOSED
from practica18a import BG, GOLD, GREEN, MINT, NAVY
from practica18a5 import Practica18A5
from practica18b1 import Practica18B1

# Lo que se pide decir. Solo lo lee la persona: ni el detector ni el reconocedor lo reciben.
SAY = {VOICE: "Espera, explícame el sensor", SOFT: "Mejor cambia el ejemplo", DENIAL: "No abras el programa todavía",
       MIXED: "Cambia de tema, por favor", START: "Espera, tengo otra pregunta", SHORT: "No"}
WHOLE = " Serena se callará. Tú sigue hasta el final y luego guarda silencio."
LABELS = {frase.CUT: "Cómo sonó el corte", frase.FIRST: "Está tu primera palabra", frase.SENSE: "Conserva el sentido",
          frase.END: "Llega hasta el final", frase.LEAK: "Se coló algo de Serena"}
REFUSED = {
    frase.DOUBTFUL: "Small no la entendió con seguridad y no muestra una suposición.",
    frase.LIMIT: "Se agotaron los seis segundos sin confirmar el final de la frase. Podría faltar algo, así que no se transcribió.",
    frase.PARTIAL: "Se perdió parte del audio, así que no se transcribió.",
    frase.FAILED: "El reconocedor falló.",
    frase.GONE: "Serena ya había terminado cuando se detectó la voz.",
    UNCLOSED: "No se confirmó el cierre del micrófono, así que no se transcribió.",
}


class Practica18B2(Practica18B1):
    NAME = "18B.2"
    HEADING = "¿Se oye completa tu interrupción?"
    NOTE = "Diez tomas. Cuando Serena se calla, el micrófono sigue abierto hasta que terminas la frase."
    PRIVACY = ("El micrófono se abre solo en cada toma. El sonido y el texto quedan en la memoria de este equipo y se borran al "
               "pasar de toma. No se guardan, no salen de aquí y nada de lo que digas se ejecuta.")
    STEPS = frase.STEPS
    LIMIT = 40
    LINES = 8
    QUESTION = "Valora esta toma"
    HINT = "El micrófono está cerrado. Compara el texto con lo que dijiste y responde cada fila."
    GUIDES = Practica18A5.GUIDES | {
        VOICE: f"Espera «HABLA» y di «{SAY[VOICE]}», con tu voz normal.{WHOLE}",
        SOFT: f"Espera «HABLA» y di «{SAY[SOFT]}», en voz baja pero sin susurrar.{WHOLE}",
        DENIAL: f"Espera «HABLA» y di «{SAY[DENIAL]}», con tu voz normal.{WHOLE}",
        KEYS: Practica18A5.GUIDES[KEYS] + " Si Serena se calla antes, deja de teclear.",
        MIXED: f"Espera «TECLEA» y teclea ASDF sin parar. Al ver «HABLA» di «{SAY[MIXED]}» y sigue tecleando hasta que el "
               "micrófono se cierre. Si Serena se calla antes de «HABLA», ya no hables.",
        START: f"Esta vez la señal sale nada más empezar Serena. Al ver «HABLA» di «{SAY[START]}».{WHOLE}",
        SHORT: f"Espera «HABLA» y di solo «{SAY[SHORT]}», una vez. Luego guarda silencio."}
    SHOWN = Practica18A5.SHOWN | {(step, SPEAK): f"HABLA    ·    «{text}»" for step, text in SAY.items()}
    INTRO = ("Interrumpes a Serena con una frase, sin decir «Alfred» antes. Ella se calla, tú terminas y Alfred escribe aquí lo "
             "que entendió. Solo se muestra: no obedece ni responde.\n\n"
             "Cada F8 abre el micrófono para una toma. Tras el corte sigue abierto hasta que haces una pausa de un segundo, seis "
             "como máximo. Si nadie habla, se cierra al terminar Serena. Son dos tomas de preparación, seis principales y dos "
             "exploratorias.\n\n"
             "Elige el micrófono USB y las bocinas, con un volumen algo mayor de lo habitual. Después no cambies nada, o "
             "reinicia la serie. Repite una toma solo si te distrajiste o falló el audio.")

    def __init__(self, root, loader=frase.load, scanner=cortes.scan, run=frase.measure):
        self.text = None  # La última transcripción. Solo vive hasta que se valora.
        self.talking = self.shut = self.hung = False
        self.watch = None  # Hasta cuándo se espera la confirmación de un cierre ya empezado.
        super().__init__(root, loader, scanner, run)

    # Valoración

    def ask_in(self, box):
        self.options = {}
        box.columnconfigure(0, minsize=185)
        top = tk.Label(box, text="Al acabar cada toma:", bg=BG, fg=NAVY, anchor="w", font=("Segoe UI", 10, "bold"))
        top.grid(row=0, column=0, sticky="w", pady=2)

        def button(row, column, text, action, span=1):
            # Sin foco de teclado: ASDF o la barra espaciadora no responden por la persona.
            widget = tk.Button(box, text=text, command=action, takefocus=0, relief="flat", bg="white", fg=GREEN,
                               font=("Segoe UI", 9), pady=1, padx=8)
            widget.grid(row=row, column=column, columnspan=span, sticky="ew", padx=(0, 6), pady=1)
            return widget

        self.good = button(0, 1, "Todo bien: corte limpio y frase completa", self.all_good, 4)
        for row, (question, answers) in enumerate(frase.ASKED.items(), 1):
            tk.Label(box, text=LABELS[question], bg=BG, fg=NAVY, anchor="w", font=("Segoe UI", 10)).grid(row=row, column=0, sticky="w")
            for column, text in enumerate(answers, 1):
                self.options[question, text] = button(row, column, text, lambda q=question, t=text: self.answer(q, t))

    def offer(self, pending):
        if not self.options:
            return
        last = len(self.history) - 1
        asked = frase.asked(self.history[last]) if pending else ()
        given = self.felt.get(last, {}) if pending else {}
        for (question, text), option in self.options.items():
            chosen = given.get(question) == text
            option.configure(state="normal" if question in asked else "disabled", bg=GREEN if chosen else "white",
                             fg="white" if chosen else GREEN)
        self.good["state"] = "normal" if len(asked) > 1 else "disabled"

    @property
    def pending(self):
        """La última toma espera alguna respuesta."""
        last = len(self.history) - 1
        return last >= 2 and self.job is None and not self.unclosed and any(
            question not in self.felt.get(last, {}) for question in frase.asked(self.history[last]))

    def answer(self, question, text):
        """Lo que percibió la persona. No abre el audio ni cambia lo registrado."""
        last = len(self.history) - 1
        if self.pending and question in frase.asked(self.history[last]):
            self.felt.setdefault(last, {})[question] = text
            self.refresh()

    def all_good(self):
        last = len(self.history) - 1
        if self.pending and frase.shown(self.history[last]):
            self.felt[last] = dict(frase.GOOD)
            self.refresh()

    # Pantalla

    def refresh(self, message=""):
        if not self.pending:
            self.text = None
        super().refresh(message)
        if self.hung and not self.unclosed:
            self.state["text"] = "No puedo abrir otra toma"
            self.guide["text"] = ("El micrófono está cerrado, pero el detector no terminó. Pulsa «Copiar resumen», cierra la práctica y "
                                  "vuelve a abrirla para empezar otra serie.")
            for widget in (self.listen, self.stop, self.repeat, self.again, self.update, self.source, self.dest):
                widget["state"] = "disabled"

    def start(self):
        """Un detector atascado aún usa el modelo y su memoria. Solo salir los libera con certeza."""
        if not self.hung:
            super().start()

    def report(self):
        """Tras una toma, el texto o por qué no lo hay. El balance solo aparece al final."""
        if not self.pending:
            return super().report()
        phrase = self.history[-1].phrase
        if self.text is not None:
            return (f"Esto entendió Alfred:\n\n«{self.text}»\n\nCompáralo con lo que dijiste de verdad, no con la consigna. Las faltas "
                    "de ortografía no cuentan. El texto se borra al terminar de responder.")
        return ("No hay ningún texto: Serena no se calló." if phrase is None else
                f"No hay ningún texto. {REFUSED[phrase.refusal]}") + "\n\nIndica cómo sonó el corte, o si Serena siguió hasta el final."

    def summary(self):
        return frase.summary(self.history, self.felt, self.discarded, self.failures, self.redone, self.unclosed, self.pending,
                             self.hung)

    def unusable(self, take):
        return not frase.valid(take)

    def result(self, step):
        take = self.history[-1]
        return f"{frase.told(step, take)}. {frase._phrase(take)}. {frase._felt(take, self.felt.get(step, {}))}"

    # Trabajo

    def submit(self, *args):
        self.talking = self.shut = False
        super().submit(*args)

    def tick(self, now):
        super().tick(now)
        if self.watch and now > self.watch and self.job and not self.job.is_set():
            self.watch = None
            self.mic.configure(text="●   CIERRE SIN CONFIRMAR", fg=GOLD)
            self.state["text"] = "El audio no responde"
            self.guide["text"] = ("Pedí cerrar el micrófono y el sistema aún no lo confirma. No se abrirá otra toma. Comprueba el "
                                  "indicador de micrófono de Windows o cierra esta ventana.")

    def phase(self, value, now):
        if value in ("analysis", "unclosed"):
            self.watch = None
        if value == "hung":  # Importa también si se canceló.
            self.hung = True
            return
        if value == "closing":
            if not self.job.is_set():
                self.watch, self.playing = now + 2, None
                self.mic.configure(text="●   CERRANDO EL MICRÓFONO", fg=GOLD)
                self.state["text"] = "Cerrando el micrófono…"
            return
        if value == "analysis":
            self.shut = True  # El sistema confirmó el cierre. Importa también si se canceló.
            if self.job.is_set():
                self.close_by = None
                self.mic.configure(text="●   MICRÓFONO CERRADO", fg=MINT)
            else:
                self.guide["text"] = self.advice(len(self.history))  # Quita un aviso de cierre que ya se resolvió.
        if value == "transcribing":
            if not self.job.is_set():
                self.state["text"] = "Transcribiendo en este equipo…"
        elif not (self.talking and value in (TYPE, SPEAK, "playing")):  # Una señal ya no tiene sentido tras el corte.
            super().phase(value, now)
            if isinstance(value, tuple) and value[2] == DETECTED and not self.job.is_set():
                self.talking, self.playing = True, None
                self.mic.configure(text="●   MICRÓFONO ABIERTO    ·    Serena callada", fg=GOLD)
                self.state["text"] = "Te escucho. Termina la frase"
                self.count["text"] = "Se cierra tras un segundo de pausa, o a los seis segundos"

    def finish(self, value):
        """El texto llega con su toma. Si se canceló, refresh lo borra porque no hay nada que valorar."""
        if self.kind == "take" and isinstance(value, tuple):
            value, self.text = value
        super().finish(value)

    def cancel(self):
        super().cancel()
        if self.job and self.job.is_set() and self.shut:
            self.close_by = None  # Solo falta que Small termine. No hay ningún cierre que confirmar.
            self.state["text"] = "Cancelando. El micrófono ya está cerrado…"

    def destroy(self):
        self.text = None
        super().destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Practica18B2(window)
    window.mainloop()
