import sqlite3
import threading

import pytest

from alfred import memory as store
from alfred.memory import Entry, Memory, StoreTooNew

V02 = """CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('recuerdo', 'tarea')),
    body TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 400)
)"""


def pairs(entries):
    return [(entry.id, entry.text) for entry in entries]


def test_persistence_edit_delete_and_order(memory, tmp_path):
    old = memory.add("recuerdo", "Diseño de filtros")
    new = memory.add("recuerdo", "Práctica de física", shared=True)
    task = memory.add("tarea", "Iniciar informe")
    memory.edit("tarea", task, "Revisar informe")
    memory.edit("recuerdo", old, "  Diseño de circuitos  ")
    assert pairs(memory.list("recuerdo")) == [(new, "Práctica de física"), (old, "Diseño de circuitos")]
    memory.delete("recuerdo", new)
    memory.close()
    reopened = Memory(tmp_path / "data" / "alfred.sqlite3")
    try:
        assert pairs(reopened.list("recuerdo")) == [(old, "Diseño de circuitos")]
        assert pairs(reopened.list("tarea")) == [(task, "Revisar informe")]
        assert reopened.context("física") == []
        reopened.delete("tarea", task)
        assert reopened.add("tarea", "Otro informe") > task
    finally:
        reopened.close()
    with pytest.raises(sqlite3.ProgrammingError):
        reopened.list("tarea")


def test_missing_folders_are_created(tmp_path):
    Memory(tmp_path / "a" / "b" / "c.sqlite3").close()
    assert (tmp_path / "a" / "b" / "c.sqlite3").exists()


@pytest.mark.parametrize("text", [
    "", "  ", None, 1, "a" * 401, "a\n", "uno\r", "a\x00", "a\x1b[2J",
    "a‮", "a ", "a\ud800", "‍", "a​",
])
def test_invalid_text_never_changes_storage(memory, text):
    original = "é" * 400
    key = memory.add("recuerdo", original)
    with pytest.raises(ValueError):
        memory.add("tarea", text)
    with pytest.raises(ValueError):
        memory.edit("recuerdo", key, text)
    assert pairs(memory.list("recuerdo")) == [(key, original)]
    assert memory.list("tarea") == []


def test_compound_emoji_and_tabs_are_accepted(memory):
    """P3: la v0.2 los rechazaba con un mensaje sobre «controles»."""
    memory.add("recuerdo", "Programo 👨‍💻\ten casa ❤️")
    assert memory.list("recuerdo")[0].text == "Programo 👨‍💻 en casa ❤️"


def test_kind_and_id_are_validated(memory):
    first = memory.add("tarea", "Entregar")
    for key in [0, -1, 2**63, "1", True, None, first + 1]:
        for change in (
            lambda: memory.delete("tarea", key), lambda: memory.edit("tarea", key, "Nuevo"),
            lambda: memory.get("tarea", key), lambda: memory.share(key, True),
        ):
            with pytest.raises(ValueError):
                change()
    for kind in ["recuerdo", "otro", None]:
        with pytest.raises(ValueError):
            memory.delete(kind, first)
        with pytest.raises(ValueError):
            memory.edit(kind, first, "Nuevo")
    for change in (
        lambda: memory.list("otros"), lambda: memory.add("otro", "Ejemplo"), lambda: memory.share(first, True)
    ):
        with pytest.raises(ValueError):
            change()
    assert pairs(memory.list("tarea")) == [(first, "Entregar")]


def test_user_text_is_only_data(memory):
    raw = "'); DROP TABLE entries; --"
    key = memory.add("recuerdo", raw)
    assert pairs(memory.list("recuerdo")) == [(key, raw)]


# Qué acompaña a la conversación


def test_only_authorized_memories_are_offered_and_in_a_stable_order(memory):
    keys = [memory.add("recuerdo", f"Dato {n}", shared=value) for n, value in enumerate([True, False, None, True])]
    memory.add("tarea", "Dato pendiente")
    assert [e.id for e in memory.context("pendiente")] == [keys[0], keys[3]]
    assert [e.id for e in memory.undecided(5)] == [keys[2]]
    memory.share(keys[1], True)
    memory.share(keys[0], False)
    assert [e.id for e in memory.context("")] == [keys[1], keys[3]]


def test_when_they_do_not_fit_relevance_wins_then_recency(memory):
    best = memory.add("recuerdo", "Mis exámenes son en diciembre", shared=True)
    for n in range(5):
        memory.add("recuerdo", f"Relleno número {n}", shared=True)
    last = memory.add("recuerdo", "Relleno número final", shared=True)
    chosen = memory.context("¿Cuándo es mi EXAMEN?", budget=50)
    assert [entry.id for entry in chosen] == [best, last]
    assert sum(len(entry.text) for entry in chosen) <= 50


def test_a_memory_that_does_not_fit_leaves_room_for_others(memory):
    memory.add("recuerdo", "dron " * 40, shared=True)
    short = memory.add("recuerdo", "Otra cosa", shared=True)
    assert [entry.id for entry in memory.context("drones", budget=60)] == [short]


# Versiones de la base


def v02_database(path):
    with sqlite3.connect(path) as db:
        db.execute(V02)
        db.executemany(
            "INSERT INTO entries (kind, body) VALUES (?, ?)",
            [("recuerdo", "Uno"), ("tarea", "Dos"), ("recuerdo", "Tres"), ("recuerdo", "Borrado")],
        )
        db.execute("DELETE FROM entries WHERE id = 4")
    db.close()


def test_v02_data_is_kept_and_nothing_is_shared_by_default(tmp_path):
    """P2-8: los datos de la v0.2 se conservan y siguen sin salir del equipo."""
    path = tmp_path / "v02.sqlite3"
    v02_database(path)
    for _ in range(2):  # Abrirla otra vez no repite la migración
        db = Memory(path)
        try:
            assert db.list("recuerdo") == [Entry(3, "Tres", None, ""), Entry(1, "Uno", None, "")]
            assert pairs(db.list("tarea")) == [(2, "Dos")]
            assert db.context("uno tres") == []
        finally:
            db.close()
    db = Memory(path)
    try:
        assert db.add("tarea", "Nueva") == 5  # El ID 4 ya se usó y no se recicla
    finally:
        db.close()


def test_going_back_to_v02_still_works(tmp_path):
    path = tmp_path / "ida_y_vuelta.sqlite3"
    Memory(path).close()
    with sqlite3.connect(path) as old:
        old.execute(V02)
        old.execute("INSERT INTO entries (kind, body) VALUES ('recuerdo', 'Desde la v0.2')")
    old.close()
    db = Memory(path)
    try:
        assert db.undecided(5) == [Entry(1, "Desde la v0.2", None, "")]
    finally:
        db.close()


def test_a_failed_migration_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "v02.sqlite3"
    v02_database(path)
    broken = ((*store._MIGRATIONS[0], "CREATE TABLE state (esto no es SQL"),)
    with monkeypatch.context() as patch:
        patch.setattr(store, "_MIGRATIONS", broken)
        with pytest.raises(sqlite3.Error):
            Memory(path)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (0,)
        assert [row[1] for row in db.execute("PRAGMA table_info(entries)")] == ["id", "kind", "body"]
    db.close()
    db = Memory(path)
    assert len(db.list("recuerdo")) == 2
    db.close()


def test_a_newer_database_is_not_touched(tmp_path):
    path = tmp_path / "futura.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version = 99")
    db.close()
    with pytest.raises(StoreTooNew):
        Memory(path)


def test_deleted_text_does_not_stay_in_the_file(memory, tmp_path):
    """`secure_delete` sobrescribe lo borrado. No cubre copias de seguridad ajenas a Alfred."""
    key = memory.add("recuerdo", "palabra-irrepetible")
    memory.set_state("conversacion", "charla-irrepetible")
    memory.delete("recuerdo", key)
    memory.set_state("conversacion", "")
    memory.close()
    for file in (tmp_path / "data").iterdir():
        assert b"irrepetible" not in file.read_bytes()


# Ajustes y concurrencia


def test_state_values(memory):
    assert memory.get_state("x") == ""
    memory.set_state("x", "1")
    memory.set_state("x", "2")
    assert memory.get_state("x") == "2"
    memory.set_state("x", "")
    assert memory.get_state("x") == ""


def test_several_threads_can_write(memory):
    threads = [
        threading.Thread(target=lambda: [memory.add("tarea", "x") for _ in range(25)]) for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert len({entry.id for entry in memory.list("tarea")}) == 100
