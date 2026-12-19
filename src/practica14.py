"""Prueba guiada de llamada por nombre. F8 por toma, sin escucha en segundo plano."""
import tkinter as tk

from alfred.voice import llamada
from alfred.voice.ensayo import load_small
from practica10 import Practica10, GREEN, NAVY, RED, WHITE


class Practica14(Practica10):
    number = "14"
    heading = "¿Me llamaste?"
    subtitle = "Small local    ·    Solo «Alfred»    ·    Sin chat, acciones ni escucha permanente"
    prompts = llamada.PROMPTS
    report = staticmethod(llamada.summary)
    rate_cut = False
    recap = "Los tiempos corresponden a la grabación y al reconocimiento local."

    def __init__(self, root, loader=load_small, measure=llamada.measure):
        super().__init__(root, loader, measure)
        self.output.configure(height=10)

    def refresh(self, status=""):
        self.phrase.configure(fg=WHITE)
        self.output.configure(fg=NAVY)
        super().refresh(status)
        if not self.current and len(self.history) < len(self.prompts):
            cue = self.prompts[len(self.history)].control or "Habla ahora"
            self.question["text"] = "Una toma por F8. El micrófono se cierra antes de analizar."
            self.display(f"Espera «{cue}» después de pulsar F8.\n\n"
                         "Solo una llamada con el nombre aislado debería encender el indicador. "
                         "La prueba no responde en voz alta ni recibe instrucciones.\n\n"
                         "Conserva los errores. Repite solo si hubo una distracción o leíste otra frase.")

    def show_result(self, result, prompt):
        self.bar["value"] = result.seconds
        self.state["text"] = "Micrófono cerrado    ·    " + llamada.verdict(result, prompt)
        self.phrase.configure(text="●   Nombre detectado" if result.detected else "○   Sin activación",
                              fg="#9ef4d3" if result.detected else WHITE)
        correct = result.detected == prompt.expected
        self.output.configure(fg=GREEN if correct else RED)
        calc = "omitido" if result.calculation is None else f"{result.calculation:.2f} s"
        self.display(f"Toma    ·    {prompt.phrase}\nResultado    ·    {result.decision.value}\n"
                     f"Escucha    ·    {result.seconds:.2f} s\nCálculo    ·    {calc}")
        self.question["text"] = "Pulsa «Continuar» aunque Alfred haya fallado."


if __name__ == "__main__":
    window = tk.Tk()
    Practica14(window)
    window.mainloop()
