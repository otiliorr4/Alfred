import logging
from collections.abc import Callable
from dataclasses import dataclass

from .base import Action, ToolError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Outcome:
    ok: bool
    text: str  # Evidencia o motivo, apto para la persona
    data: dict  # Lo que recibe el modelo
    denied: bool = False


def _failure(code: str, text: str, cause: Exception | None = None, denied=False) -> Outcome:
    # Solo códigos y tipos. Nunca argumentos ni mensajes de excepciones.
    detail = f", {type(cause).__name__}" if cause else ""
    logger.warning("Herramienta rechazada o fallida (%s%s)", code, detail)
    return Outcome(False, text, {"ok": False, "codigo": code, "error": text}, denied)


def execute(action: Action, allows: Callable[[Action], bool]) -> Outcome:
    """Único punto en que una acción, ya validada, llega a ejecutarse."""
    tool = action.tool
    logger.info("Herramienta solicitada (%s)", tool.name)
    try:
        allowed = allows(action) is True
    except ValueError as exc:
        return _failure("SOLICITUD_INVALIDA", str(exc), exc)
    if not allowed:
        return _failure("NO_AUTORIZADA", "El usuario no autorizó esta acción.", denied=True)

    try:
        result = tool.run(**action.args)
    except ToolError as exc:
        return _failure("OPERACION_FALLIDA", str(exc), exc)
    except ValueError as exc:
        return _failure("SOLICITUD_INVALIDA", "La solicitud no está permitida.", exc)
    except OSError as exc:
        return _failure("ERROR_SISTEMA", "El sistema operativo no pudo completar la acción.", exc)
    except Exception as exc:
        return _failure("ERROR_INTERNO", "Ocurrió un error interno al ejecutar la acción.", exc)

    logger.info("Resultado recibido (%s)", tool.name)
    try:
        text = tool.evidence(result)
    except Exception as exc:
        # El efecto ya ocurrió: un fallo al describirlo no puede presentarlo como no realizado.
        logger.warning("Evidencia no disponible (%s, %s)", tool.name, type(exc).__name__)
        text = "Realizada, sin más detalle."
    return Outcome(True, text, {"ok": True, "resultado": result})
