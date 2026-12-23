"""Ventana de la práctica 18A.3. Compara cuatro formas de detectar a alguien que habla mientras suena Serena."""
import tkinter as tk

from alfred.voice import cortes, eco
from alfred.voice import intervencion as lab
from alfred.voice.intervencion import ALONE, CALIBRATION, KEYS, MIXED, REFERENCE, SOFT, SPEAK, TYPE, VOICE
from practica18a2 import Practica18A2

QUIET = "Guarda silencio y no teclees hasta que el micrófono se cierre."
GUIDES = {CALIBRATION: QUIET, REFERENCE: QUIET, ALONE: QUIET,
          VOICE: "Espera «HABLA» y di «Alfred, espera» una vez, con tu voz normal. Luego guarda silencio.",
          SOFT: "Espera «HABLA» y di «Alfred, espera» una vez, en voz baja pero sin susurrar. Luego guarda silencio.",
          KEYS: "Espera «TECLEA» y teclea ASDF a tu ritmo, sin hablar, hasta que el micrófono se cierre.",
          MIXED: "Espera «TECLEA» y teclea ASDF sin parar. Al ver «HABLA» di «Alfred, espera» con voz normal y sigue "
                 "tecleando hasta que el micrófono se cierre."}
SHOWN = {(VOICE, SPEAK): "HABLA    ·    Di «Alfred, espera»", (SOFT, SPEAK): "HABLA    ·    Di «Alfred, espera» en voz baja",
         (KEYS, TYPE): "TECLEA    ·    ASDF hasta el final", (MIXED, TYPE): "TECLEA    ·    ASDF sin parar",
         (MIXED, SPEAK): "HABLA    ·    Di «Alfred, espera» y sigue tecleando"}


class Practica18A3(Practica18A2):
    NAME = "18A.3"
    HEADING = "¿Se te detecta mientras habla Serena?"
    NOTE = "Diecisiete tomas. Aquí nada interrumpe a Serena, también cuando se te detecta."
    STEPS, DONE = lab.STEPS, "Diecisiete de diecisiete"
    LIMIT = 24
    GUIDES, SHOWN = GUIDES, SHOWN  # Qué hacer en cada toma y qué pone en pantalla cada señal.
    MARKS = lab.Marks
    INTRO = ("Buscamos una forma de notar que hablas mientras suena Serena, sin confundirte con sus bocinas ni con el "
             "teclado. Serena siempre termina la frase. Eso no es un fallo.\n\n"
             "Son 17 tomas de unos once segundos. Las dos primeras preparan la medición en silencio. Después hay tres "
             "rondas de cinco: silencio, voz normal, voz suave, teclado, y teclado con voz. Antes de cada una lees qué "
             "hacer. Reacciona al ver la señal, no antes.\n\n"
             "Elige el micrófono USB y las bocinas y pon en Windows un volumen algo mayor de lo habitual. Después no "
             "cambies el volumen, el sitio ni los equipos. Si lo haces, reinicia la serie.\n\n"
             "Los resultados aparecen al final. Repite una toma solo si te distrajiste.")

    def __init__(self, root, loader=lab.load, scanner=cortes.scan, run=lab.measure):
        self.marks, self.redone = None, []
        super().__init__(root, loader, scanner, run)

    def advice(self, step):
        first = self.history[0].calibration if self.history else None
        if step == 1 and first.original - first.background < eco.HEADROOM + eco.BETTER:
            return ("Serena se oye poco en el micrófono y la resta apenas se notará. Si puedes, reinicia la serie con más "
                    "volumen. " + QUIET)
        return self.GUIDES[self.STEPS[step]]

    def summary(self):
        return lab.summary(self.history, self.discarded, self.failures, self.redone)

    def report(self):
        """Sin resultados hasta el final, para que no influyan en cómo se habla ni en qué se repite."""
        if not self.history or len(self.history) == len(self.STEPS):
            return super().report()
        takes = self.history[2:]
        text = ("Tomas registradas:\n" + "\n".join(f"{i} · {s}" for i, (s, _) in enumerate(zip(self.STEPS, self.history), 1))
                + "\n\nLos resultados aparecen al final, para que no influyan en las tomas que faltan.")
        blind = sum(self.unusable(t) for t in takes)
        if blind:
            text += (f"\n\nNo se pudieron evaluar del todo: {blind}. Quedan anotadas y no hay que repetirlas. Si pasa más de "
                     "una vez, copia el resumen y avisa antes de seguir.")
        return text

    def unusable(self, take):
        return lab._blind(take) is not None

    def result(self, step):
        """Lo que consta de la última toma si se repite."""
        return lab.outcome(step, self.history[-1], lab.CANDIDATE)

    def action(self, notify):
        voice, chosen, run, step = self.clip, self.chosen, self.run, len(self.history)
        prepared, marks = tuple(self.history[:2]), self.MARKS()
        self.marks = marks
        return lambda token: run(voice, step, chosen, prepared, marks, token, lambda phase: notify(token, phase))

    def retry(self):
        if len(self.history) > 2 and not self.job:
            step = len(self.history) - 1
            self.redone.append((step, self.result(step)))
        super().retry()

    def restart(self):
        super().restart()
        if not self.history:
            self.redone.clear()
            self.refresh()

    def phase(self, value, now):
        if self.job.is_set():
            return
        step = self.STEPS[len(self.history)]
        if value in (TYPE, SPEAK):
            self.playing = self.playing or now
            self.state["text"] = self.SHOWN[step, value]
            self.root.update_idletasks()  # Se anota cuando ya está pintada.
            self.marks.show(value)
            return
        super().phase(value, now)
        if value == "playing" and any(step == s for s, _ in self.SHOWN):
            self.state["text"] = "Espera la señal en silencio…"


if __name__ == "__main__":
    window = tk.Tk()
    Practica18A3(window)
    window.mainloop()
