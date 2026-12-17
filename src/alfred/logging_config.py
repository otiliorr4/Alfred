"""Diagnóstico local limitado a eventos técnicos del espacio alfred."""

import logging
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path


def configurar_logging(folder: Path):
    logger = logging.getLogger("alfred")
    logger.propagate = False
    if logger.handlers:
        return
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        folder / "alfred.log", maxBytes=256_000, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    ))
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)


def origin(exc: BaseException) -> str:
    """Tipo y lugar de un error. Su mensaje se omite porque puede contener datos privados."""
    frames = traceback.extract_tb(exc.__traceback__)
    own = [frame for frame in frames if Path(frame.filename).parent.name in ("alfred", "tools", "voice")]
    if not (own or frames):
        return type(exc).__name__
    frame = (own or frames)[-1]
    return f"{type(exc).__name__} en {Path(frame.filename).name}:{frame.lineno}"
