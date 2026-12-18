"""Archivo local con datos ficticios y configuraciones independientes."""
from pathlib import Path
from unittest.mock import Mock

import pytest

from alfred.voice import glosario


def test_editar_vaciar_y_recuperar(tmp_path):
    path = tmp_path / "voz" / "glosario.txt"
    assert glosario.read(path) == glosario.DEFAULT
    assert not path.exists()
    value = glosario.save(path, " Ra\u0301pido, RÁPIDO\r\n C++, Wi-Fi , Control   PID\n")
    assert value == glosario.read(path) == "Rápido, C++, Wi-Fi, Control PID"
    assert glosario.save(path, "") == glosario.read(path) == ""
    assert path.read_bytes() == b"\n"
    assert glosario.save(path, glosario.DEFAULT) == glosario.DEFAULT


@pytest.mark.parametrize("text", [
    "<|es|>", "x\0a", "abc\u202e", "\t", "a"*41, "a"*2049,
    ",".join(map(str, range(25))), ",".join(str(i)*40 for i in range(6)),
])
def test_invalido_conserva_anterior(tmp_path, text):
    path = tmp_path / "datos"
    glosario.save(path, "Original")
    with pytest.raises(ValueError):
        glosario.save(path, text)
    assert glosario.read(path) == "Original"


@pytest.mark.parametrize("raw", [b"", b"\xff", b"A"*2049])
def test_archivo_danado_no_se_reescribe(tmp_path, raw):
    path = tmp_path / "datos"
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        glosario.read(path)
    assert path.read_bytes() == raw


def test_error_de_escritura_no_deja_residuos(tmp_path, monkeypatch):
    path = tmp_path / "datos"
    glosario.save(path, "Original")
    monkeypatch.setattr(Path, "replace", Mock(side_effect=PermissionError))
    with pytest.raises(PermissionError):
        glosario.save(path, "Cambio")
    assert list(tmp_path.iterdir()) == [path]
    assert glosario.read(path) == "Original"


def test_error_al_sincronizar_conserva_el_anterior(tmp_path, monkeypatch):
    path = tmp_path / "datos"
    glosario.save(path, "Original")
    sync = Mock(side_effect=OSError("fallo de disco simulado"))
    monkeypatch.setattr(glosario.os, "fsync", sync)
    with pytest.raises(OSError):
        glosario.save(path, "Cambio")
    sync.assert_called_once()
    assert glosario.read(path) == "Original"
    assert list(tmp_path.iterdir()) == [path]
