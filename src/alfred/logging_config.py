import logging
from pathlib import Path


def configurar_logging():
    logger = logging.getLogger("alfred")

    if logger.handlers:
        return

    carpeta_logs = Path(__file__).resolve().parents[2] / "logs"
    carpeta_logs.mkdir(exist_ok=True)

    archivo_log = carpeta_logs / "alfred.log"

    handler = logging.FileHandler(
        archivo_log,
        encoding="utf-8",
    )

    formato = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )

    handler.setFormatter(formato)

    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.propagate = False