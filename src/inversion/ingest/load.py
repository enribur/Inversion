"""Carga bitemporal idempotente con detección de correcciones (docs/plan_hito_0_3.md §2).

Para cada hecho del lote (entidad según `pit.specs`):
- **nuevo** (no existe ninguna versión): se inserta con `known_at = min(regla, descarga)`. La
  regla de la fuente es una cota conservadora de la publicación y el instante de descarga es una
  cota exacta (el dato ya estaba publicado cuando llegó); se queda la más temprana de las dos;
- **igual** a la última versión cargada: no se hace nada (idempotencia);
- **distinto**: la fuente lo ha corregido. Se inserta una versión nueva con
  `known_at` = instante de descarga (posterior a la versión anterior), y se registra un
  `quality_event`. Nunca se hace `UPDATE` ni `DELETE`.

Un bloqueo consultivo por tabla evita que dos cargas simultáneas clasifiquen el mismo hecho.

`load_vintages` es la variante para fuentes **con vintages reales** (p. ej., ALFRED): cada fila
trae su propio `known_at` (inicio del vintage) y es una versión en sí misma. Se inserta si esa
versión no existe; si existe con otro valor, la fuente ha reescrito su historia: no se toca la
fila guardada y se registra un `quality_event` de severidad `warning`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import polars as pl
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from inversion.core.enums import Naturaleza, QualityFlag
from inversion.core.timeutil import ensure_utc
from inversion.db.schema import metadata, quality_event
from inversion.pit.specs import get_spec

REQUIRED_META = ("known_at", "naturaleza", "source")
REL_TOL = 1e-12
EPSILON = timedelta(microseconds=1)


class LoadValidationError(ValueError):
    """El lote no cumple el contrato mínimo de carga: se rechaza entero."""


@dataclass(frozen=True)
class LoadResult:
    table: str
    received: int
    inserted_new: int
    unchanged: int
    corrections: int

    def __add__(self, other: LoadResult) -> LoadResult:
        if other.table != self.table:
            raise ValueError("no se suman resultados de tablas distintas")
        return LoadResult(
            self.table,
            self.received + other.received,
            self.inserted_new + other.inserted_new,
            self.unchanged + other.unchanged,
            self.corrections + other.corrections,
        )


def _same(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) or isinstance(b, float):
        fa, fb = float(a), float(b)
        if math.isnan(fa) or math.isnan(fb):
            return math.isnan(fa) and math.isnan(fb)
        return math.isclose(fa, fb, rel_tol=REL_TOL, abs_tol=0.0)
    return bool(a == b)


def _validate(
    table: str, df: pl.DataFrame, keys: list[str], values: list[str], *, vintages: bool = False
) -> None:
    missing = [c for c in (*keys, "valid_from", *values, *REQUIRED_META) if c not in df.columns]
    if missing:
        raise LoadValidationError(f"{table}: faltan columnas {missing}")
    for col in (*keys, "valid_from", *REQUIRED_META):
        if df[col].null_count():
            raise LoadValidationError(f"{table}: nulos en {col}")
    dtype = df.schema["known_at"]
    if not isinstance(dtype, pl.Datetime) or dtype.time_zone != "UTC":
        raise LoadValidationError(f"{table}: known_at debe ser Datetime en UTC, es {dtype}")
    bad_nat = set(df["naturaleza"].unique()) - {n.value for n in Naturaleza}
    if bad_nat:
        raise LoadValidationError(f"{table}: naturaleza no válida {bad_nat}")
    if "quality_flag" in df.columns:
        bad_q = set(df["quality_flag"].unique()) - {q.value for q in QualityFlag}
        if bad_q:
            raise LoadValidationError(f"{table}: quality_flag no válido {bad_q}")
    dupes = df.group_by([*keys, "known_at"] if vintages else keys).len().filter(pl.col("len") > 1)
    if not dupes.is_empty():
        raise LoadValidationError(f"{table}: hechos duplicados en el lote: {dupes.head(3)}")


def _entity_conditions(
    table: sa.Table, keys: list[str], df: pl.DataFrame
) -> list[sa.ColumnElement[bool]]:
    conds: list[sa.ColumnElement[bool]] = []
    for k in keys:
        if k == "valid_from":
            conds.append(table.c.valid_from.between(df["valid_from"].min(), df["valid_from"].max()))
        else:
            conds.append(table.c[k].in_(df[k].unique().to_list()))
    return conds


def _latest_versions(
    conn: sa.Connection, table: sa.Table, keys: list[str], values: list[str], df: pl.DataFrame
) -> dict[tuple[Any, ...], dict[str, Any]]:
    conds = _entity_conditions(table, keys, df)
    rn = (
        sa.func.row_number()
        .over(partition_by=[table.c[k] for k in keys], order_by=table.c.known_at.desc())
        .label("rn")
    )
    cols = list(dict.fromkeys([*keys, *values, "known_at"]))
    inner = sa.select(*[table.c[c] for c in cols], rn).where(*conds).subquery()
    stmt = sa.select(*[inner.c[c] for c in cols]).where(inner.c.rn == 1)
    return {tuple(row[k] for k in keys): dict(row) for row in conn.execute(stmt).mappings()}


def load_bitemporal(
    conn: sa.Connection,
    table_name: str,
    df: pl.DataFrame,
    *,
    fetched_at: datetime,
    raw_file_id: int | None,
) -> LoadResult:
    """Carga `df` en `table_name` dentro de la transacción de `conn`."""
    spec = get_spec(table_name)
    keys = list(spec.entity_keys)
    values = [c for c in spec.value_columns if c not in keys]
    fetched_at = ensure_utc(fetched_at)
    if df.is_empty():
        return LoadResult(table_name, 0, 0, 0, 0)
    _validate(table_name, df, keys, values)
    table = metadata.tables[table_name]
    conn.execute(sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtext(f"load:{table_name}"))))
    # La naturaleza también se compara (hito 0.9): pasar de `hecho` a `estimacion` es una corrección
    # con versión nueva, no un dato sin cambios.
    compared = [*values, "naturaleza"]
    existing = _latest_versions(conn, table, keys, compared, df)

    optional = [
        c
        for c in ("valid_to", "source_record_id", "quality_flag", "quality_note")
        if c in df.columns
    ]
    to_insert: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    new = unchanged = corrections = 0
    for row in df.iter_rows(named=True):
        key = tuple(row[k] for k in keys)
        record = {c: row[c] for c in dict.fromkeys([*keys, "valid_from", *values, *optional])}
        record.update(naturaleza=row["naturaleza"], source=row["source"], raw_file_id=raw_file_id)
        rule_known_at = ensure_utc(row["known_at"])
        prev = existing.get(key)
        if prev is None:
            record["known_at"] = min(rule_known_at, fetched_at)
            new += 1
        elif all(_same(row[c], prev[c]) for c in compared):
            unchanged += 1
            continue
        else:
            prev_known_at = ensure_utc(prev["known_at"])
            record["known_at"] = max(fetched_at, prev_known_at + EPSILON)
            corrections += 1
            events.append(
                {
                    "detected_at": fetched_at,
                    "table_name": table_name,
                    "check_name": "correccion_fuente",
                    "severity": "info",
                    "detail": {
                        "entidad": {k: str(v) for k, v in zip(keys, key, strict=True)},
                        "anterior": {c: _jsonable(prev[c]) for c in compared},
                        "nuevo": {c: _jsonable(row[c]) for c in compared},
                        "known_at_anterior": prev_known_at.isoformat(),
                    },
                    "raw_file_id": raw_file_id,
                }
            )
        to_insert.append(record)

    if to_insert:
        stmt = pg_insert(table).on_conflict_do_nothing(constraint=f"uq_{table_name}_pit_version")
        conn.execute(stmt, to_insert)
    if events:
        conn.execute(quality_event.insert(), events)
    return LoadResult(table_name, df.height, new, unchanged, corrections)


def load_vintages(
    conn: sa.Connection,
    table_name: str,
    df: pl.DataFrame,
    *,
    fetched_at: datetime,
    raw_file_id: int | None,
) -> LoadResult:
    """Carga versiones con `known_at` propio (fuentes con vintages). Ver el docstring del módulo."""
    spec = get_spec(table_name)
    keys = list(spec.entity_keys)
    values = [c for c in spec.value_columns if c not in keys]
    fetched_at = ensure_utc(fetched_at)
    if df.is_empty():
        return LoadResult(table_name, 0, 0, 0, 0)
    _validate(table_name, df, keys, values, vintages=True)
    # Un vintage cuyo known_at (conservador) aún no ha llegado se deja para la próxima descarga:
    # recortarlo al instante de descarga rompería la idempotencia (otro known_at al día siguiente).
    received = df.height
    df = df.filter(pl.col("known_at") <= pl.lit(fetched_at))
    if df.is_empty():
        return LoadResult(table_name, received, 0, 0, 0)
    table = metadata.tables[table_name]
    conn.execute(sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtext(f"load:{table_name}"))))
    cols = list(dict.fromkeys([*keys, *values, "known_at"]))
    stmt = sa.select(*[table.c[c] for c in cols]).where(*_entity_conditions(table, keys, df))
    existing = {
        (*(row[k] for k in keys), ensure_utc(row["known_at"])): dict(row)
        for row in conn.execute(stmt).mappings()
    }
    optional = [
        c
        for c in ("valid_to", "source_record_id", "quality_flag", "quality_note")
        if c in df.columns
    ]
    to_insert: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    new = unchanged = 0
    for row in df.iter_rows(named=True):
        known_at = ensure_utc(row["known_at"])
        key = (*(row[k] for k in keys), known_at)
        prev = existing.get(key)
        if prev is not None:
            unchanged += 1
            if not all(_same(row[c], prev[c]) for c in values):
                events.append(
                    {
                        "detected_at": fetched_at,
                        "table_name": table_name,
                        "check_name": "vintage_reescrito",
                        "severity": "warning",
                        "detail": {
                            "entidad": {k: str(row[k]) for k in keys},
                            "known_at": known_at.isoformat(),
                            "guardado": {c: _jsonable(prev[c]) for c in values},
                            "recibido": {c: _jsonable(row[c]) for c in values},
                        },
                        "raw_file_id": raw_file_id,
                    }
                )
            continue
        record = {c: row[c] for c in dict.fromkeys([*keys, "valid_from", *values, *optional])}
        record.update(
            known_at=known_at,
            naturaleza=row["naturaleza"],
            source=row["source"],
            raw_file_id=raw_file_id,
        )
        to_insert.append(record)
        new += 1
    if to_insert:
        stmt_ins = pg_insert(table).on_conflict_do_nothing(
            constraint=f"uq_{table_name}_pit_version"
        )
        conn.execute(stmt_ins, to_insert)
    if events:
        conn.execute(quality_event.insert(), events)
    return LoadResult(table_name, received, new, unchanged, 0)


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return None if math.isnan(value) else value
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    return str(value)


def reclassify_naturaleza(
    conn: sa.Connection,
    table_name: str,
    filters: dict[str, Any],
    naturaleza: Naturaleza,
    *,
    as_of: datetime,
    reason: str,
) -> int:
    """Escribe una versión nueva, con otra naturaleza, de la última versión de cada dato (hito 0.9).

    Sin UPDATE: la historia conserva lo que figuraba antes. `known_at` es el momento de la
    reclasificación (nunca la fecha de descarga original: eso fecharía en el pasado algo que se
    supo hoy). Copia los demás campos tal cual (valores, calidad, nota, raw_file_id). Devuelve las
    filas reclasificadas; repetirla no hace nada.
    """
    spec = get_spec(table_name)
    keys = list(spec.entity_keys)
    as_of = ensure_utc(as_of)
    table = metadata.tables[table_name]
    conn.execute(sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtext(f"load:{table_name}"))))
    cols = [c for c in table.c if c.name not in ("id", "ingested_at")]
    rn = (
        sa.func.row_number()
        .over(partition_by=[table.c[k] for k in keys], order_by=table.c.known_at.desc())
        .label("rn")
    )
    inner = sa.select(*cols, rn).where(*[table.c[k] == v for k, v in filters.items()]).subquery()
    stmt = sa.select(*[inner.c[c.name] for c in cols]).where(
        inner.c.rn == 1, inner.c.naturaleza != naturaleza.value
    )
    to_insert, events = [], []
    for row in conn.execute(stmt).mappings():
        record = dict(row)
        prev_known_at = ensure_utc(record["known_at"])
        record.update(naturaleza=naturaleza.value, known_at=max(as_of, prev_known_at + EPSILON))
        to_insert.append(record)
        events.append(
            {
                "detected_at": as_of,
                "table_name": table_name,
                "check_name": "reclasificacion_naturaleza",
                "severity": "info",
                "detail": {
                    "entidad": {k: str(row[k]) for k in keys},
                    "anterior": row["naturaleza"],
                    "nueva": naturaleza.value,
                    "motivo": reason,
                    "known_at_anterior": prev_known_at.isoformat(),
                },
                "raw_file_id": row.get("raw_file_id"),
            }
        )
    if to_insert:
        conn.execute(table.insert(), to_insert)
        conn.execute(quality_event.insert(), events)
    return len(to_insert)
