"""Instalación explícita y verificación local antes de cargar los dos motores."""
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from .hashes import SERENA_FILES, SMALL_FILES, WHISPER_FILES

MODELS = Path(__file__).resolve().parents[3] / "models"
WHISPER = MODELS / "whisper-base"
SMALL = MODELS / "whisper-small"
SERENA = MODELS / "supertonic-3"
WHISPER_URL = "https://huggingface.co/Systran/faster-whisper-base/resolve/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66/"
SMALL_URL = "https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/"
SERENA_URL = "https://huggingface.co/supertone-oss-archive/supertonic-3/resolve/aafc6e32416a594460b32413efc49d7fe4ce6d46/"


def matches(path: Path, name: str, files=WHISPER_FILES) -> bool:
    size, expected = files[name]
    if not path.is_file() or path.stat().st_size != size:
        return False
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest() == expected


def verify(folder: Path, files=WHISPER_FILES) -> bool:
    return all(matches(folder / name, name, files) for name in files)


def install(folder, files, base):
    for name, (size, _) in files.items():
        dest = folder / name
        if matches(dest, name, files):
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        print(f"Descargando {name} ({size / 1e6:.1f} MB)", flush=True)
        tmp = NamedTemporaryFile(dir=dest.parent, delete=False)
        path = Path(tmp.name)
        try:
            with tmp, urlopen(base + name, timeout=120) as source:
                if not source.geturl().startswith("https://"):
                    raise ValueError("Conexión no segura.")
                while chunk := source.read(1024 * 1024):
                    if tmp.tell() + len(chunk) > size:
                        raise ValueError("Tamaño inesperado.")
                    tmp.write(chunk)
            if not matches(path, name, files):
                raise ValueError("Archivo incorrecto.")
            path.replace(dest)
        finally:
            path.unlink(missing_ok=True)


def whisper(model):
    if model == "small":
        return SMALL, SMALL_FILES, SMALL_URL
    if model == "base":
        return WHISPER, WHISPER_FILES, WHISPER_URL
    raise ValueError("Modelo de dictado desconocido.")


def default_model():
    # La descarga crea la carpeta antes de terminar. La carga verifica después
    # tamaño y SHA-256 del modelo elegido, fuera del hilo de la interfaz.
    if not all((SMALL / name).is_file() for name in SMALL_FILES):
        if all((WHISPER / name).is_file() for name in WHISPER_FILES):
            return "base"
    return "small"


def prepare(download=False, model="small"):
    ok = True
    for folder, files, url in (whisper(model), (SERENA, SERENA_FILES, SERENA_URL)):
        if download:
            install(folder, files, url)
        valid = verify(folder, files)
        print(folder.name, "verificado" if valid else "incompleto o dañado")
        ok = ok and valid
    return ok
