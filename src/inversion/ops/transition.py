"""Copia de transición de fase (forma de trabajar del titular, 2026-12-17: en cada paso de
fase, copia, revisión de todo, nuevo análisis y mejora del proceso).

La copia va al disco de copias, en `transiciones/<nombre>`, fuera de la poda de las diarias: base
de datos (volcado verificado con su manifiesto), raw y MLflow. Después se restaura en una base
temporal y los recuentos deben coincidir. Si ya existe una copia con ese nombre no se sobrescribe:
una transición se copia una vez. Se ejecuta dentro del contenedor de Dagster (allí están
`pg_dump` y el disco montado): `python -m inversion.ops.transition fase4-a-fase5`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from inversion.ops.backup import MARKER, Runner, backup, restore_test, target

NAME = re.compile(r"^fase\d+-a-fase\d+$")


def transition_copy(engine: sa.Engine, url: str, name: str, raw_dirs: Sequence[tuple[str, Path]],
                    root: str | Path | None = None, run: Runner = subprocess.run,
                    now: datetime | None = None) -> dict[str, Any]:  # fmt: skip
    if not NAME.match(name):
        raise ValueError(f"nombre de transición no válido: {name} (p. ej. fase4-a-fase5)")
    base = target(root)  # exige el disco de copias conectado (marca)
    dest = base / "transiciones" / name
    if (dest / "db").exists() and any((dest / "db").iterdir()):
        raise FileExistsError(f"la transición {name} ya tiene copia: no se sobrescribe")
    dest.mkdir(parents=True, exist_ok=True)
    (dest / MARKER).write_text(f"transicion {name}\n")
    day = (now or datetime.now(UTC)).astimezone(ZoneInfo("Europe/Madrid")).date()
    res = backup(engine, url, day, raw_dirs, root=dest, run=run)
    check = restore_test(engine, url, root=dest, run=run, scratch="inversion_transition_test")
    out = {"transicion": name, "dia": day.isoformat(), "copia": res.dump.name, "sha256": res.sha256,
           "recuentos": res.counts, "raw_ficheros": res.raw_files, "restauracion": "correcta",
           "recuentos_restaurados": check["recuentos"]}  # fmt: skip
    (dest / "transicion.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    return out


def main(argv: Sequence[str] | None = None) -> int:
    from inversion.core.config import data_dir

    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("uso: python -m inversion.ops.transition faseN-a-faseM", file=sys.stderr)
        return 2
    url = os.environ["INVERSION_DATABASE_URL"]
    dirs = [("raw", data_dir() / "raw"), ("mlflow", data_dir() / "mlflow")]
    out = transition_copy(sa.create_engine(url), url, args[0], dirs)
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
