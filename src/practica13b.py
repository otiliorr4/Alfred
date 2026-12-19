"""Tres criterios sobre cada toma de la práctica 13. Sin cortes físicos."""
import tkinter as tk

from alfred.voice import filtro_voz
from practica13 import Practica13


class Practica13B(Practica13):
    number = "13B"
    heading = "Cortes simulados · Serena siempre termina"
    report = staticmethod(filtro_voz.summary)
    instructions = ("Cinco tomas. Serena terminará la frase en todas.\n\n"
                    "Comparamos el nivel original, el nivel más un detector de voz (VAD) y ocho tramas seguidas. "
                    "La entrada se analiza en memoria al cerrar el micrófono. No se transcribe.\n\n"
                    "Espera «AHORA» para hablar o teclear en las últimas tres tomas.")

    def __init__(self, root, loader=filtro_voz.prepare, run=filtro_voz.measure):
        super().__init__(root, loader, run)
        self.detail.configure(height=13)


if __name__ == "__main__":
    window = tk.Tk()
    Practica13B(window)
    window.mainloop()
