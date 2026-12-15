"""Almacén local. Solo la interfaz decide qué guardar y qué enviar al modelo."""

from __future__ import annotations

import heapq
import re
import sqlite3
import unicodedata
from pathlib import Path


def _kind(kind: str) -> str:
    if kind not in ("recuerdo", "tarea"):
        raise ValueError("Usa recuerdo o tarea.")
    return kind


def _id(value: int) -> int:
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("Identificador inválido.")
    return value


def _text(text: str) -> str:
    if (
        not isinstance(text, str)
        or not 1 <= len(text) <= 400
        or not text.strip()
        or any(unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for ch in text)
    ):
        raise ValueError("Usa de 1 a 400 caracteres en una línea sin controles.")
    return text.strip()


_ACCENTS = str.maketrans("áéíóúü", "aeiouu")
_COMMON = frozenset(
    "al como con cual cuando de del donde el en es esta fue hay la las lo los me mi "
    "mis para por que se sin sobre su sus te tengo un una unos unas yo recuerdas "
    "recuerda dime sabes favor".split()
)
_ALIASES = {
    "llamo": "nombre",
    "llamas": "nombre",
    "prefiero": "preferencias",
    "prefieres": "preferencias",
    "preferencia": "preferencias",
    "gustan": "gusta",
}


def _words(value: str) -> set[str]:
    normalized = unicodedata.normalize("NFC", value).casefold().translate(_ACCENTS)
    return {
        _ALIASES.get(word, word)
        for word in re.findall(r"\w{2,}", normalized)
        if word not in _COMMON
    }


class Memory:
    """Recuerdos y tareas de una persona. Los identificadores nunca se reutilizan."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        try:
            self._db.execute("PRAGMA secure_delete = ON")
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL CHECK (kind IN ('recuerdo', 'tarea')),
                    body TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 400)
                )"""
            )
        except sqlite3.Error:
            self.close()
            raise

    def close(self) -> None:
        self._db.close()

    def add(self, kind: str, text: str) -> int:
        with self._db:
            cursor = self._db.execute(
                "INSERT INTO entries (kind, body) VALUES (?, ?)",
                (_kind(kind), _text(text)),
            )
            return cursor.lastrowid

    def edit(self, kind: str, id: int, text: str) -> None:
        with self._db:
            cursor = self._db.execute(
                "UPDATE entries SET body = ? WHERE kind = ? AND id = ?",
                (_text(text), _kind(kind), _id(id)),
            )
            if not cursor.rowcount:
                raise ValueError("No existe esa entrada.")

    def delete(self, kind: str, id: int) -> None:
        with self._db:
            cursor = self._db.execute(
                "DELETE FROM entries WHERE kind = ? AND id = ?", (_kind(kind), _id(id))
            )
            if not cursor.rowcount:
                raise ValueError("No existe esa entrada.")

    def list(self, kind: str) -> list[tuple[int, str]]:
        rows = self._db.execute(
            "SELECT id, body FROM entries WHERE kind = ? ORDER BY id DESC",
            (_kind(kind),),
        )
        return [(number, _text(body)) for number, body in rows]

    def relevant(self, query: str) -> list[tuple[int, str]]:
        """Selección local por coincidencias de palabras. Desempata por recencia."""
        if not isinstance(query, str):
            raise ValueError("Consulta inválida.")
        terms = _words(query)
        if not terms:
            return []
        rows = self._db.execute("SELECT id, body FROM entries WHERE kind = 'recuerdo'")
        matches = (
            (score, number, body)
            for number, body in rows
            if (score := len(terms & _words(_text(body))))
        )
        return [(number, body) for _, number, body in heapq.nlargest(4, matches)]
