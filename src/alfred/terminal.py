"""Lectura y escritura en la terminal.

Pegar varias líneas equivale a pulsar Enter varias veces. Sin cuidado, cada una sería un mensaje
y una línea «sí» podría autorizar una acción. Aquí se unen en un solo mensaje y una pregunta solo
acepta lo que se teclea después de mostrarla.
"""

import sys
import time

PASTE_GAP = 0.06  # Segundos sin teclas para considerar terminado un pegado
BLOCK = '"""'

if sys.platform == "win32":
    import msvcrt

    def _pending(gap: float) -> bool:
        end = time.monotonic() + gap
        while not msvcrt.kbhit():
            if time.monotonic() >= end:
                return False
            time.sleep(0.005)
        return True

    def _discard():
        while _pending(PASTE_GAP):
            msvcrt.getwch()

else:
    import select
    import termios

    def _pending(gap: float) -> bool:
        return bool(select.select([sys.stdin], [], [], gap)[0])

    def _discard():
        while True:
            termios.tcflush(sys.stdin, termios.TCIFLUSH)
            if not _pending(PASTE_GAP):
                return


class Terminal:
    def __init__(self):
        self.interactive = sys.stdin is not None and sys.stdin.isatty()
        self._status = 0

    def read_message(self, prompt: str) -> str:
        """Un mensaje completo: una línea, varias pegadas o un bloque entre comillas triples."""
        self._clear_status()
        line = input(prompt)
        if line.strip() == BLOCK:
            lines = []
            while (line := input()).strip() != BLOCK:
                lines.append(line)
            return "\n".join(lines)
        lines = [line]
        while self.interactive and _pending(PASTE_GAP):
            lines.append(input())
        return "\n".join(lines)

    def read_answer(self, prompt: str) -> str | None:
        """Una línea tecleada tras la pregunta, o None si no hay una persona que la escriba."""
        if not self.interactive:
            return None
        self._clear_status()
        _discard()
        answer = input(prompt)
        if _pending(PASTE_GAP):
            _discard()
            return None
        return answer.strip()

    def write(self, text: str):
        self._clear_status()
        print(text)

    def status(self, text: str):
        """Línea pasajera que desaparece con la siguiente lectura o escritura."""
        if self.interactive:
            self._clear_status()
            print(text, end="", flush=True)
            self._status = len(text)

    def _clear_status(self):
        if self._status:
            print("\r" + " " * self._status + "\r", end="", flush=True)
            self._status = 0
