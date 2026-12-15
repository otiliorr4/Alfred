"""Catálogo de confianza. El modelo solo puede elegir claves de este registro."""

from collections.abc import Callable
from dataclasses import dataclass
from types import MappingProxyType

from .permissions import Permission
from .programs import PROGRAMAS_PERMITIDOS, abrir_programa
from .system_info import obtener_espacio_disco, obtener_estado_pc, obtener_fecha_hora
from .web_pages import PAGINAS_PERMITIDAS, abrir_pagina_web


@dataclass(frozen=True)
class Tool:
    run: Callable[..., dict]
    description: str
    permission: Permission
    prompt: str
    choices: tuple[str, ...] = ()


TOOLS = MappingProxyType({
    "abrir_programa": Tool(
        abrir_programa,
        "Solicita abrir el Bloc de notas o MATLAB en Windows. No verifica ventanas.",
        Permission.CONFIRM,
        "Solicitar abrir {nombre} en Windows y comunicar el resultado al modelo.",
        tuple(PROGRAMAS_PERMITIDOS),
    ),
    "abrir_pagina_web": Tool(
        abrir_pagina_web,
        "Solicita abrir un sitio autorizado. No consulta ni lee su contenido.",
        Permission.CONFIRM,
        "Visitar {nombre} en el navegador y comunicar el resultado al modelo.",
        tuple(PAGINAS_PERMITIDAS),
    ),
    "obtener_estado_pc": Tool(
        obtener_estado_pc,
        "Mide el uso del procesador, la RAM y la carga de la batería.",
        Permission.CONFIRM,
        "Consultar el uso de CPU, memoria y batería y compartirlo con el modelo.",
    ),
    "obtener_espacio_disco": Tool(
        obtener_espacio_disco,
        "Consulta el espacio total y libre de la unidad de la carpeta personal.",
        Permission.CONFIRM,
        "Compartir con el modelo la capacidad y el espacio libre de la unidad personal.",
    ),
    "obtener_fecha_hora": Tool(
        obtener_fecha_hora,
        "Consulta la fecha y hora locales del equipo.",
        Permission.AUTOMATIC,
        "",
    ),
})
