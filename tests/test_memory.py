import pytest

from alfred.memory import Memory


@pytest.fixture
def memory(tmp_path):
    db = Memory(tmp_path / "data" / "alfred.sqlite3")
    try:
        yield db
    finally:
        db.close()


def test_persistence_edit_delete_and_order(memory, tmp_path):
    old = memory.add("recuerdo", "Diseño de filtros")
    new = memory.add("recuerdo", "Práctica de física")
    task = memory.add("tarea", "Iniciar informe")
    memory.edit("tarea", task, "Revisar informe")
    memory.edit("recuerdo", old, "  Diseño de circuitos  ")
    assert memory.list("recuerdo") == [
        (new, "Práctica de física"), (old, "Diseño de circuitos")
    ]
    memory.delete("recuerdo", new)
    memory.close()
    reopened = Memory(tmp_path / "data" / "alfred.sqlite3")
    try:
        assert reopened.list("recuerdo") == [(old, "Diseño de circuitos")]
        assert reopened.list("tarea") == [(task, "Revisar informe")]
        assert reopened.relevant("física") == []
        assert reopened.relevant("filtros") == []
        reopened.delete("tarea", task)
        assert reopened.add("tarea", "Otro informe") > task
    finally:
        reopened.close()


@pytest.mark.parametrize("text", [
    "", "  ", None, 1, "a" * 401, "a\n", "uno\r", "a\x00", "a\x1b[2J",
    "a\u202e", "a\u2028", "a\ud800",
])
def test_invalid_text_never_changes_storage(memory, text):
    original = "é" * 400
    key = memory.add("recuerdo", original)
    with pytest.raises(ValueError):
        memory.add("tarea", text)
    with pytest.raises(ValueError):
        memory.edit("recuerdo", key, text)
    assert memory.list("recuerdo") == [(key, original)]
    assert memory.list("tarea") == []


def test_kind_and_id_are_validated(memory):
    first = memory.add("tarea", "Entregar")
    for key in [0, -1, 2**63, "1", True, None, first + 1]:
        with pytest.raises(ValueError):
            memory.delete("tarea", key)
        with pytest.raises(ValueError):
            memory.edit("tarea", key, "Nuevo")
    for kind in ["recuerdo", "otro", None]:
        with pytest.raises(ValueError):
            memory.delete(kind, first)
        with pytest.raises(ValueError):
            memory.edit(kind, first, "Nuevo")
    with pytest.raises(ValueError):
        memory.list("otros")
    with pytest.raises(ValueError):
        memory.add("otro", "Ejemplo")
    assert memory.list("tarea") == [(first, "Entregar")]


def test_retrieval_normalizes_and_limits_personal_context(memory):
    name = memory.add("recuerdo", "Me llamo Ada")
    style = memory.add("recuerdo", "Prefiero respuestas breves")
    best = memory.add("recuerdo", "Robótica móvil")
    others = [memory.add("recuerdo", f"Robótica {i}") for i in range(6)]
    memory.add("tarea", "Robótica móvil")
    assert [i for i, _ in memory.relevant("ROBOTICA movi\u0301l")] == [
        best, *others[-3:][::-1]
    ]
    assert memory.relevant("¿Cuál es mi nombre?") == [(name, "Me llamo Ada")]
    assert memory.relevant("¿Mis preferencias?") == [(style, "Prefiero respuestas breves")]
    assert memory.relevant("¿Qué sabes de mí?") == []
    assert memory.relevant("Otra cosa") == []


def test_user_text_is_only_data(memory):
    raw = "'); DROP TABLE entries; --"
    key = memory.add("recuerdo", raw)
    assert memory.list("recuerdo") == [(key, raw)]
