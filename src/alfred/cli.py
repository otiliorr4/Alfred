"""Interfaz de texto. Traduce comandos y muestra avisos; las decisiones son del núcleo."""

import logging
import sqlite3
import unicodedata

from alfred import __version__
from alfred.assistant import Assistant
from alfred.interface import ALWAYS, SESSION, YES, Notice, Question
from alfred.logging_config import origin
from alfred.text import visible

logger = logging.getLogger(__name__)

HELP = """Conversa con naturalidad o usa estos comandos, que no pasan por el modelo.
Recuerdos
  /recordar TEXTO        Guarda un recuerdo. También «Recuerda que …».
  /recuerdos             Lista los recuerdos y si acompañan a la conversación.
  /compartir ID          Lo tiene presente al conversar desde ahora (se envía al proveedor).
  /privado ID            Lo deja solo en este equipo.
  /editar ID TEXTO       Cambia un recuerdo.
  /olvidar ID            Elimina un recuerdo.
Pendientes
  /tarea TEXTO           Anota un pendiente, sin alarma.
  /tareas                Lista los pendientes.
  /editar_tarea ID TEXTO
  /hecha ID              Quita el pendiente terminado.
Equipo
  /hora  /estado  /disco Consultas locales.
Sesión
  /nuevo                 Empieza otra conversación.
  /continuidad si|no     Retoma la conversación al volver a abrir Alfred.
  /privacidad            Muestra qué se comparte. «/privacidad revocar» retira los permisos.
  /consumo               Tokens y tiempo de espera de esta sesión.
  /salir                 Cierra Alfred.
Puedes pegar varias líneas, o escribirlas entre dos líneas con \"\"\".
Ctrl+C cancela el turno. Las acciones ya iniciadas no se deshacen."""

# Lo que puede escribir una persona para cada respuesta que ofrece el núcleo.
_KEYS = {YES: "s", SESSION: "t", ALWAYS: "siempre"}
_WORDS = {
    "s": YES, "si": YES, "sí": YES,
    "t": SESSION, "toda": SESSION, "todo": SESSION,
    "siempre": ALWAYS,
}
STRONG_WORD = "CONFIRMAR"
PASTED_COMMANDS = (
    "Ese texto de varias líneas empieza por un comando. No ejecuté ni envié nada: escribe los comandos "
    "de uno en uno. Si quieres que lo lea como texto, empieza por otra línea."
)
NOBODY_THERE = (
    "Compartir un recuerdo o guardar conversaciones lo decide alguien presente. Abre Alfred desde "
    "PowerShell o Windows Terminal."
)
NOT_TYPED = "No recibí una respuesta escrita en el momento. La tomo como un no."
NOT_A_TERMINAL = (
    "Esta entrada no es una terminal interactiva y no puedo saber si estás ahí. La tomo como un no. "
    "Abre Alfred desde PowerShell o Windows Terminal."
)

_OWN_MARKS = ("[local]", "tú >", "alfred >")


def _imitates(line: str) -> bool:
    plain = unicodedata.normalize("NFKC", line).replace("\u200d", "")
    return plain.strip().casefold().startswith(_OWN_MARKS)


def _guard(text: str) -> str:
    """Evita que una línea del modelo se confunda con las que escribe la aplicación."""
    first, *rest = visible(text).split("\n")
    return "\n".join([first, *("| " + line if _imitates(line) else line for line in rest)])


def _id(value: str) -> int:
    if not (value.isascii() and value.isdigit() and len(value) <= 19):
        raise ValueError("Usa el identificador numérico que aparece en la lista.")
    return int(value)


def _id_and_text(args: str) -> tuple[int, str]:
    number, _, text = args.partition(" ")
    if not text.strip():
        raise ValueError("Escribe el identificador y el texto nuevo.")
    return _id(number), text


class Console:
    guidance = (
        "Tus respuestas se leen en una consola de texto plano. Usa párrafos cortos y, si ayudan, "
        "listas sencillas. No uses tablas, encabezados ni negritas de Markdown. El código va en "
        "bloques delimitados por tres comillas invertidas. Si viene al caso, la persona puede anotar "
        "pendientes con /tarea, revisar recuerdos con /recuerdos y ver los demás comandos con /ayuda."
    )

    def __init__(self, terminal):
        self.terminal = terminal
        self.assistant: Assistant | None = None
        self._after = []
        self._commands = {
            "/ayuda": self._help,
            "/nuevo": self._new,
            "/recordar": lambda args: self.assistant.remember(args),
            "/recuerdos": self._memories,
            "/compartir": lambda args: self._share(args, True),
            "/usar": lambda args: self._share(args, True),
            "/privado": lambda args: self._share(args, False),
            "/editar": self._edit,
            "/olvidar": self._forget,
            "/tarea": self._task,
            "/tareas": self._tasks,
            "/editar_tarea": self._edit_task,
            "/hecha": self._done,
            "/hora": lambda args: self.assistant.read("obtener_fecha_hora"),
            "/estado": lambda args: self.assistant.read("obtener_estado_pc"),
            "/disco": lambda args: self.assistant.read("obtener_espacio_disco"),
            "/continuidad": self._continuity,
            "/privacidad": self._privacy,
            "/consumo": self._usage,
        }

    # Puerto Interface

    def notify(self, notice: Notice):
        if notice.kind == "estado":
            self.terminal.status(f"Alfred · {notice.text}…")
        elif notice.kind == "respuesta":
            self._after.append(notice.text)
        else:
            prefix = "Plan previsto · " if notice.kind == "plan" else ""
            self._local(prefix + notice.text)

    def ask(self, question: Question) -> str | None:
        self._local(question.text)
        if question.strong:
            options = [f"Escribe {STRONG_WORD} para autorizar"]
        else:
            options = [f"{_KEYS[option.key]} = {option.label}" for option in question.options]
        answer = self.terminal.read_answer(" · ".join([*options, f"Enter = {question.refusal}"]) + " > ")
        if answer is None:
            self._local(NOT_TYPED if self.terminal.interactive else NOT_A_TERMINAL)
            return None
        if question.strong:
            return YES if answer == STRONG_WORD else ""
        return _WORDS.get(answer.casefold(), "")

    def _local(self, text):
        self.terminal.write("[Local] " + visible(text))

    # Comandos

    def _help(self, args):
        return HELP

    def _new(self, args):
        self.assistant.new_conversation()
        return "Empezamos de cero. Tus recuerdos siguen guardados."

    def _memories(self, args):
        labels = {True: "presente al conversar", False: "solo en este equipo", None: "sin decidir"}
        return "\n".join(
            f"{entry.id} · {entry.text}  ({labels[entry.shared]}{', ' * bool(entry.updated)}{entry.updated})"
            for entry in self.assistant.memory.list("recuerdo")
        ) or "Todavía no hay recuerdos."

    def _require_person(self):
        """Un archivo o una tubería no pueden ampliar lo que sale del equipo o se conserva en él."""
        if not self.terminal.interactive:
            raise ValueError(NOBODY_THERE)

    def _share(self, args, shared):
        if shared:
            self._require_person()
        entry = self.assistant.share(_id(args), shared)
        if shared:
            return f"Lo tendré presente al conversar, también en próximas sesiones: {entry.text}"
        return f"Queda solo en este equipo: {entry.text}"

    def _edit(self, args):
        key, text = _id_and_text(args)
        before = self.assistant.edit("recuerdo", key, text)
        return f"Recuerdo {key} actualizado. Antes decía: {before.text}"

    def _forget(self, args):
        key = _id(args)
        entry = self.assistant.memory.get("recuerdo", key)
        if self.ask(Question(f"¿Elimino este recuerdo? {entry.text}")) != YES:
            return "Se conserva."
        self.assistant.forget(key)
        return f"Recuerdo {key} eliminado."

    def _task(self, args):
        return f"Pendiente {self.assistant.memory.add('tarea', args)} anotado."

    def _tasks(self, args):
        return "\n".join(
            f"{entry.id} · {entry.text}" for entry in self.assistant.memory.list("tarea")
        ) or "No hay pendientes."

    def _edit_task(self, args):
        key, text = _id_and_text(args)
        before = self.assistant.edit("tarea", key, text)
        return f"Pendiente {key} actualizado. Antes decía: {before.text}"

    def _done(self, args):
        key = _id(args)
        entry = self.assistant.memory.get("tarea", key)
        self.assistant.memory.delete("tarea", key)
        return f"Terminado: {entry.text}"

    def _continuity(self, args):
        choice = args.casefold()
        if choice in ("si", "sí"):
            self._require_person()
            self.assistant.set_continuity(True)
            return (
                "Guardaré la conversación en curso en este equipo, sin cifrar, para retomarla. "
                "/nuevo la borra y /continuidad no lo desactiva."
            )
        if choice == "no":
            self.assistant.set_continuity(False)
            return "Ya no guardo conversaciones. Borré la que había."
        state = "activada" if self.assistant.continuity else "desactivada"
        return f"La continuidad está {state}. Usa /continuidad si o /continuidad no."

    def _privacy(self, args):
        if args.casefold() == "revocar":
            self.assistant.revoke()
            return "Permisos retirados. Volveré a preguntar antes de enviar algo."
        if args:
            raise ValueError("Usa /privacidad o /privacidad revocar.")
        status = self.assistant.privacy()
        consent = {
            "": "no permitido todavía", "sesion": "permitido hasta cerrar Alfred",
            "siempre": "permitido siempre",
        }[status.consent]
        return "\n".join([
            f"Conversar con {status.provider}: {consent}." if status.provider else "Sin modelo configurado.",
            f"Recuerdos: {status.shared} presentes al conversar, {status.private} solo en este equipo, "
            f"{status.undecided} sin decidir.",
            "Conversación guardada en este equipo: " + ("sí." if status.continuity else "no."),
            "Acciones permitidas en esta conversación: " + (", ".join(status.granted) or "ninguna") + ".",
        ])

    def _usage(self, args):
        totals = self.assistant.totals
        if not totals.requests:
            return "Todavía no hay consultas al modelo en esta sesión."
        return (
            f"{totals.requests} consultas al modelo y {totals.seconds:.1f} s de espera. Tokens de "
            f"entrada: {totals.input} ({totals.cached} en caché). De salida: {totals.output} "
            f"({totals.reasoning} de razonamiento)."
        )

    # Bucle

    def handle(self, message: str) -> str:
        line = message.strip()
        if "\n" in line and line.split()[0].casefold() in (*self._commands, "/salir"):
            return PASTED_COMMANDS  # Parecía local: ni se ejecuta sin querer ni sale del equipo.
        if not line.startswith("/") or "\n" in line:
            return self.assistant.submit(message)
        name, _, args = line.partition(" ")
        command = self._commands.get(name.casefold())
        return command(args.strip()) if command else "Comando desconocido. Usa /ayuda."

    def run(self, assistant: Assistant):
        self.assistant = assistant
        self._local(f"Alfred {__version__} · /ayuda para ver comandos · /salir para terminar")
        if turns := assistant.resume():
            self._local(f"Retomé la conversación anterior ({turns} turnos). /nuevo para empezar otra.")
        while True:
            reading = True
            try:
                message = self.terminal.read_message("Tú > ")
                reading = False
                if message.strip().casefold() in ("/salir", "salir"):
                    break
                if answer := self.handle(message):
                    self.terminal.write("Alfred > " + _guard(answer))
            except EOFError:
                break
            except KeyboardInterrupt:
                self._local(
                    "Usa /salir para terminar." if reading else
                    "Turno cancelado. Las acciones ya iniciadas pueden seguir activas."
                )
            except ValueError as exc:
                self._local(str(exc))
            except (OSError, sqlite3.Error) as exc:
                logger.error("Fallo de almacenamiento o E/S (%s)", origin(exc))
                self._local("No pude acceder al almacenamiento o al dispositivo.")
            except Exception as exc:
                logger.error("Error interno (%s)", origin(exc))
                self._local("Interrumpí el turno por un error interno. Comprueba las acciones previas.")
            finally:
                for text in self._after:
                    self._local(text)
                self._after.clear()
