"""Almacén local. Solo la aplicación decide qué se guarda y qué puede salir del equipo."""

from __future__ import annotations

import re
import sqlite3
import threading
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from alfred.text import single_line

MAX_TEXT = 400
CONTEXT_CHARS = 4000  # Unos 1100 tokens: decenas de recuerdos breves

# Cada grupo lleva la base a la versión siguiente. Nunca edites uno publicado: añade otro.
_MIGRATIONS = (
    (
        # Esquema de la v0.2, que no llevaba número de versión.
        """CREATE TABLE IF NOT EXISTS entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL CHECK (kind IN ('recuerdo', 'tarea')),
            body TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 400)
        )""",
        # NULL: la persona aún no decidió. 0: solo en este equipo. 1: presente al conversar.
        "ALTER TABLE entries ADD COLUMN shared INTEGER CHECK (shared IN (0, 1))",
        "ALTER TABLE entries ADD COLUMN updated TEXT NOT NULL DEFAULT ''",
        "CREATE TABLE state (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    ),
)


class StoreTooNew(Exception):
    """La base pertenece a una versión posterior. Abrirla podría dañar los datos."""


class Entry(NamedTuple):
    id: int
    text: str
    shared: bool | None
    updated: str  # Fecha ISO, o vacía si procede de la v0.2


def _kind(kind: str) -> str:
    if kind not in ("recuerdo", "tarea"):
        raise ValueError("Usa recuerdo o tarea.")
    return kind


def _id(value: int) -> int:
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("Identificador inválido.")
    return value


_COMMON = frozenset(
    "al algo algun alguna ante aqui asi aun como con cosa cual cuando de del desde dia dime donde "
    "dos el ella en era eres es esa ese eso esta estar este esto estoy favor fue gracias ha hace "
    "hacer hay he hoy ir la las le les lo los mas me mi mis mucho muy nada ni no nos o para pero "
    "poco podria por porque puede puedes puedo que quien quiero recuerda recuerdas saber sabes se "
    "ser si sin sobre solo son soy su sus tambien te tengo ti tiene todo tu tus un una uno unos "
    "unas usar uso vez voy ya yo".split()
)
_ALIASES = {"llamo": "nombre", "llamas": "nombre", "prefiero": "preferencia", "prefieres": "preferencia"}


def _stems(value: str) -> set[str]:
    """Raíces aproximadas: sin acentos, plural ni terminación. Solo ordenan, no descartan."""
    plain = "".join(
        c for c in unicodedata.normalize("NFD", value.casefold()) if not unicodedata.combining(c)
    )
    words = (_ALIASES.get(w, w) for w in re.findall(r"\w{2,}", plain) if w not in _COMMON)
    return {re.sub(r"(?<=\w{3})e?s$", "", word)[:5] for word in words}


class Memory:
    """Datos de una persona. Admite llamadas desde varios hilos. Los ID nunca se reutilizan."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        try:
            self._db.execute("PRAGMA secure_delete = ON")
            self._migrate()
        except BaseException:
            self.close()
            raise

    def _version(self) -> int:
        return self._db.execute("PRAGMA user_version").fetchone()[0]

    def _migrate(self):
        if self._version() > len(_MIGRATIONS):
            raise StoreTooNew
        if self._version() == len(_MIGRATIONS):
            return
        with self._db:
            # Todo o nada: si algo falla, la base queda como estaba.
            self._db.execute("BEGIN IMMEDIATE")
            for statements in _MIGRATIONS[self._version():]:
                for statement in statements:
                    self._db.execute(statement)
            self._db.execute(f"PRAGMA user_version = {len(_MIGRATIONS)}")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _write(self, sql: str, values: tuple) -> sqlite3.Cursor:
        with self._lock, self._db:
            return self._db.execute(sql, values)

    def _read(self, sql: str, values: tuple = ()) -> list[Entry]:
        with self._lock:
            rows = self._db.execute(f"SELECT id, body, shared, updated FROM entries {sql}", values)
            return [
                Entry(key, body, None if shared is None else bool(shared), updated)
                for key, body, shared, updated in rows
            ]

    # Recuerdos y tareas

    def add(self, kind: str, text: str, shared: bool | None = None) -> int:
        return self._write(
            "INSERT INTO entries (kind, body, shared, updated) VALUES (?, ?, ?, ?)",
            (_kind(kind), single_line(text, MAX_TEXT), shared, _today()),
        ).lastrowid

    def edit(self, kind: str, id: int, text: str) -> None:
        self._changed(self._write(
            "UPDATE entries SET body = ?, updated = ? WHERE kind = ? AND id = ?",
            (single_line(text, MAX_TEXT), _today(), _kind(kind), _id(id)),
        ))

    def share(self, id: int, shared: bool) -> None:
        self._changed(self._write(
            "UPDATE entries SET shared = ? WHERE kind = 'recuerdo' AND id = ?", (shared, _id(id))
        ))

    def delete(self, kind: str, id: int) -> None:
        self._changed(self._write(
            "DELETE FROM entries WHERE kind = ? AND id = ?", (_kind(kind), _id(id))
        ))

    @staticmethod
    def _changed(cursor):
        if not cursor.rowcount:
            raise ValueError("No existe esa entrada.")

    def get(self, kind: str, id: int) -> Entry:
        rows = self._read("WHERE kind = ? AND id = ?", (_kind(kind), _id(id)))
        if not rows:
            raise ValueError("No existe esa entrada.")
        return rows[0]

    def list(self, kind: str) -> list[Entry]:
        return self._read("WHERE kind = ? ORDER BY id DESC", (_kind(kind),))

    def undecided(self, limit: int) -> list[Entry]:
        return self._read("WHERE kind = 'recuerdo' AND shared IS NULL ORDER BY id LIMIT ?", (limit,))

    def context(self, query: str, budget: int = CONTEXT_CHARS) -> list[Entry]:
        """Recuerdos autorizados para una consulta, del más antiguo al más reciente.

        Mientras quepan van todos: así no se pierde ninguno por usar otras palabras. Si no caben,
        tienen prioridad los que coinciden con la consulta y después los más recientes.
        """
        entries = self._read("WHERE kind = 'recuerdo' AND shared = 1 ORDER BY id")
        if sum(len(entry.text) for entry in entries) <= budget:
            return entries
        terms = _stems(query)
        chosen = []
        for entry in sorted(entries, key=lambda e: (-len(terms & _stems(e.text)), -e.id)):
            if len(entry.text) <= budget:
                budget -= len(entry.text)
                chosen.append(entry)
        return sorted(chosen)

    # Ajustes y conversación guardada

    def get_state(self, key: str) -> str:
        with self._lock:
            row = self._db.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row[0] if row else ""

    def set_state(self, key: str, value: str) -> None:
        """Guarda un valor. Uno vacío elimina la fila."""
        if value:
            self._write("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", (key, value))
        else:
            self._write("DELETE FROM state WHERE key = ?", (key,))


def _today() -> str:
    return datetime.now().date().isoformat()
