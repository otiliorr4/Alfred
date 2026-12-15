from collections.abc import Callable
from enum import Enum


class Permission(Enum):
    AUTOMATIC = "automática"
    CONFIRM = "confirmación por acción"


def autorizado(
    permiso: Permission,
    descripcion: str,
    confirm: Callable[[str], bool] | None,
) -> bool:
    if permiso is Permission.AUTOMATIC:
        return True
    if permiso is not Permission.CONFIRM or confirm is None:
        return False
    try:
        return confirm(descripcion) is True
    except Exception:
        # Un diálogo cerrado o con errores jamás concede permiso.
        return False
