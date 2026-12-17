"""Copias de seguridad diarias (hito 2.6; titular: disco externo).

- Destino: `INVERSION_BACKUP_DIR`, que debe contener el fichero marca `.inversion-backup` (lo crea
  el titular una vez en el disco externo). Sin la marca, el disco no está conectado: no se copia
  nada (nunca al disco interno por error) y se avisa.
- Base de datos: `pg_dump` en formato custom, verificado con `pg_restore --list`, con su sha256 y el
  recuento de las tablas del libro y del registro de ensayos en un manifiesto.
- Raw y MLflow: instantánea por día con enlaces duros a la anterior para lo que no cambia.
- Retención: las 14 últimas diarias y la primera de cada mes durante 12 meses.
- Prueba de restauración (semanal): la última copia se restaura en una base temporal (con los pasos
  de TimescaleDB) y los recuentos deben coincidir con el manifiesto.
La contraseña de la base va por `PGPASSWORD` al proceso hijo, nunca en la línea de órdenes.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy.engine import make_url

MARKER = ".inversion-backup"
COUNTED = ("portfolio_event", "risk_decision", "order_plan", "order_submission", "trial_ledger")
KEEP_DAILY, KEEP_MONTHLY = 14, 12
Runner = Callable[..., subprocess.CompletedProcess[str]]


class TargetMissing(RuntimeError):
    """El disco de copias no está conectado (falta la marca)."""


@dataclass(frozen=True)
class BackupResult:
    day: date
    dump: Path
    sha256: str
    counts: dict[str, int]
    raw_files: int
    linked: int


def target(root: str | Path | None = None) -> Path:
    raw = str(root) if root is not None else os.environ.get("INVERSION_BACKUP_DIR", "")
    # Path("") es «.»: sin este control, una variable vacía buscaría la marca en la carpeta actual.
    if not raw.strip():
        raise TargetMissing("sin disco de copias: INVERSION_BACKUP_DIR sin definir")
    base = Path(raw)
    if not base.is_absolute() or not (base / MARKER).is_file():
        raise TargetMissing(f"sin disco de copias: falta {MARKER} en {base}")
    return base


def _pg(url: str) -> tuple[list[str], dict[str, str]]:
    """Argumentos de conexión de libpq y entorno con la contraseña (fuera de argv)."""
    u = make_url(url)
    args = ["--host", u.host or "localhost", "--port", str(u.port or 5432),
            "--username", u.username or "postgres"]  # fmt: skip
    env = {**os.environ, "PGPASSWORD": u.password or ""}
    return args, env


def _counts(engine: sa.Engine) -> dict[str, int]:
    with engine.connect() as conn:
        return {t: int(conn.execute(sa.text(f'SELECT count(*) FROM "{t}"')).scalar() or 0)
                for t in COUNTED}  # fmt: skip


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_dir(src: Path, dest_root: Path, day: date) -> tuple[int, int]:
    """Copia `src` en `dest_root/<día>`, con enlaces duros a la instantánea anterior para los
    ficheros iguales (misma ruta, tamaño y fecha). Devuelve (ficheros, enlazados)."""
    dest = dest_root / day.isoformat()
    prev = sorted(p for p in dest_root.glob("????-??-??") if p.name < day.isoformat())
    last = prev[-1] if prev else None
    tmp = dest.with_name(dest.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    files = linked = 0
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = f.relative_to(src)
        out = tmp / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        st = f.stat()
        old = last / rel if last else None
        if old is not None and old.is_file() and (o := old.stat()).st_size == st.st_size \
                and int(o.st_mtime) == int(st.st_mtime):  # fmt: skip
            os.link(old, out)
            linked += 1
        else:
            shutil.copy2(f, out)
        files += 1
    if dest.exists():
        shutil.rmtree(dest)
    tmp.rename(dest)
    return files, linked


def backup(
    engine: sa.Engine, url: str, day: date, raw_dirs: Sequence[tuple[str, Path]],
    root: str | Path | None = None, run: Runner = subprocess.run,
) -> BackupResult:  # fmt: skip
    base = target(root)
    (base / "db").mkdir(exist_ok=True)
    name = make_url(url).database or "inversion"
    dump = base / "db" / f"{name}-{day.isoformat()}.dump"
    part = dump.with_suffix(".dump.part")
    counts = _counts(engine)
    args, env = _pg(url)
    run(["pg_dump", *args, "--format=custom", "--file", str(part), name], env=env, check=True,
        capture_output=True, text=True)  # fmt: skip
    listing = run(["pg_restore", "--list", str(part)], env=env, check=True, capture_output=True,
                  text=True)  # fmt: skip
    if "TABLE DATA" not in listing.stdout:
        raise RuntimeError("la copia no contiene datos de tablas: se descarta")
    part.rename(dump)
    digest = _sha(dump)
    files = linked = 0
    for label, src in raw_dirs:
        if not src.is_dir():  # antes se omitía en silencio y la copia salía «OK» sin esos datos
            raise RuntimeError(f"copia incompleta: falta el directorio {label} ({src})")
        f, ln = snapshot_dir(src, base / label, day)
        files, linked = files + f, linked + ln
    manifest = {"day": day.isoformat(), "dump": dump.name, "sha256": digest, "counts": counts,
                "raw_files": files}  # fmt: skip
    (base / "db" / f"{name}-{day.isoformat()}.json").write_text(json.dumps(manifest, indent=1))
    prune(base, day)
    return BackupResult(day, dump, digest, counts, files, linked)


def _keep(days: Sequence[date], today: date) -> set[date]:
    keep = set(sorted(days)[-KEEP_DAILY:])
    first_of_month: dict[tuple[int, int], date] = {}
    for d in sorted(days):
        first_of_month.setdefault((d.year, d.month), d)
    horizon = today - timedelta(days=31 * KEEP_MONTHLY)
    keep |= {d for d in first_of_month.values() if d >= horizon}
    return keep


def prune(base: Path, today: date) -> list[str]:
    """Borra las copias fuera de la retención; solo ficheros y carpetas con el patrón propio."""
    removed: list[str] = []
    dumps = {date.fromisoformat(p.stem[-10:]): p for p in (base / "db").glob("*-????-??-??.dump")}
    keep = _keep(list(dumps), today)
    for p in (base / "db").glob("*.dump.part"):  # restos de copias que fallaron a medias
        if not p.name.endswith(f"{today.isoformat()}.dump.part"):
            p.unlink()
            removed.append(p.name)
    for d, p in dumps.items():
        if d not in keep:
            for q in (p, p.with_suffix(".json")):
                if q.exists():
                    q.unlink()
                    removed.append(q.name)
    for sub in (p for p in base.iterdir() if p.is_dir() and p.name != "db"):
        snaps = {date.fromisoformat(p.name): p for p in sub.glob("????-??-??") if p.is_dir()}
        keep = _keep(list(snaps), today)
        for d, p in snaps.items():
            if d not in keep:
                shutil.rmtree(p)
                removed.append(f"{sub.name}/{p.name}")
    return removed


def restore_test(
    admin: sa.Engine, url: str, root: str | Path | None = None, run: Runner = subprocess.run,
    scratch: str = "inversion_restore_test",
) -> dict[str, Any]:  # fmt: skip
    """Restaura la última copia en `scratch` y compara los recuentos con su manifiesto."""
    man = latest_manifest(root)
    try:
        got = restore_into(admin, url, man, scratch, run)
    finally:
        drop_database(admin, scratch)
    bad = {
        t: (man["counts"][t], got.get(t)) for t in man["counts"] if got.get(t) != man["counts"][t]
    }
    if bad:
        raise RuntimeError(f"restauración con recuentos distintos: {bad}")
    return {"copia": man["dump"], "recuentos": got}


def latest_manifest(root: str | Path | None = None) -> dict[str, Any]:
    """Manifiesto de la última copia, con la ruta del volcado comprobada por su sha256."""
    base = target(root)
    manifests = sorted((base / "db").glob("*-????-??-??.json"))
    if not manifests:
        raise RuntimeError("no hay copias que probar")
    man: dict[str, Any] = json.loads(manifests[-1].read_text())
    dump = base / "db" / man["dump"]
    if _sha(dump) != man["sha256"]:
        raise RuntimeError(f"{dump.name}: el sha256 no coincide con el manifiesto")
    man["path"] = str(dump)
    return man


def drop_database(admin: sa.Engine, name: str) -> None:
    if name == (admin.url.database or ""):
        raise ValueError("no se borra la base de producción")
    with admin.execution_options(isolation_level="AUTOCOMMIT").connect() as conn:
        conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}"'))


def restore_into(
    admin: sa.Engine, url: str, man: dict[str, Any], scratch: str, run: Runner = subprocess.run
) -> dict[str, int]:
    """Restaura el volcado del manifiesto en una base NUEVA `scratch` (con los pasos de
    TimescaleDB) y devuelve sus recuentos. La base queda creada: la borra quien llama."""
    args, env = _pg(url)
    drop_database(admin, scratch)
    with admin.execution_options(isolation_level="AUTOCOMMIT").connect() as conn:
        conn.execute(sa.text(f'CREATE DATABASE "{scratch}"'))
    eng = sa.create_engine(make_url(url).set(database=scratch))
    try:
        with eng.execution_options(isolation_level="AUTOCOMMIT").connect() as conn:
            conn.execute(sa.text("CREATE EXTENSION IF NOT EXISTS timescaledb"))
            conn.execute(sa.text("SELECT timescaledb_pre_restore()"))
        run(["pg_restore", *args, "--dbname", scratch, "--no-owner", man["path"]], env=env,
            check=True, capture_output=True, text=True)  # fmt: skip
        with eng.execution_options(isolation_level="AUTOCOMMIT").connect() as conn:
            conn.execute(sa.text("SELECT timescaledb_post_restore()"))
        return _counts(eng)
    finally:
        eng.dispose()
