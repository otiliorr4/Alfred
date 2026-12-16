import glob
import os
import subprocess
from pathlib import PureWindowsPath
from types import MappingProxyType

from .base import ToolError

PROGRAMAS_PERMITIDOS = MappingProxyType({
    "bloc_de_notas": "Bloc de notas",
    "matlab": "MATLAB",
})


def _ruta(nombre: str) -> str:
    """Ruta absoluta en carpetas protegidas del sistema. Nunca busca en el directorio de trabajo."""
    if nombre == "bloc_de_notas":
        windows = PureWindowsPath(os.environ.get("SystemRoot", r"C:\Windows"))
        return str(windows / "System32" / "notepad.exe")
    programas = PureWindowsPath(os.environ.get("ProgramFiles", r"C:\Program Files"))
    instaladas = glob.glob(str(programas / "MATLAB" / "R20[0-9][0-9][ab]" / "bin" / "matlab.exe"))
    if not instaladas:
        raise ToolError("No encontré MATLAB en la carpeta habitual de programas.")
    return max(instaladas)  # Los nombres R2026a, R2026b… se ordenan por versión.


def abrir_programa(nombre: str) -> dict:
    if nombre not in PROGRAMAS_PERMITIDOS:
        raise ValueError("Programa no permitido.")

    entorno = {k: v for k, v in os.environ.items() if not k.upper().startswith("OPENAI_")}
    proceso = subprocess.Popen([_ruta(nombre)], env=entorno)
    try:
        codigo = proceso.wait(timeout=0.25)
    except subprocess.TimeoutExpired:
        evidencia = "El proceso seguía activo tras 250 ms. Ventana sin verificar."
    else:
        if codigo != 0:
            raise ToolError("El programa terminó con error al iniciarse.")
        evidencia = "El lanzador terminó con código cero. Ventana sin verificar."

    return {
        "estado": "solicitud_enviada",
        "nombre": nombre,
        "verificacion": evidencia,
    }
