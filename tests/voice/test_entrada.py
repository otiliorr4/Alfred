"""Entrada de voz sin modelos, hardware, red ni archivos del usuario."""
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import voz


@pytest.mark.parametrize("flag,valid", [("--verificar", True), ("--verificar", False), ("--descargar", True)])
def test_modelless_commands(monkeypatch, flag, valid):
    monkeypatch.setattr(sys, "argv", ["voz.py", flag])
    prepare = Mock(return_value=valid)
    monkeypatch.setattr(voz, "prepare", prepare)
    monkeypatch.setattr(voz, "data_folder", Mock(side_effect=AssertionError))
    assert voz.main() == (0 if valid else 1)
    prepare.assert_called_once_with(flag == "--descargar", "small")


@pytest.mark.parametrize("model", ["small", "base"])
def test_modelo_explicito(monkeypatch, tmp_path, model):
    start = Mock()
    monkeypatch.setitem(sys.modules, "alfred.voice.ventana", SimpleNamespace(iniciar=start))
    monkeypatch.setattr(voz, "data_folder", lambda: tmp_path)
    monkeypatch.setattr(voz, "configurar_logging", Mock())
    prepare = Mock(return_value=True)
    monkeypatch.setattr(voz, "prepare", prepare)
    monkeypatch.setattr(sys, "argv", ["voz.py", "--modelo", model])
    assert voz.main() == 0
    start.assert_called_once_with(model)
    prepare.assert_not_called()
    monkeypatch.setattr(sys, "argv", ["voz.py", "--modelo", model, "--verificar"])
    assert voz.main() == 0
    prepare.assert_called_once_with(False, model)
    start.assert_called_once()


def test_download_failure_is_not_printed(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["voz.py", "--descargar"])
    monkeypatch.setattr(voz, "prepare", Mock(side_effect=OSError("datos privados")))
    assert voz.main() == 1
    assert "datos privados" not in capsys.readouterr().out


@pytest.mark.parametrize("error", [None, ImportError("contenido privado")])
def test_window_log_is_separate_and_private(tmp_path, monkeypatch, caplog, capsys, error):
    monkeypatch.setattr(voz, "default_model", lambda: "small")
    start = Mock(side_effect=error)
    monkeypatch.setitem(sys.modules, "alfred.voice.ventana", SimpleNamespace(iniciar=start))
    monkeypatch.setattr(sys, "argv", ["voz.py"])
    monkeypatch.setattr(voz, "data_folder", lambda: tmp_path)
    setup = Mock()
    monkeypatch.setattr(voz, "configurar_logging", setup)
    assert voz.main() == int(error is not None)
    setup.assert_called_once_with(tmp_path / "logs" / "voz")
    start.assert_called_once_with("small")
    if error:
        assert "ImportError" in caplog.text
        assert "contenido privado" not in caplog.text + capsys.readouterr().out
