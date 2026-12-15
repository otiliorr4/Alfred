"""Interfaz local. Ningún texto del modelo se vuelve a interpretar como comando."""

import logging
import sqlite3
import unicodedata

from alfred.agent import MAX_MESSAGE, AlfredAgent, format_evidence
from alfred.llm import ModelError
from alfred.memory import Memory
from alfred.tools import ejecutar_herramienta

logger = logging.getLogger(__name__)

HELP = """Puedes conversar o usar estos comandos locales, incluso sin conexión.
  /recordar TEXTO       Guarda un recuerdo. También puedes escribir «Recuerda que …».
  /recuerdos            Lista recuerdos y sus identificadores.
  /usar ID              Incluye ese recuerdo en las consultas de esta sesión.
  /editar ID TEXTO      Reemplaza un recuerdo.
  /olvidar ID           Elimina un recuerdo.
  /tarea TEXTO          Crea un pendiente local.
  /tareas               Lista los pendientes.
  /editar_tarea ID TEXTO
  /hecha ID             Elimina la tarea terminada.
  /hora                 Muestra fecha y hora del equipo.
  /estado               Consulta procesador, RAM y batería sin enviar datos.
  /disco                Consulta espacio libre sin enviar datos.
  /nuevo                Limpia la sesión y los permisos temporales.
  /ayuda                Muestra esta guía.
  /salir                Cierra Alfred.
Ctrl+C cancela el turno. Ninguna acción previa se deshace."""


def visible(value: str) -> str:
    return "".join(
        c if c == "\n" or c.isprintable() else " "
        for c in unicodedata.normalize("NFC", value)
    )


def _id(value):
    if not (value.isascii() and value.isdigit() and 1 <= len(value) <= 19):
        raise ValueError("Usa el identificador numérico que aparece en la lista.")
    return int(value)


class Console:
    def __init__(self, memory: Memory, model, style="clasico", read=input, write=print):
        self.memory = memory
        self.read = read
        self.write = write
        self.agent = AlfredAgent(model, style, confirm=self.confirm, report=self.report)
        self.online = False
        self.approved = {}
        self.pinned = {}

    def report(self, text):
        self.write("[Local] " + visible(text))

    def confirm(self, description):
        self.report(description)
        return self.read("Autoriza con CONFIRMAR o pulsa Enter para cancelar > ").strip() == "CONFIRMAR"

    def reset(self):
        self.agent.reset()
        self.approved.clear()
        self.pinned.clear()
        self.online = False

    def _local(self, line):
        cmd, _, args = line.partition(" ")
        cmd = cmd.casefold()
        args = args.strip()
        if cmd == "/ayuda":
            return HELP
        queries = {
            "/hora": "obtener_fecha_hora",
            "/estado": "obtener_estado_pc",
            "/disco": "obtener_espacio_disco",
        }
        if cmd in queries:
            result = ejecutar_herramienta(
                queries[cmd], "{}",
                lambda _: self.confirm(f"Mostrar {cmd} solo en este equipo, sin enviarlo al modelo."),
            )
            return format_evidence(result["resultado"]) if result["ok"] else result["error"]
        if cmd == "/nuevo":
            self.reset()
            return "Conversación y permisos de sesión reiniciados."
        if cmd in ("/recuerdos", "/tareas"):
            kind = "recuerdo" if cmd == "/recuerdos" else "tarea"
            rows = self.memory.list(kind)
            return "\n".join(f"{key} · {text}" for key, text in rows) or "Lista vacía."
        if cmd in ("/recordar", "/tarea"):
            kind = "recuerdo" if cmd == "/recordar" else "tarea"
            key = self.memory.add(kind, args)
            return f"Guardado localmente ({kind} {key})."
        if cmd == "/usar":
            key = _id(args)
            value = dict(self.memory.list("recuerdo")).get(key)
            if value is None:
                return "No existe ese recuerdo."
            if len(self.pinned) >= 4 and key not in self.pinned:
                return "Ya hay cuatro recuerdos fijos. Usa /nuevo para reiniciar."
            if not self.confirm(f"Enviar a OpenAI en cada consulta de esta sesión · {value}"):
                return "Cambio cancelado."
            self.pinned[key] = value
            self.approved[key] = value
            return "Recuerdo fijo hasta /nuevo o el cierre de Alfred."
        if cmd in ("/editar", "/editar_tarea", "/olvidar", "/hecha"):
            editing = cmd in ("/editar", "/editar_tarea")
            kind = "recuerdo" if cmd in ("/editar", "/olvidar") else "tarea"
            number, _, text = args.partition(" ")
            key = _id(number)
            if (editing and not text.strip()) or (not editing and text):
                raise ValueError("Revisa el formato en /ayuda.")
            before = dict(self.memory.list(kind)).get(key)
            if before is None:
                raise ValueError("No existe esa entrada.")
            change = f"Reemplazar por «{text}»" if editing else "Eliminar"
            if not self.confirm(f"{kind.capitalize()} {key} · {before}\n{change}"):
                return "Cambio cancelado."
            if editing:
                self.memory.edit(kind, key, text)
            else:
                self.memory.delete(kind, key)
            if kind == "recuerdo":
                self.reset()
                return "Memoria actualizada. Reinicié la sesión para retirar el contexto anterior."
            return "Tarea actualizada." if editing else "Tarea eliminada."
        return "Comando desconocido. Usa /ayuda."

    def handle(self, line: str) -> str:
        line = line.strip()
        if not line:
            return ""
        if len(line) > MAX_MESSAGE:
            return f"Acorta el mensaje a {MAX_MESSAGE} caracteres."
        if line.startswith("/"):
            return self._local(line)
        if line.casefold() == "recuerda que" or line.casefold().startswith("recuerda que "):
            return self._local("/recordar " + line[len("recuerda que "):])
        if self.agent.model is None:
            return "Sin modelo disponible. Revisa .env y reinicia. /ayuda muestra las opciones locales."
        if not self.online:
            self.online = self.confirm(
                "Enviar a OpenAI tus mensajes de chat y contexto reciente durante esta "
                "sesión, incluidas respuestas anteriores y la hora local si se consulta. "
                "Puede generar costes. "
                "No escribas secretos. /nuevo revoca el permiso para futuros mensajes."
            )
            if not self.online:
                return "Consulta cancelada. Los comandos locales siguen disponibles."

        matches = [(k, v) for k, v in self.memory.relevant(line) if k not in self.pinned]
        matches = matches[:4 - len(self.pinned)]
        requested = [(k, v) for k, v in matches if self.approved.get(k) != v]
        if requested and self.confirm(
            "¿Compartir estos recuerdos con OpenAI durante esta sesión? "
            "Con Enter continuarás sin añadirlos.\n"
            + "\n".join(f"{k} · {v}" for k, v in requested)
        ):
            self.approved.update(requested)
        context = tuple(self.pinned.values()) + tuple(
            v for k, v in matches if self.approved.get(k) == v
        )
        return self.agent.process_message(line, context)

    def run(self):
        self.report("Alfred · /ayuda para ver comandos · /salir para terminar")
        while True:
            try:
                line = self.read("Tú > ")
                if line.strip().casefold() == "/salir":
                    break
                answer = self.handle(line)
                if answer:
                    self.write("Alfred > " + visible(answer).replace("\n", "\n       | "))
            except EOFError:
                break
            except KeyboardInterrupt:
                self.report("Turno cancelado. Las acciones ya iniciadas pueden seguir activas.")
            except (ValueError, ModelError) as exc:
                self.report(str(exc))
            except (OSError, sqlite3.Error):
                logger.error("Fallo de almacenamiento o E/S")
                self.report("No pude acceder al almacenamiento o al dispositivo.")
            except Exception:
                logger.error("Error interno de sesión")
                self.report("Interrumpí el turno por un error interno. Comprueba las acciones previas.")
