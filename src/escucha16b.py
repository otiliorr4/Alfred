"""Escucha breve de la 16B. Textos fijos leídos por Serena, sin micrófono, OpenAI ni archivos."""
from threading import Event

import numpy as np

from alfred.voice.conversacion import Conversation
from alfred.voice.respuesta import spoken
from alfred.voice.serena import motor, reproducir

FASTER = 1.12  # El ritmo habitual es 1.05. Un 7 % más rápido.
ONE = "El sensor ya está en su sitio. Ahora podemos revisar la gráfica y comparar las dos mediciones."
TWO = ("Veamos si el sensor responde de forma estable cuando el motor empieza a girar. "
       "Ahora podemos revisar la gráfica y comparar las dos mediciones.")
THREE = ("La señal sube rápido y luego se estabiliza en el valor que esperabas ver desde el principio. "
         "No cambies todavía la parte integral, porque ahora mismo no hace falta. "
         "Mide otra vez con el motor frío, anota el resultado y compáralo con el de ayer por la tarde.")
PACE = "El sensor recibe 5 V y mide 25 °C. Si llega a 2.75 V, baja la ganancia a la mitad."


class Paced:
    """La misma voz con otro ritmo, solo para esta comparación."""
    def __init__(self, voice, speed):
        self.voice, self.speed, self.hz = voice, speed, voice.hz

    def render(self, phrase, rng, *, cancel):
        return self.voice.render(phrase, rng, cancel=cancel, speed=self.speed)


def run(voice, *, play=reproducir, wait=input, say=print):
    cancel = Event()

    def read(speaker, text):
        _, joins = Conversation(None, speaker, None, None, play=play)._speak(spoken(text)[0], cancel,
                                                                             lambda *_: None)
        return " y ".join(f"{join.silence:.2f}" for join in joins)

    try:
        for title, text in (("Un tramo", ONE), ("Dos tramos", TWO), ("Tres tramos", THREE)):
            wait(f"\n{title}. Pulsa Intro para oírlo. ")
            silence = read(voice, text)
            say(f"Silencio estimado entre tramos · {silence} s" if silence else "Sin cambios de tramo")
        wait("\nAhora el mismo texto con dos ritmos. Fíjate en las cifras. Intro para el ritmo A. ")
        read(voice, PACE)
        wait("Intro para el ritmo B. ")
        read(Paced(voice, FASTER), PACE)
        say("\nA es el habitual y B es un 7 % más rápido. ¿Cuál prefieres? ¿Entendiste las cifras en los dos?")
    except KeyboardInterrupt:
        cancel.set()
        say("\nEscucha detenida.")


if __name__ == "__main__":
    print("Preparando a Serena…")
    serena = motor()
    serena.render("Prueba de sonido.", np.random.default_rng(1), cancel=Event())  # La primera síntesis tarda más.
    print("Son unos dos minutos. Ctrl+C detiene la escucha.")
    run(serena)
