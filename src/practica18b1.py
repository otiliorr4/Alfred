"""Ventana de la práctica 18B.1. Serena se calla cuando el detector oye una voz."""
import tkinter as tk

from alfred.voice import cortes, parada
from alfred.voice.intervencion import KEYS, MIXED
from practica18a import BG, GREEN, NAVY
from practica18a5 import Practica18A5


class Practica18B1(Practica18A5):
    NAME = "18B.1"
    HEADING = "¿Se calla Serena cuando le hablas?"
    NOTE = "Diez tomas. Aquí Serena sí se detiene. Si nadie habla, debería terminar la frase."
    STEPS, DONE = parada.STEPS, "Diez de diez"
    ROUTES = (parada.DETECTOR,)
    GUIDES = Practica18A5.GUIDES | {
        KEYS: Practica18A5.GUIDES[KEYS] + " Si Serena se calla antes, deja de teclear.",
        MIXED: Practica18A5.GUIDES[MIXED] + " Si Serena se calla antes de «HABLA», ya no hables."}
    QUESTION = "¿Cómo sonó el final?"
    HINT = "Elige abajo lo que oíste, aunque no sea lo que esperabas. Luego verás qué hacer en la siguiente."
    LINES = 11  # Deja sitio a las respuestas en una pantalla de 960 puntos.
    INTRO = ("Al ver «HABLA» dices «Alfred, espera» y Serena debería callarse. Si no hablas, o solo tecleas, debería terminar. "
             "Alfred nota que hay una voz, no de quién es ni qué dice.\n\n"
             "Son 10 tomas de unos once segundos: dos de preparación, seis principales y dos en las que hablas casi al "
             "principio. Antes de cada una lees qué hacer. Después eliges cómo sonó el final, con el micrófono ya cerrado.\n\n"
             "Elige el micrófono USB y las bocinas y pon un volumen algo mayor de lo habitual. Después no cambies el volumen, "
             "el sitio ni los equipos, o reinicia la serie.\n\n"
             "Repite una toma solo si te distrajiste o falló el audio. Que Serena no se calle también es un resultado.")

    def __init__(self, root, loader=parada.load, scanner=cortes.scan, run=parada.measure):
        self.felt, self.options = {}, []
        super().__init__(root, loader, scanner, run)
        self.detail["height"] = self.LINES
        box = tk.Frame(root, bg=BG)
        box.pack(fill="x", after=self.guide)
        self.ask_in(box)
        self.refresh(self.state["text"] if self.job else "")

    def ask_in(self, box):
        """Las respuestas posibles, siempre a la vista."""
        self.ask = tk.Label(box, text="Al acabar cada toma, lo que oíste:", bg=BG, fg=NAVY, anchor="w", font=("Segoe UI", 10, "bold"))
        self.ask.grid(row=0, column=0, columnspan=3, sticky="w", pady=(4, 2))
        for i, text in enumerate(parada.FELT):
            # Sin foco de teclado: ASDF o la barra espaciadora no responden por la persona.
            option = tk.Button(box, text=text, command=lambda text=text: self.answer(text), takefocus=0, relief="flat", bg="white",
                               fg=GREEN, font=("Segoe UI", 10), pady=4)
            option.grid(row=1 + i // 3, column=i % 3, sticky="ew", padx=(0, 7), pady=2)
            box.columnconfigure(i % 3, weight=1, uniform="opciones")
            self.options.append(option)

    def offer(self, pending):
        for option in self.options:
            option["state"] = "normal" if pending else "disabled"

    @property
    def pending(self):
        """La última toma espera que la persona diga qué oyó."""
        last = len(self.history) - 1
        return last >= 2 and last not in self.felt and self.job is None and not self.unclosed

    def refresh(self, message=""):
        super().refresh(message)
        pending = self.pending
        self.offer(pending)
        if pending:
            last = len(self.history) - 1
            self.state["text"] = self.QUESTION
            self.count["text"] = f"Toma {last + 1} de {len(self.STEPS)} terminada    ·    {self.STEPS[last]}"
            self.guide["text"] = self.HINT
            self.listen["state"] = "disabled"

    def answer(self, text):
        """Lo oído. No abre el audio ni cambia lo registrado."""
        if self.pending:
            self.felt[len(self.history) - 1] = text
            self.refresh()

    def start(self):
        if not self.pending:
            super().start()

    def retry(self):
        super().retry()
        if self.job is None:
            self.felt.pop(len(self.history), None)
            self.refresh()

    def restart(self):
        super().restart()
        if not self.history:
            self.felt.clear()
            self.refresh()

    def summary(self):
        return parada.summary(self.history, self.felt, self.discarded, self.failures, self.redone, self.unclosed,
                              self.pending)

    def unusable(self, take):
        return not parada.valid(take)

    def result(self, step):
        return f"{parada.told(step, self.history[-1])}. Oíste: {self.felt.get(step, 'sin respuesta').lower()}"


if __name__ == "__main__":
    window = tk.Tk()
    Practica18B1(window)
    window.mainloop()
