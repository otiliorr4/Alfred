"""Descargas en memoria. Los archivos del perfil y los pesos reales quedan fuera."""
from hashlib import sha256
from io import BytesIO
from unittest.mock import Mock

import pytest

from alfred.voice import modelo


def response(data):
    stream = BytesIO(data)
    stream.geturl = lambda: "https://example.invalid/pesos"
    return stream


def test_descargar_verificar_y_reutilizar(tmp_path, monkeypatch):
    files = {"onnx/test.bin": (3, sha256(b"abc").hexdigest())}
    download = Mock(return_value=response(b"abc"))
    monkeypatch.setattr(modelo, "urlopen", download)
    for _ in range(2):
        modelo.install(tmp_path, files, "https://example.invalid/")
        assert modelo.verify(tmp_path, files)
    download.assert_called_once()
    (tmp_path / "onnx/test.bin").write_bytes(b"xyz")
    assert not modelo.verify(tmp_path, files)


@pytest.mark.parametrize("data", [b"ab", b"xyz", b"abcd"])
def test_descarga_incorrecta_no_sustituye_ni_deja_temporales(tmp_path, monkeypatch, data):
    files = {"modelo": (3, sha256(b"abc").hexdigest())}
    dest = tmp_path / "modelo"
    dest.write_bytes(b"anterior")
    monkeypatch.setattr(modelo, "urlopen", lambda *a, **kw: response(data))
    with pytest.raises(ValueError):
        modelo.install(tmp_path, files, "https://example.invalid/")
    assert list(tmp_path.iterdir()) == [dest]
    assert dest.read_bytes() == b"anterior"


def test_verificar_sin_modelos_no_inicia_la_descarga(tmp_path, monkeypatch):
    monkeypatch.setattr(modelo, "SMALL", tmp_path / "small")
    monkeypatch.setattr(modelo, "WHISPER", tmp_path / "stt")
    monkeypatch.setattr(modelo, "SERENA", tmp_path / "tts")
    download = Mock(side_effect=AssertionError)
    monkeypatch.setattr(modelo, "urlopen", download)
    assert not modelo.prepare()
    download.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_instalacion_anterior_y_modelo_preferido(tmp_path, monkeypatch):
    monkeypatch.setattr(modelo, "SMALL", tmp_path / "small")
    monkeypatch.setattr(modelo, "WHISPER", tmp_path / "base")
    assert modelo.default_model() == "small"
    modelo.WHISPER.mkdir()
    for name in modelo.WHISPER_FILES:
        (modelo.WHISPER / name).touch()
    assert modelo.default_model() == "base"
    modelo.SMALL.mkdir()
    assert modelo.default_model() == "base"
    for name in modelo.SMALL_FILES:
        (modelo.SMALL / name).touch()
    # Un modelo completo pero dañado debe fallar la verificación, sin ocultarlo.
    assert modelo.default_model() == "small"
    assert not modelo.verify(modelo.SMALL, modelo.SMALL_FILES)
    for name in modelo.SMALL_FILES:
        (modelo.SMALL / name).unlink()
        assert modelo.default_model() == "base"
        (modelo.SMALL / name).touch()
    with pytest.raises(ValueError):
        modelo.whisper("../otro")


def test_descarga_interrumpida_conserva_base(tmp_path, monkeypatch):
    monkeypatch.setattr(modelo, "SMALL", tmp_path / "small")
    monkeypatch.setattr(modelo, "WHISPER", tmp_path / "base")
    monkeypatch.setattr(modelo, "WHISPER_FILES", {"model.bin": (3, sha256(b"abc").hexdigest())})
    modelo.WHISPER.mkdir()
    (modelo.WHISPER / "model.bin").write_bytes(b"abc")
    download = Mock(side_effect=OSError)
    monkeypatch.setattr(modelo, "urlopen", download)
    with pytest.raises(OSError):
        modelo.prepare(download=True)
    assert modelo.SMALL.is_dir()
    assert modelo.default_model() == "base"
    assert modelo.verify(*modelo.whisper("base")[:2])
    assert download.call_count == 1


@pytest.mark.parametrize("name", ["base", "small"])
def test_descarga_solo_eleccion_y_serena(name, monkeypatch):
    install = Mock()
    monkeypatch.setattr(modelo, "install", install)
    monkeypatch.setattr(modelo, "verify", Mock(return_value=True))
    assert modelo.prepare(True, name)
    expected = ((modelo.SMALL, modelo.SMALL_FILES, modelo.SMALL_URL) if name == "small"
                else (modelo.WHISPER, modelo.WHISPER_FILES, modelo.WHISPER_URL))
    assert [call.args for call in install.call_args_list] == [
        expected, (modelo.SERENA, modelo.SERENA_FILES, modelo.SERENA_URL)]
