import logging
from collections.abc import Callable

from .permissions import autorizado
from .registry import TOOLS
from .validation import validar_argumentos

logger = logging.getLogger(__name__)


def _fallo(codigo: str, error: str) -> dict:
    logger.warning("Herramienta rechazada o fallida (%s)", codigo)
    return {"ok": False, "codigo": codigo, "error": error}


def ejecutar_herramienta(
    nombre: str,
    argumentos_json: str,
    confirm: Callable[[str], bool] | None = None,
) -> dict:
    try:
        argumentos = validar_argumentos(nombre, argumentos_json)
    except ValueError as exc:
        return _fallo("VALIDACION_FALLIDA", str(exc))

    # Solo se registran identificadores validados. Nunca parámetros ni excepciones.
    tool = TOOLS[nombre]
    logger.info("Herramienta solicitada (%s)", nombre)
    descripcion = tool.prompt.format(**argumentos)
    if not autorizado(tool.permission, descripcion, confirm):
        return _fallo("CONFIRMACION_RECHAZADA", "Acción cancelada por falta de autorización.")

    try:
        resultado = tool.run(**argumentos)
    except ValueError:
        return _fallo("SOLICITUD_INVALIDA", "La solicitud no está permitida.")
    except OSError:
        return _fallo("ERROR_SISTEMA", "El sistema operativo no pudo completar la acción.")
    except RuntimeError:
        return _fallo("OPERACION_FALLIDA", "No se pudo completar la operación solicitada.")
    except Exception:
        return _fallo("ERROR_INTERNO", "Ocurrió un error interno al ejecutar la herramienta.")

    logger.info("Resultado recibido (%s)", nombre)
    return {"ok": True, "resultado": resultado}
