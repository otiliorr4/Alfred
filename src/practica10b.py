"""Práctica 10B. Una grabación por frase y cuatro cierres simulados."""
import tkinter as tk

from alfred.voice import pausas
from alfred.voice.ensayo import load_small
from alfred.voice.final_frase import MAX_SECONDS
from practica10 import Practica10


class Practica10B(Practica10):
    number = "10B"
    prompts = pausas.PROMPTS
    report = staticmethod(pausas.summary)
    heading = "¿Cuánta pausa necesitas?"
    subtitle = "Grabación fija de 6 s    ·    Cuatro cierres simulados    ·    Small local"
    rate_cut = False
    recap = "Los números entre corchetes identifican tomas, salvo en tiempos y errores."

    def __init__(self, root, loader=load_small, measure=pausas.measure):
        super().__init__(root, loader, measure)
        self.output.configure(height=9)

    def show_result(self, result, prompt):
        self.bar["value"] = MAX_SECONDS
        self.state["text"] = "Micrófono cerrado    ·    Resultado de la comparación"
        lines = []
        for ms in pausas.OPTIONS:
            row = result[ms]
            text = row.text or ("Sin actividad" if row.reason == "sin actividad" else "Sin texto claro")
            mark = " *" if row.posterior else ""
            lines.append(f"{pausas.label(ms):<12}  {row.seconds:.2f} s{mark}    {text}")
        self.display("\n".join(lines))
        self.guide["text"] = ("* Hubo actividad después del cierre simulado. Puede ser voz o ruido. "
                              "La referencia deja pasar toda la frase dentro de los seis segundos.")
        self.question["text"] = "Pulsa «Continuar» aunque algún ajuste se haya equivocado."


def main():
    root = tk.Tk()
    Practica10B(root)
    root.mainloop()


if __name__ == "__main__":
    main()
