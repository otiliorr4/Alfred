"""Diagnóstico local limitado a eventos técnicos del espacio alfred."""

import logging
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
