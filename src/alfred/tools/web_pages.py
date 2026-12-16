import webbrowser
from types import MappingProxyType

from .base import ToolError

PAGINAS_PERMITIDAS = MappingProxyType({
    "youtube": ("YouTube", "https://www.youtube.com"),
    "google": ("Google", "https://www.google.com"),
    "github": ("GitHub", "https://github.com"),
})


def abrir_pagina_web(nombre: str) -> dict:
    if nombre not in PAGINAS_PERMITIDAS:
        raise ValueError("Página no permitida.")
    _, url = PAGINAS_PERMITIDAS[nombre]
    if not webbrowser.open(url):
        raise ToolError("El navegador rechazó la petición.")
    return {
        "estado": "solicitud_enviada",
        "nombre": nombre,
        "verificacion": "El navegador aceptó la solicitud. Carga de página sin verificar.",
    }
