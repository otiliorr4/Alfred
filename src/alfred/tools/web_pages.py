import webbrowser
from types import MappingProxyType


PAGINAS_PERMITIDAS = MappingProxyType({
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
})


def abrir_pagina_web(nombre: str) -> dict:
    if nombre not in PAGINAS_PERMITIDAS:
        raise ValueError("Página no permitida.")
    if not webbrowser.open(PAGINAS_PERMITIDAS[nombre]):
        raise RuntimeError("El navegador rechazó la petición.")
    return {
        "estado": "solicitud_enviada",
        "nombre": nombre,
        "verificacion": "El navegador aceptó la solicitud. Carga de página sin verificar.",
    }
