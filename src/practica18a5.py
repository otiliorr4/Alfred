"""Ventana de la práctica 18A.5. Observa en vivo cuándo se habría interrumpido a Serena, sin interrumpirla."""
import tkinter as tk

from alfred.voice import cortes
from alfred.voice import observacion as obs
from alfred.voice.intervencion import SPEAK
from alfred.voice.observacion import ALIGNING, DETECTED, FINISHED, LATER, LISTENING, START, WAITING
from practica18a import GOLD, MINT, NAVY
from practica18a3 import GUIDES, SHOWN, Practica18A3

UNUSED = "No participa en esta toma"
CORAL = "#ffb3a7"
# Símbolo y color de cada estado. Lo que no está aquí es un fallo. El texto basta por sí solo.
LOOKS = {UNUSED: ("○", "#9fb3bd"), WAITING: ("○", "#9fb3bd"), ALIGNING: ("◌", "white"), LISTENING: ("●", MINT),
         FINISHED: ("○", MINT), DETECTED: ("◆", GOLD)}


class Practica18A5(Practica18A3):
    NAME = "18A.5"
    HEADING = "¿Cuándo te habría oído Alfred?"
    NOTE = "Catorce tomas. Serena siempre termina, también cuando se te detecta."
    STEPS, DONE = obs.STEPS, "Catorce de catorce"
    ROUTES = tuple(obs.ROUTES)
    MARKS = obs.Marks
    GUIDES = GUIDES | {
        START: "Esta vez la señal sale nada más empezar Serena. Al ver «HABLA» di «Alfred, espera» una vez, con voz normal. "
               "Luego guarda silencio.",
        LATER: "Esta vez la señal sale muy pronto. Al ver «HABLA» di «Alfred, espera» una vez, con voz normal. Luego guarda "
               "silencio."}
    SHOWN = SHOWN | {(step, SPEAK): "HABLA    ·    Di «Alfred, espera»" for step in (START, LATER)}
    INTRO = ("Dos detectores escuchan a la vez mientras habla Serena. El de 300 ms empieza antes y el de 1.5 s sirve de "
             "comparación. Verás en directo cuándo habría reaccionado cada uno, pero Serena nunca se detiene.\n\n"
             "Son 14 tomas de unos once segundos. Las dos primeras preparan la medición en silencio. Después hay dos rondas "
             "de cinco: silencio, voz normal, voz suave, teclado, y teclado con voz. En las dos últimas hablas casi al "
             "principio. Antes de cada toma lees qué hacer. Sigue la señal grande, no los dos avisos pequeños.\n\n"
             "Elige el micrófono USB y las bocinas y pon en Windows un volumen algo mayor de lo habitual. Después no cambies "
             "el volumen, el sitio ni los equipos. Si lo haces, reinicia la serie.\n\n"
             "Repite una toma solo si te distrajiste o falló el audio. Que no se te detecte también es un resultado. El "
             "balance aparece al final.")

    def __init__(self, root, loader=obs.load, scanner=cortes.scan, run=obs.measure):
        self.lights, self.unclosed = {}, False
        super().__init__(root, loader, scanner, run)
        row = tk.Frame(self.count.master, bg=NAVY)
        row.pack(fill="x", pady=3, before=self.bar)
        for name in self.ROUTES:
            self.lights[name] = tk.Label(row, bg=NAVY, anchor="w", width=34, font=("Segoe UI", 11, "bold"))
            self.lights[name].pack(side="left")
        self.rest()

    def light(self, name, state):
        mark, color = LOOKS.get(state, ("▲", CORAL))
        self.lights[name].configure(text=f"{mark}  {name}  ·  {state}", fg=color)

    def rest(self):
        """Los detectores solo trabajan durante una toma, y no en las dos de preparación."""
        for name in self.lights:
            self.light(name, UNUSED if len(self.history) < 2 else WAITING)

    def refresh(self, message=""):
        super().refresh(message)
        self.rest()
        if self.unclosed:
            self.mic.configure(text="●   CIERRE SIN CONFIRMAR", fg=GOLD)
            self.state["text"] = "No puedo abrir otra toma"
            self.guide["text"] = ("El sistema no confirmó que el micrófono se cerrara. Pulsa «Copiar resumen», cierra la práctica "
                                  "y vuelve a abrirla para empezar otra serie. Comprueba el indicador de micrófono de Windows.")
            for widget in (self.listen, self.stop, self.repeat, self.again, self.update, self.source, self.dest):
                widget["state"] = "disabled"

    def start(self):
        """Nada de lo que puede hacer la ventana confirma después un cierre fallido. Solo salir libera el audio con certeza."""
        if not self.unclosed:
            super().start()

    @property
    def reportable(self):
        return super().reportable or self.unclosed

    def summary(self):
        return obs.summary(self.history, self.discarded, self.failures, self.redone, self.unclosed)

    def unusable(self, take):
        return not obs.valid(take)

    def result(self, step):
        return "; ".join(f"{name}, {obs.outcome(step, self.history[-1], name)}" for name in obs.ROUTES)

    def phase(self, value, now):
        if value == "unclosed":  # Importa también si se canceló.
            self.unclosed = True
            self.mic.configure(text="●   CIERRE SIN CONFIRMAR", fg=GOLD)
        elif isinstance(value, tuple):
            _, name, state = value
            if self.job.is_set():
                return
            self.light(name, state)
            if state == DETECTED:
                self.root.update_idletasks()  # Se anota cuando ya está pintada.
                self.marks.light(name)
        else:
            super().phase(value, now)


if __name__ == "__main__":
    window = tk.Tk()
    Practica18A5(window)
    window.mainloop()
