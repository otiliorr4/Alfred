import os
import subprocess
from pathlib import PureWindowsPath
from types import MappingProxyType


# Rutas absolutas para no buscar ejecutables en el directorio de trabajo.
_WINDOWS = PureWindowsPath(os.environ.get("SystemRoot", r"C:\Windows"))
PROGRAMAS_PERMITIDOS = MappingProxyType({
    "bloc_de_notas": str(_WINDOWS / "System32" / "notepad.exe"),
    "matlab": r"C:\Program Files\MATLAB\R2026b\bin\matlab.exe",
})


def abrir_programa(nombre: str) -> dict:
    if nombre not in PROGRAMAS_PERMITIDOS:
        raise ValueError("Programa no permitido.")

    proceso = subprocess.Popen([PROGRAMAS_PERMITIDOS[nombre]])
    try:
        codigo = proceso.wait(timeout=0.25)
    except subprocess.TimeoutExpired:
        evidencia = "El proceso seguía activo tras 250 ms. Ventana sin verificar."
    else:
        if codigo != 0:
            raise RuntimeError("El proceso terminó con error.")
        evidencia = "El lanzador terminó con código cero. Ventana sin verificar."

    return {
        "estado": "solicitud_enviada",
        "nombre": nombre,
        "verificacion": evidencia,
    }
