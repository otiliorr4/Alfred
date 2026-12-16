from collections.abc import Callable

from alfred.interface import SESSION, YES, Option, Question

from .base import Action, Permission

_ONCE = (Option(YES, "sí"),)
_OR_SESSION = (Option(YES, "solo esta vez"), Option(SESSION, "durante esta conversación"))


class Authorizer:
    """Pregunta a la persona según el riesgo. Lo concedido se olvida en cada conversación."""

    def __init__(self, ask: Callable[[Question], str | None]):
        self._ask = ask
        self._granted = {}

    @property
    def granted(self) -> list[str]:
        return list(self._granted.values())

    def reset(self):
        # Otro diccionario: una respuesta pendiente escribirá en el anterior, que ya nadie consulta.
        self._granted = {}

    def allows(self, action: Action) -> bool:
        tool = action.tool
        if tool.permission is Permission.AUTOMATIC:
            return True
        if tool.permission not in (Permission.OFFER, Permission.SESSION, Permission.ALWAYS):
            return False  # Una política desconocida nunca concede permiso.
        granted = self._granted
        if tool.permission is Permission.SESSION and action.key in granted:
            return True
        text = tool.question(**action.args) if tool.question else f"¿Autorizas esto? {action.label()}"
        answer = self._ask(Question(
            text,
            _OR_SESSION if tool.permission is Permission.SESSION else _ONCE,
            strong=tool.permission is Permission.ALWAYS,
        ))
        if answer == SESSION and tool.permission is Permission.SESSION:
            granted[action.key] = action.label()
            return True
        return answer == YES
