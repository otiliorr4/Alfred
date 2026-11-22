import logging

from alfred.tools.registry import get_tool
from alfred.tools.validation import validar_argumentos
from alfred.tools.permissions import requiere_confirmacion, solicitar_confirmacion

logger = logging.getLogger(__name__)


def ejecutar_herramienta(nombre, argumentos_json):
    logger.info("Herramienta solicitada: %s", nombre)
    
    try:
        argumentos = validar_argumentos(nombre, argumentos_json)
    except ValueError as error:
        logger.warning("Solicitud rechazada: %s", nombre)
        return {
            "ok": False,
            "codigo": "VALIDACION_FALLIDA",
            "error": str(error),
        }

    funcion = get_tool(nombre)

    try:
        necesita_confirmacion = requiere_confirmacion(nombre)
    except ValueError:
        logger.error("Herramienta sin política de permisos: %s", nombre)
        return {
            "ok": False,
            "codigo": "POLITICA_NO_DEFINIDA",
            "error": "La herramienta no tiene una política de permisos."
        }

    if necesita_confirmacion:
        descripcion = f"{nombre} con parámetros: {argumentos}"

        if not solicitar_confirmacion(descripcion):
            logger.warning("Confirmación rechazada: %s", nombre)
            return {
                "ok": False,
                "codigo": "CONFIRMACION_RECHAZADA",
                "error": "Acción cancelada: no se recibió autorización."
            }

    try:
        resultado = funcion(**argumentos)

    except ValueError:
        logger.exception("Solicitud inválida: %s", nombre)

        return {
            "ok": False,
            "codigo": "SOLICITUD_INVALIDA",
            "error": "La solicitud no está permitida.",
        }

    except OSError:
        logger.exception("Error del sistema: %s", nombre)

        return {
            "ok": False,
            "codigo": "ERROR_SISTEMA",
            "error": "El sistema operativo no pudo completar la acción.",
        }

    except RuntimeError:
        logger.exception("Fallo de operación: %s", nombre)

        return {
            "ok": False,
            "codigo": "OPERACION_FALLIDA",
            "error": "No se pudo completar la operación solicitada.",
        }

    except Exception:
        logger.exception("Error inesperado: %s", nombre)

        return {
            "ok": False,
            "codigo": "ERROR_INTERNO",
            "error": "Ocurrió un error interno al ejecutar la herramienta.",
        }
    logger.info("Herramienta ejecutada correctamente: %s", nombre)
    return {
        "ok": True,
        "resultado": resultado,
    }