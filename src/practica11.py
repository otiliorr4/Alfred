"""Ventana independiente para medir la espera hasta la salida de Serena."""
from functools import partial
import tkinter as tk

from alfred.voice import latencia
from alfred.voice.ensayo import load_small
from practica10 import Practica10


class Practica11(Practica10):
    number = "11"
    heading = "¿Cuánto tarda en responder?"
    subtitle = "Small + Serena    ·    5 tomas    ·    Sin internet, chat ni acciones"
    prompts = latencia.PROMPTS
    report = staticmethod(latencia.summary)
    trial_timeout = 120
    recap = "Las medianas excluyen la primera carga y las tomas que llegaron al límite."

    def __init__(self, root, loader=load_small, lab=None):
        self.lab = lab or latencia.Lab()
        super().__init__(root, loader, self.lab.measure)
        self.ok.configure(command=lambda: self.accept("fluida"))
        self.cut.configure(text="Aceptable", command=lambda: self.accept("aceptable"))
        self.unsure.configure(text="Lenta", command=lambda: self.accept("lenta"))

    def begin(self, loading=False):
        self.measure = partial(self.lab.measure, index=len(self.history))
        super().begin(loading)

    def refresh(self, status=""):
        super().refresh(status)
        self.ok["text"] = "Fluida"
        if not self.current and len(self.history) < len(self.prompts):
            self.question["text"] = "Valora la espera desde que terminas de hablar hasta que oyes a Serena."
            self.display("Pulsa F8 y espera «Habla ahora». Repite la misma pregunta en las cinco tomas.\n\n"
                         "Ajusta el volumen antes de empezar. Esc cancela la toma o detiene la voz. "
                         "Si Small se equivoca, valora igual la espera.")

    def show_result(self, result, prompt):
        self.bar["value"] = result.seconds
        self.state["text"] = "Micrófono cerrado    ·    " + ("Límite de 6 s" if result.limit else "Toma completa")
        self.display(f"Small oyó «{result.text}»\n\n"
                     f"Espera estimada hasta iniciar la salida    {result.wait:.2f} s\n"
                     f"Pausa y cierre {result.closing:.2f} s    ·    Small {result.whisper:.2f} s\n"
                     f"Carga {result.loading:.2f} s    ·    Síntesis {result.synthesis:.2f} s    ·    "
                     f"Salida {result.output:.2f} s")
        self.question["text"] = "¿Cómo sentiste la espera hasta oír a Serena?"


if __name__ == "__main__":
    window = tk.Tk()
    Practica11(window)
    window.mainloop()
