"""Puerto que implementa cada interfaz: la consola hoy, voz o ventanas después."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Notice:
    """Hecho comprobado por la aplicación. Nunca contiene texto del modelo como evidencia."""

    # "estado" (pasajero), "plan", "accion", "aviso" o "respuesta" (matiza la que se va a entregar)
    kind: str
    text: str


@dataclass(frozen=True)
class Option:
    key: str
    label: str


YES = "si"
SESSION = "sesion"
ALWAYS = "siempre"


@dataclass(frozen=True)
class Question:
    """Pregunta cerrada. Callar, cerrar o responder otra cosa equivale a no."""

    text: str
    options: tuple[Option, ...] = (Option(YES, "sí"),)
    refusal: str = "no"
    strong: bool = False  # Efecto irreversible, físico o delicado: exige confirmación inequívoca


class Interface(Protocol):
    guidance: str  # Cómo presentar las respuestas en este medio. Se añade a las instrucciones

    def notify(self, notice: Notice) -> None: ...

    def ask(self, question: Question) -> str | None:
        """Clave elegida, "" si la persona dijo que no, o None si nadie pudo responder.

        Solo una clave ofrecida concede permiso. Un "" puede recordarse como decisión; None, no.
        Si la persona interrumpe, termina cuanto antes: el núcleo no puede cortar esta espera, aunque
        descarta la respuesta que llegue después.
        """
