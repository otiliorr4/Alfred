"""La terminal real: una seudoterminal en Linux o macOS y una consola nueva en Windows.

Las teclas se envían de verdad. Es la única forma de saber si un texto pegado puede contestar
una pregunta de permiso.
"""

import json
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from alfred import terminal
from alfred.terminal import Terminal

SRC = str(Path(__file__).resolve().parents[1] / "src")

# Se ejecuta dentro de la consola de prueba. `type_text` depende de la plataforma.
SCRIPT = """
import json, sys, threading, time
sys.path.insert(0, sys.argv[1])
from alfred.terminal import Terminal
{typing}
t = Terminal()
out = {{"interactive": t.interactive}}
def later(text, delay):
    threading.Timer(delay, type_text, [text]).start()

later("uno\\rdos\\r\\rCONFIRMAR\\r", 0.5)
out["pasted"] = t.read_message("mensaje> ")

later("sola\\r", 0.3)
out["single"] = t.read_message("mensaje> ")

type_text("s\\rCONFIRMAR\\r")     # Escrito o pegado antes de que aparezca la pregunta
time.sleep(0.3)
later("no\\r", 0.6)
out["typed_before"] = t.read_answer("pregunta> ")

later("s\\ry algo más\\r", 0.5)   # Pegado de varias líneas sobre la pregunta
out["pasted_answer"] = t.read_answer("pregunta> ")

later("luego\\r", 0.5)            # El resto de ese pegado tampoco se convierte en mensaje
out["after_paste"] = t.read_message("mensaje> ")

later("s\\r", 0.5)
out["answer"] = t.read_answer("pregunta> ")

later('\\"\\"\\"\\r', 0.3); later("a\\r", 0.6); later("b\\r", 0.9); later('\\"\\"\\"\\r', 1.2)
out["block"] = t.read_message("mensaje> ")

import socket                     # Ctrl+C mientras el modelo no contesta: lectura de red bloqueada
from alfred.agent import AlfredAgent
class Stuck:
    def complete(self, *args):
        ends = socket.socketpair()
        ends[0].recv(1)
threading.Timer(0.5, press_ctrl_c).start()
started = time.monotonic()
try:
    AlfredAgent(Stuck(), {{}}, lambda action: True).run("hola")
except KeyboardInterrupt:
    out["ctrl_c_is_immediate"] = time.monotonic() - started < 3

with open(sys.argv[2], "w", encoding="utf-8") as f:
    json.dump(out, f)
"""

POSIX_TYPING = """
import os, signal
def press_ctrl_c():
    os.kill(os.getpid(), signal.SIGINT)
def type_text(text):
    with open(sys.argv[3], "ab", buffering=0) as keys:   # El padre lo reenvía al teclado simulado
        keys.write(text.encode())
"""

WINDOWS_TYPING = """
import ctypes
from ctypes import wintypes
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.GetStdHandle.restype = wintypes.HANDLE
class Key(ctypes.Structure):
    _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD), ("code", wintypes.WORD),
                ("scan", wintypes.WORD), ("char", wintypes.WCHAR), ("state", wintypes.DWORD)]
class Record(ctypes.Structure):
    _fields_ = [("type", wintypes.WORD), ("key", Key)]
kernel32.WriteConsoleInputW.argtypes = [
    wintypes.HANDLE, ctypes.POINTER(Record), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
def press_ctrl_c():
    kernel32.SetConsoleCtrlHandler(None, False)   # Por si el proceso padre la tenía desactivada
    if not kernel32.GenerateConsoleCtrlEvent(0, 0):
        raise ctypes.WinError(ctypes.get_last_error())
def type_text(text):
    records = [Record(1, Key(down, 1, 13 if c == "\\r" else 0, 0, c, 0)) for c in text for down in (1, 0)]
    sent = wintypes.DWORD()
    if not kernel32.WriteConsoleInputW(
        kernel32.GetStdHandle(wintypes.DWORD(-10).value), (Record * len(records))(*records), len(records), sent
    ):
        raise ctypes.WinError(ctypes.get_last_error())
"""


def run_in_console(tmp_path):
    script, result = tmp_path / "script.py", tmp_path / "result.json"
    windows = sys.platform == "win32"
    script.write_text(
        textwrap.dedent(SCRIPT).format(typing=WINDOWS_TYPING if windows else POSIX_TYPING), encoding="utf-8"
    )
    command = [sys.executable, "-X", "utf8", str(script), SRC, str(result)]
    if windows:
        # Conservar la consola real sin robar el foco ni recibir teclas de la persona.
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        child = subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=startup)
        try:
            code, screen = child.wait(timeout=60), ""
        finally:
            child.kill()
    else:
        code, screen = run_in_pseudoterminal(command, tmp_path / "keys")
    assert code == 0, screen
    return json.loads(result.read_text(encoding="utf-8"))


def run_in_pseudoterminal(command, keys):
    """Reenvía al teclado simulado lo que el script escribe en `keys`. Devuelve código y pantalla."""
    import os
    import pty

    os.mkfifo(keys)
    reader = os.open(keys, os.O_RDWR | os.O_NONBLOCK)
    master, slave = pty.openpty()
    os.set_blocking(master, False)
    child = subprocess.Popen(
        [*command, str(keys)], stdin=slave, stdout=slave, stderr=slave, start_new_session=True
    )
    os.close(slave)
    screen = b""
    end = time.monotonic() + 60
    try:
        while child.poll() is None and time.monotonic() < end:
            try:
                os.write(master, os.read(reader, 4096))
            except OSError:
                pass  # Todavía no hay teclas
            try:
                screen += os.read(master, 4096)
            except OSError:
                pass  # Todavía no hay nada en pantalla
            time.sleep(0.005)
    finally:
        child.kill()
        os.close(reader)
        os.close(master)
    return child.wait(), screen.decode(errors="replace")


def test_real_console_separates_pasted_text_from_answers(tmp_path):
    """P1-1 con teclas reales: lo pegado es un mensaje y nunca contesta una pregunta.

    Comprueba también que Ctrl+C interrumpe la espera. En Windows una lectura de red bloqueada
    no lo atiende hasta que termina, y la v0.2 esperaba en el hilo principal.
    """
    assert run_in_console(tmp_path) == {
        "interactive": True,
        "pasted": "uno\ndos\n\nCONFIRMAR",
        "single": "sola",
        "typed_before": "no",
        "pasted_answer": None,
        "after_paste": "luego",
        "answer": "s",
        "block": "a\nb",
        "ctrl_c_is_immediate": True,
    }


def test_without_a_person_there_are_no_answers(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("No debía leer"))
    piped = Terminal()
    piped.interactive = False
    assert piped.read_answer("¿Seguro?") is None


def test_redirected_input_keeps_one_message_per_line(monkeypatch):
    lines = iter(["/hora", "/salir"])
    monkeypatch.setattr("builtins.input", lambda *_: next(lines))
    monkeypatch.setattr(terminal, "_pending", lambda gap: pytest.fail("No hay teclado que consultar"))
    piped = Terminal()
    piped.interactive = False
    assert [piped.read_message(""), piped.read_message("")] == ["/hora", "/salir"]


def test_status_line_is_transient_and_only_for_people(capsys, monkeypatch):
    screen = Terminal()
    screen.interactive = False
    screen.status("Pensando")
    assert capsys.readouterr().out == ""
    screen.interactive = True
    screen.status("Pensando")
    screen.write("Hola")
    assert capsys.readouterr().out == "Pensando\r        \rHola\n"
    monkeypatch.setattr("builtins.input", lambda prompt="": print(prompt, end="") or "x")
    monkeypatch.setattr(terminal, "_pending", lambda gap: False)
    monkeypatch.setattr(terminal, "_discard", lambda: None)
    for read in (screen.read_message, screen.read_answer):
        screen.status("Ya")
        screen.status("Voy")
        read("> ")
        assert capsys.readouterr().out == "Ya\r  \rVoy\r   \r> "
