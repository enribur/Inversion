"""Salud de la máquina (hito 3.0; docs/diseno.md §15.6: espacio en disco y servicio caído).

Lo que ya estaba cubierto: Dagster caído o el Mac apagado (la señal de vida externa deja de llegar
y avisa por su cuenta) y la base de datos caída (el trabajo falla, `/fail` a la señal externa).
Lo que faltaba:
- **Disco**: el del Mac (base de datos, raw y MLflow viven en `INVERSION_DATA_DIR`), el de Docker
  y el de copias. Aviso por debajo del 15 % o de 20 GB libres; urgente por debajo del 5 % o 5 GB:
  con el disco lleno, PostgreSQL se detiene y las copias fallan.
- **MLflow**: no participa en la operación diaria, pero sin él no se registran experimentos.
Una alerta por tipo y texto cada 20 horas (`raise_alert_once`).
"""

from __future__ import annotations

import os
import shutil
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import sqlalchemy as sa

from inversion.guard import killswitch as K
from inversion.ops.backup import MARKER
from inversion.ops.heartbeat import USER_AGENT

GB = 1024**3
WARN = (0.15, 20 * GB)  # (fracción libre, bytes libres)
URGENT = (0.05, 5 * GB)
MLFLOW_HEALTH = "http://mlflow:5000/health"


@dataclass(frozen=True)
class Disk:
    label: str
    path: str
    total: int
    free: int

    @property
    def level(self) -> str | None:
        frac = self.free / self.total if self.total else 0.0
        if frac < URGENT[0] or self.free < URGENT[1]:
            return "urgente"
        if frac < WARN[0] or self.free < WARN[1]:
            return "aviso"
        return None

    def text(self) -> str:
        pct = self.free / self.total * 100 if self.total else 0.0
        free, total = self.free / GB, self.total / GB
        return f"{self.label}: {free:.0f} GB libres de {total:.0f} GB ({pct:.0f} %)"


def default_disks(env: dict[str, str] | None = None) -> list[tuple[str, str]]:
    env = dict(os.environ) if env is None else env
    data = env.get("INVERSION_DATA_DIR", "/data")
    out = [("disco del Mac (datos)", str(Path(data) / "raw")), ("disco de Docker", "/")]
    backup = env.get("INVERSION_BACKUP_DIR", "")
    # Solo con la marca del disco (como la copia): si el volumen externo se desmonta y la carpeta
    # sigue existiendo, se mediría el disco del Mac sin avisar (revisión independiente 3.5).
    if backup and (Path(backup) / MARKER).is_file():
        out.append(("disco de copias", backup))
    return out


def backup_disk_missing(env: dict[str, str] | None = None) -> bool:
    env = dict(os.environ) if env is None else env
    backup = env.get("INVERSION_BACKUP_DIR", "")
    return bool(backup) and not (Path(backup) / MARKER).is_file()


Usage = Callable[[str], tuple[int, int, int]]


def measure(disks: list[tuple[str, str]], usage: Usage = shutil.disk_usage) -> list[Disk]:
    out = []
    for label, path in disks:
        try:
            total, _used, free = usage(path)
        except OSError:
            continue  # disco de copias desconectado: lo avisa la copia de las 03:30
        out.append(Disk(label, path, int(total), int(free)))
    return out


def mlflow_up(url: str = MLFLOW_HEALTH, timeout: float = 5.0) -> bool:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return bool(200 <= resp.status < 300)
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def check(engine: sa.Engine, now: datetime, disks: list[Disk] | None = None,
          mlflow: Callable[[], bool] = mlflow_up) -> str:  # fmt: skip
    disks = measure(default_disks()) if disks is None else disks
    lines = [d.text() for d in disks]
    missing = backup_disk_missing()
    if missing:
        lines.append("disco de copias: NO montado")
    up = mlflow()
    with engine.begin() as conn:
        size = conn.execute(sa.text("SELECT pg_database_size(current_database())")).scalar()
        for d in disks:
            if d.level:
                K.raise_alert_once(conn, K.SYSTEM, d.level, "disco", f"poco espacio: {d.text()}",
                                   now)  # fmt: skip
        if missing:
            K.raise_alert_once(conn, K.SYSTEM, "aviso", "disco",
                               "disco de copias no montado: no habrá copia", now)  # fmt: skip
        if not up:
            K.raise_alert_once(conn, K.SYSTEM, "aviso", "servicio_caido",
                               "MLflow no responde (registro de experimentos)", now)  # fmt: skip
    lines.append(f"base de datos: {int(size or 0) / GB:.1f} GB")
    lines.append("MLflow: " + ("responde" if up else "NO responde"))
    return "; ".join(lines)
