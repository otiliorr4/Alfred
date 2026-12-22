"""Ventana de la práctica 18A.2. Mide cuánto eco de Serena se puede restar del micrófono."""
from math import ceil
import tkinter as tk

from alfred.voice import cortes, eco
from practica18a import MINT, Practica18A


class Practica18A2(Practica18A):
    NAME = "18A.2"
    HEADING = "¿Cuánto eco de Serena podemos reducir?"
    NOTE = "Tres tomas en silencio. Aquí nada interrumpe a Serena."
    PRIVACY = ("El micrófono se abre solo en cada toma. El sonido queda en la memoria de este equipo hasta que "
               "termina el análisis o se cancela, y se borra. No se guarda en disco, no se transcribe y no sale de aquí.")
    STEPS, DONE = eco.STEPS, "Tres de tres"
    INTRO = ("Alfred sabe exactamente qué reproduce. Aquí medimos cuánto de ese sonido puede restar de lo que oye tu "
             "micrófono, también al volver a abrir el audio y con una frase distinta.\n\n"
             "Son tres tomas de unos ocho segundos. Tú solo guardas silencio, sin teclear ni mover nada. La primera "
             "ajusta la resta. Las otras dos la ponen a prueba sin cambiarla.\n\n"
             "Elige el micrófono USB y las bocinas, y pon en Windows un volumen algo mayor de lo habitual, sin que "
             "moleste: si Serena casi no llega al micrófono no se puede medir. Después no lo muevas, ni cambies de "
             "sitio. Repite una toma solo si hubo una distracción.")
    ADVICE = "Guarda silencio y no teclees hasta que el micrófono se cierre."

    def __init__(self, root, loader=eco.load, scanner=cortes.scan, run=eco.measure):
        self.failures = []
        super().__init__(root, loader, scanner, run)

    def advice(self, step):
        first = self.history[0] if self.history else None
        if step == 1 and first.original - first.background < eco.HEADROOM + eco.BETTER:
            return ("Serena se oye poco en el micrófono y la reducción visible será pequeña. Si puedes, reinicia la serie "
                    "con más volumen. " + self.ADVICE)
        return self.ADVICE

    def summary(self):
        return eco.summary(self.history, self.discarded, self.failures)

    @property
    def reportable(self):
        """Un fallo también se puede copiar. Si Serena no llega al micrófono, ese es el resultado."""
        return bool(self.history or self.failures)

    def action(self, notify):
        voice, chosen, run, step = self.clip, self.chosen, self.run, len(self.history)
        model = self.history[0].model if self.history else None
        return lambda token: run(voice, step, chosen, model, token, lambda phase: notify(token, phase))

    def failed(self, message):
        self.failures.append((len(self.history), message))

    def restart(self):
        confirmed = self.sure
        super().restart()
        if confirmed and not self.history:
            self.failures.clear()
            self.refresh()

    def phase(self, value, now):
        if self.job.is_set():
            return
        if value == "analysis":
            self.playing = None
            self.mic.configure(text="●   MICRÓFONO CERRADO", fg=MINT)
            self.state["text"] = "Analizando…"
            self.count["text"] = f"Toma {len(self.history) + 1} de {len(self.STEPS)}    ·    {self.STEPS[len(self.history)]}"
        elif value == "background":
            self.state["text"] = "Guarda silencio…"
        elif self.playing is None:
            self.playing = now
            self.state["text"] = "Escucha a Serena en silencio…"

    def tick(self, now):
        if self.playing is None or not self.job or self.job.is_set():
            return
        step = len(self.history)
        left = max(0, ceil(self.clip.seconds(step) - (now - self.playing)))
        self.count["text"] = f"Toma {step + 1} de {len(self.STEPS)}    ·    {self.STEPS[step]}    ·    Quedan {left} s"


if __name__ == "__main__":
    window = tk.Tk()
    Practica18A2(window)
    window.mainloop()
