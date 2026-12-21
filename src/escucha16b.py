"""Escucha breve de la 16B. Textos fijos leídos por Serena, sin micrófono, OpenAI ni archivos."""
import sys
from threading import Event

import numpy as np

from alfred.voice.conversacion import SPEED, Conversation, Paced
from alfred.voice.respuesta import spoken
from alfred.voice.serena import motor, reproducir

PACES = (("A, el ritmo anterior", 1.05), ("el ritmo actual de la 16B", SPEED), ("B, el más rápido", 1.12))
ONE = "El sensor ya está en su sitio. Ahora podemos revisar la gráfica y comparar las dos mediciones."
TWO = ("Veamos si el sensor responde de forma estable cuando el motor empieza a girar. "
       "Ahora podemos revisar la gráfica y comparar las dos mediciones.")
THREE = ("La señal sube rápido y luego se estabiliza en el valor que esperabas ver desde el principio. "
         "No cambies todavía la parte integral, porque ahora mismo no hace falta. "
         "Mide otra vez con el motor frío, anota el resultado y compáralo con el de ayer por la tarde.")
PACE = "El sensor recibe 5 V y mide 25 °C. Si llega a 2.75 V, baja Kp a la mitad."
GAINS = ("Las tres ganancias son Kp, Ki y Kd.", "No subas Ki. Mantén Kd.", "Primero Kd, luego Ki y al final Kp.")


def run(voice, *, play=reproducir, wait=input, say=print, gains_only=False):
    """voice es el motor de Serena sin ritmo propio."""
    cancel = Event()
    usual = Paced(voice)

    def read(speaker, text):
        _, joins = Conversation(None, speaker, None, None, play=play)._speak(spoken(text)[0], cancel,
                                                                             lambda *_: None)
        return " y ".join(f"{join.silence:.2f}" for join in joins)

    try:
        wait("\nGanancias del PID. Tres frases. Pulsa Intro para oírlas. ")
        for text in GAINS:
            say("   " + text)
            read(usual, text)
        say("¿Oíste las tres ganancias completas, distintas y en este orden?")
        if gains_only:
            return
        for title, text in (("Un tramo", ONE), ("Dos tramos", TWO), ("Tres tramos", THREE)):
            wait(f"\n{title}. Pulsa Intro para oírlo. ")
            silence = read(usual, text)
            say(f"Silencio estimado entre tramos · {silence} s" if silence else "Sin cambios de tramo")
        wait("\nEl mismo texto con tres ritmos. Fíjate en las cifras. Pulsa Intro. ")
        for title, speed in PACES:
            say(f"   {title} · {speed:.2f}")
            read(Paced(voice, speed), PACE)
        say("\n¿El ritmo actual te resulta cómodo? ¿Entendiste las cifras en los tres?")
    except KeyboardInterrupt:
        cancel.set()
        say("\nEscucha detenida.")


if __name__ == "__main__":
    print("Preparando a Serena…")
    serena = motor()
    serena.render("Prueba de sonido.", np.random.default_rng(1), cancel=Event())  # La primera síntesis tarda más.
    pid = sys.argv[1:] == ["pid"]
    print("Menos de un minuto." if pid else "Son unos dos minutos.", "Ctrl+C detiene la escucha.")
    run(serena, gains_only=pid)
