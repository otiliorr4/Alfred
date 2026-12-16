"""Herramientas del equipo. Para añadir una, basta declararla aquí o en otro catálogo."""

from .base import Param, Permission, Tool
from .programs import PROGRAMAS_PERMITIDOS, abrir_programa
from .system_info import obtener_espacio_disco, obtener_estado_pc, obtener_fecha_hora
from .web_pages import PAGINAS_PERMITIDAS, abrir_pagina_web


def _estado(datos: dict) -> str:
    nivel = datos["bateria_porcentaje"]
    return (
        f"CPU {datos['cpu_porcentaje']} %, RAM {datos['ram_uso_porcentaje']} % "
        f"({datos['ram_disponible_gib']} GiB libres), "
        f"batería {'sin lectura' if nivel is None else f'{nivel} %'}"
    )


PC_TOOLS = (
    Tool(
        "abrir_programa",
        "Solicita abrir el Bloc de notas o MATLAB en Windows. No verifica ventanas.",
        abrir_programa,
        Permission.SESSION,
        label=lambda nombre: f"Abrir {PROGRAMAS_PERMITIDOS[nombre]}",
        evidence=lambda datos: datos["verificacion"],
        params=(Param("nombre", choices=tuple(PROGRAMAS_PERMITIDOS)),),
        question=lambda nombre: f"¿Abro {PROGRAMAS_PERMITIDOS[nombre]}?",
    ),
    Tool(
        "abrir_pagina_web",
        "Solicita abrir un sitio autorizado. No consulta ni lee su contenido.",
        abrir_pagina_web,
        Permission.SESSION,
        label=lambda nombre: f"Abrir {PAGINAS_PERMITIDAS[nombre][0]}",
        evidence=lambda datos: datos["verificacion"],
        params=(Param("nombre", choices=tuple(PAGINAS_PERMITIDAS)),),
        question=lambda nombre: f"¿Abro {PAGINAS_PERMITIDAS[nombre][0]} en el navegador?",
    ),
    Tool(
        "obtener_estado_pc",
        "Mide el uso del procesador, la RAM y la carga de la batería.",
        obtener_estado_pc,
        Permission.AUTOMATIC,
        label=lambda: "Estado del equipo",
        evidence=_estado,
    ),
    Tool(
        "obtener_espacio_disco",
        "Consulta el espacio total y libre de la unidad de la carpeta personal.",
        obtener_espacio_disco,
        Permission.AUTOMATIC,
        label=lambda: "Disco",
        evidence=lambda datos: f"{datos['libre_gib']} GiB libres de {datos['total_gib']} GiB",
    ),
    Tool(
        "obtener_fecha_hora",
        "Consulta la fecha y hora locales del equipo.",
        obtener_fecha_hora,
        Permission.AUTOMATIC,
        label=lambda: "Fecha y hora",
        evidence=lambda datos: datos["fecha_hora_local"].replace("T", " "),
    ),
)
