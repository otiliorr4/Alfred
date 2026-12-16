from datetime import datetime
from pathlib import Path
from shutil import disk_usage

import psutil


def obtener_fecha_hora() -> dict:
    return {"fecha_hora_local": datetime.now().isoformat(timespec="seconds")}


def obtener_espacio_disco() -> dict:
    home = Path.home()
    # En Windows basta consultar la unidad, sin acceder a la carpeta del usuario.
    unidad = disk_usage(home.anchor if home.drive else home)
    return {
        "total_gib": round(unidad.total / 1024**3, 2),
        "libre_gib": round(unidad.free / 1024**3, 2),
    }


def obtener_estado_pc() -> dict:
    cpu = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory()
    bateria = psutil.sensors_battery()
    return {
        "cpu_porcentaje": cpu,
        "ram_total_gib": round(ram.total / 1024**3, 2),
        "ram_disponible_gib": round(ram.available / 1024**3, 2),
        "ram_uso_porcentaje": ram.percent,
        "bateria_porcentaje": bateria.percent if bateria is not None else None,
    }
