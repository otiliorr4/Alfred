"""Herramientas disponibles para la conversación y su único punto de ejecución."""

from .execution import ejecutar_herramienta
from .tool_definitions import TOOL_DEFINITIONS

__all__ = ["TOOL_DEFINITIONS", "ejecutar_herramienta"]
