"""Ventana de la práctica 17. La conversación sigue sin repetir el nombre, si se elige al empezar."""
from functools import partial
import sys
import tkinter as tk

from alfred.voice import continua
from alfred.voice.continua import FOLLOW, FOLLOWUPS
from practica16b import GREEN, INK, PAPER, RED, STAGES, Practica16B

FOLLOW_TEXT = (
    f"Tras cada respuesta hablada volveré a abrir el micrófono para que sigas sin decir «Alfred». "
    f"Tendrás {FOLLOW} segundos para empezar a hablar, hasta {FOLLOWUPS} veces por llamada. Cualquier voz "
    "cercana en ese momento, también la de otra persona, puede transcribirse y enviarse como pregunta, con "
    "el permiso de esta ventana. Solo vale para esta sesión."
)


class Practica17(Practica16B):
    title = "Alfred   ·   Práctica 17"
    header = "Alfred    /    17    ·    Conversación continua"
    intro = ("La voz se procesa en este equipo. Lo que preguntes se envía a OpenAI como texto, tras tu "
             "permiso, y puede generar costes.")
    stages = {
        **STAGES,
        "nombre": ("Di «Alfred»", "El micrófono sigue abierto para oír tu llamada. F9 pregunta sin decir el nombre."),
        "seguimiento": ("Puedes seguir hablando", f"Empieza en los próximos {FOLLOW} s, sin decir el nombre."),
    }

    def __init__(self, root, loader=continua.load, simulated=False):
        self.simulated, self.follow, self.choosing = simulated, False, False
        if simulated:
            self.header += "    ·    SIMULACIÓN"
            self.intro = ("Simulación: las respuestas son fijas y no se consulta a OpenAI. La voz se procesa "
                          "en este equipo.")
        super().__init__(root, loader)
        self.history = type(self.history)(maxlen=60)  # Bloques e intercambios de varias sesiones.
        self.choice = tk.Frame(root, bg="white", padx=12, pady=10)
        tk.Label(self.choice, text="¿Seguir la conversación sin repetir el nombre?", bg="white", fg=GREEN,
                 font=("Segoe UI", 11, "bold"), anchor="w").pack(fill="x")
        tk.Label(self.choice, text=FOLLOW_TEXT, bg="white", fg=INK, font=("Segoe UI", 10), wraplength=620,
                 justify="left", anchor="w").pack(fill="x", pady=4)
        buttons = tk.Frame(self.choice, bg="white")
        buttons.pack(fill="x", pady=(4, 0))

        def button(text, follow, color, ink):
            widget = tk.Button(buttons, text=text, bg=color, fg=ink, relief="flat", padx=12, pady=7,
                               cursor="hand2", font=("Segoe UI", 10, "bold"), command=lambda: self.choose(follow))
            widget.pack(side="left", padx=(0, 8))
            return widget

        self.only_name = button("Solo con el nombre", False, PAPER, INK)
        self.with_follow = button("Activar el seguimiento", True, GREEN, "white")

    def controls(self):
        super().controls()
        if self.choosing:
            self.begin["state"] = "disabled"

    # Sesión

    def start(self):
        """Con los modelos cargados, F8 primero pregunta por el seguimiento. El micrófono sigue cerrado."""
        if self.engine is None or self.closed or self.job or self.blocked:
            return super().start()
        if self.choosing:
            return
        self.choosing = True
        self.choice.pack(fill="x", pady=(0, 6), before=self.actions)
        self.show("Elige cómo seguir", "El micrófono sigue cerrado hasta que elijas.")
        self.only_name.focus_set()
        self.controls()

    def choose(self, follow):
        if not self.choosing:
            return
        self.hide_choice()
        self.follow = self.engine.follow = follow
        super().start()
        self.status["text"] = ("Seguimiento activado en esta sesión." if follow else
                               "Seguimiento desactivado. Cada pregunta empieza con «Alfred» o F9.")

    def hide_choice(self):
        self.choosing = False
        self.choice.pack_forget()
        self.root.focus_set()

    def cancel(self):
        if self.choosing:
            self.hide_choice()
            self.show("Listo para empezar", "Pulsa F8 una vez y espera «Di Alfred».")
            self.controls()
        super().cancel()

    def finish(self, prompt, hint=""):
        self.follow = False
        if self.engine is not None:
            self.engine.follow = False  # Otra sesión vuelve a preguntar.
        super().finish(prompt, hint)

    def ask(self, ticket):
        super().ask(ticket)
        self.question["text"] += ("\n\nVale para esta pregunta y las siguientes de esta ventana"
                                  + (", también las que hagas sin decir «Alfred»." if self.follow else "."))

    def progress(self, key, value):
        if key == "window":
            if self.prompt["text"] == self.stages["seguimiento"][0]:
                self.hint["text"] = f"Empieza en {value:.0f} s, sin decir el nombre. Si no, vuelvo a esperar «Alfred»."
        elif key == "block":
            self.history.append(value)
            if value.end not in continua.ENDS:
                self.append("Tiempos", f"Vuelvo a esperar «Alfred» · {value.end}")
        elif key == "exchange" and value.follow and value.total is not None:
            self.history.append(value)
            self.append("Tiempos", f"Continuación · respuesta en {value.total:.1f} s")
        else:
            super().progress(key, value)

    def summarize(self):
        return continua.summary(self.history, self.engine.rejected, self.engine.session.assistant.totals,
                                self.simulated)


if __name__ == "__main__":
    simulated = "--simulado" in sys.argv[1:]
    window = tk.Tk()
    Practica17(window, partial(continua.load, simulated=simulated), simulated)
    window.mainloop()
