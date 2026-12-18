"""Práctica local de vocabulario, latencia y controles sin voz."""
import tkinter as tk
from tkinter import messagebox

from alfred.voice import ajustes
from alfred.voice.capture import capture
from alfred.voice.hashes import SMALL_FILES
from alfred.voice.medicion import SMALL
from alfred.voice.modelo import verify
from practica08 import Practica


class Practica09(Practica):
    number = "09"
    description = "Small en CPU    ·    Normal, Glosario y Rápido    ·    Solo transcribe"
    blocks = ajustes.BLOCKS
    names = tuple(ajustes.PROFILES)
    report = staticmethod(ajustes.summary)
    control = ajustes.CONTROL

    def __init__(self, root, record=capture, evaluate=ajustes.compare):
        super().__init__(root, record, evaluate)


def main():
    root = tk.Tk()
    root.withdraw()
    if not verify(SMALL, SMALL_FILES):
        messagebox.showerror("Alfred", "Revisa el modelo Small. Consulta docs/PRACTICA09.md.", parent=root)
        root.destroy()
        return
    Practica09(root)
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
