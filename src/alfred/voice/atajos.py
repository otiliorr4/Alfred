"""Atajos de voz. Reconocer una frase solo prepara la vista previa."""
import json
import re
import unicodedata
from dataclasses import dataclass, replace

from alfred.agent import CANCELLED
from alfred.interface import YES
from alfred.tools import PC_TOOLS, Action, Authorizer, Permission, catalog, execute


@dataclass(frozen=True)
class Shortcut:
    label: str
    tool: str
    program: str | None = None

    def run(self, assistant, ask, cancel) -> str:
        """Solo después de revisar el borrador y pulsar el botón local."""
        if cancel.is_set():
            return CANCELLED
        if self not in _PHRASES:
            raise ValueError("El atajo no está disponible.")
        if self.program is None:
            return assistant.read(self.tool)

        def once(question):
            if cancel.is_set():
                return None
            options = tuple(o for o in question.options if o.key == YES)
            answer = ask(replace(question, options=options))
            return YES if answer == YES and not cancel.is_set() else None

        if _OPEN.permission is not Permission.SESSION:
            raise ValueError("Revisa los permisos de apertura.")
        action = Action.parse(_OPEN, json.dumps({"nombre": self.program}))
        outcome = execute(action, Authorizer(once).allows)
        return CANCELLED if outcome.denied and cancel.is_set() else outcome.text


_OPEN = catalog(*PC_TOOLS)["abrir_programa"]
_PHRASES = {
    Shortcut("Fecha y hora", "obtener_fecha_hora"): (
        "hora", "fecha y hora", "que hora es", "que hora es ahora", "dime la hora",
        "dime que hora es", "que fecha es hoy", "que dia es hoy", "me dices la hora",
    ),
    Shortcut("Estado del equipo", "obtener_estado_pc"): (
        "estado", "estado del equipo", "estado de la pc", "estado de mi pc",
        "como esta mi pc", "como esta mi computadora", "como esta mi laptop",
        "como esta el equipo", "como esta mi equipo", "como va mi pc",
        "cuanta bateria tengo", "cuanta bateria me queda", "como esta la bateria",
        "cuanta ram tengo libre", "cuanta ram tengo disponible", "cuanta ram me queda",
        "cuanta memoria ram tengo libre", "cuanta memoria ram tengo disponible",
    ),
    Shortcut("Espacio en disco", "obtener_espacio_disco"): (
        "disco", "espacio en disco", "espacio libre en disco", "cuanto espacio libre tengo",
        "cuanto espacio tengo en disco", "cuanto espacio tengo en el disco",
        "cuanto espacio libre tengo en el disco", "cuanto espacio libre tengo en disco",
        "cuanto espacio me queda en el disco", "cuanto espacio me queda en disco",
    ),
    Shortcut("Abrir MATLAB", "abrir_programa", "matlab"): (
        "abre matlab", "inicia matlab", "abrir matlab", "puedes abrir matlab",
    ),
    Shortcut("Abrir Bloc de notas", "abrir_programa", "bloc_de_notas"): (
        "abre el bloc de notas", "abre bloc de notas", "abrir el bloc de notas",
        "puedes abrir el bloc de notas",
    ),
}
_INDEX = {phrase: shortcut for shortcut, phrases in _PHRASES.items() for phrase in phrases}
_ACCENTS = str.maketrans("áéíóú", "aeiou")


def match(text: str) -> Shortcut | None:
    """Compara la frase entera. No corrige nombres, infiere programas ni modifica el texto."""
    if not text.isprintable() or len(text) > 200:
        return None
    plain = unicodedata.normalize("NFC", text.lower()).translate(_ACCENTS)
    plain = " ".join(plain.split()).strip("¿¡?!. ")
    plain = re.sub(r"^(?:(?:hola|oye),? )?alfred[,.:!]? [¿¡]?", "", plain)
    plain = re.sub(r"^por favor,? [¿¡]?", "", plain)
    plain = re.sub(r",? por favor$", "", plain)
    return _INDEX.get(plain)
