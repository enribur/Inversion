"""API point-in-time: el único acceso a datos para modelos, variables y backtester.

Regla: ninguna lectura devuelve registros con `known_at > as_of`. Para cada entidad (ver
`pit.specs`) se devuelve la versión con el mayor `known_at <= as_of`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

import polars as pl
import sqlalchemy as sa

from inversion.core.timeutil import ensure_utc
from inversion.pit.specs import TableSpec, get_spec

FilterValue = object | Sequence[object]
META_COLUMNS: tuple[str, ...] = ("valid_to", "known_at", "naturaleza", "quality_flag")


class PitReader(Protocol):
    def read(
        self,
        table: str,
        as_of: datetime,
        *,
        filters: Mapping[str, FilterValue] | None = None,
        valid_from_min: date | datetime | None = None,
        valid_from_max: date | datetime | None = None,
    ) -> pl.DataFrame: ...


def output_columns(spec: TableSpec) -> list[str]:
    cols: list[str] = []
    for c in (*spec.entity_keys, "valid_from", *spec.value_columns, *META_COLUMNS):
        if c not in cols:
            cols.append(c)
    return cols


def _as_list(value: FilterValue) -> list[object]:
    if isinstance(value, (list, tuple, set, frozenset)):
        return list(value)
    return [value]


class AmbiguousVersionError(RuntimeError):
    """Dos versiones del mismo hecho con el mismo `known_at`."""


class FramePitReader:
    """Lector PIT sobre DataFrames de Polars en memoria (investigación, tests, Parquet)."""

    def __init__(self, tables: Mapping[str, pl.DataFrame]) -> None:
        self._tables = dict(tables)

    def read(
        self,
        table: str,
        as_of: datetime,
        *,
        filters: Mapping[str, FilterValue] | None = None,
        valid_from_min: date | datetime | None = None,
        valid_from_max: date | datetime | None = None,
    ) -> pl.DataFrame:
        spec = get_spec(table)
        as_of = ensure_utc(as_of)
        cols = output_columns(spec)
        df = self._tables.get(table)
        if df is None:
            return pl.DataFrame(schema={c: pl.Null for c in cols})
        lf = df.lazy().filter(pl.col("known_at") <= pl.lit(as_of))
        for col, value in (filters or {}).items():
            lf = lf.filter(pl.col(col).is_in(_as_list(value)))
        if valid_from_min is not None:
            lf = lf.filter(pl.col("valid_from") >= pl.lit(valid_from_min))
        if valid_from_max is not None:
            lf = lf.filter(pl.col("valid_from") <= pl.lit(valid_from_max))
        keys = list(spec.entity_keys)
        candidates = lf.collect()
        if candidates.is_empty():
            return candidates.select(cols)
        dupes = candidates.group_by([*keys, "known_at"]).len().filter(pl.col("len") > 1)
        if not dupes.is_empty():
            raise AmbiguousVersionError(
                f"{table}: versiones duplicadas con igual known_at: {dupes.head(5)}"
            )
        latest = (
            candidates.sort("known_at", descending=True)
            .unique(subset=keys, keep="first", maintain_order=True)
            .sort(keys)
        )
        return latest.select(cols)


class SqlPitReader:
    """Lector PIT sobre PostgreSQL (o cualquier motor SQL con funciones ventana)."""

    def __init__(self, engine: sa.Engine, metadata: sa.MetaData) -> None:
        self._engine = engine
        self._metadata = metadata

    def read(
        self,
        table: str,
        as_of: datetime,
        *,
        filters: Mapping[str, FilterValue] | None = None,
        valid_from_min: date | datetime | None = None,
        valid_from_max: date | datetime | None = None,
    ) -> pl.DataFrame:
        spec = get_spec(table)
        as_of = ensure_utc(as_of)
        t = self._metadata.tables[table]
        cols = output_columns(spec)
        conds: list[sa.ColumnElement[bool]] = [t.c.known_at <= as_of]
        for col, value in (filters or {}).items():
            conds.append(t.c[col].in_(_as_list(value)))
        if valid_from_min is not None:
            conds.append(t.c.valid_from >= valid_from_min)
        if valid_from_max is not None:
            conds.append(t.c.valid_from <= valid_from_max)
        rn = (
            sa.func.row_number()
            .over(partition_by=[t.c[k] for k in spec.entity_keys], order_by=t.c.known_at.desc())
            .label("rn")
        )
        inner = sa.select(*[t.c[c] for c in cols], rn).where(*conds).subquery()
        stmt = (
            sa.select(*[inner.c[c] for c in cols])
            .where(inner.c.rn == 1)
            .order_by(*[inner.c[k] for k in spec.entity_keys])
        )
        with self._engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        if not rows:
            return pl.DataFrame(schema={c: pl.Null for c in cols})
        return pl.DataFrame([dict(r) for r in rows]).select(cols)


class UndeclaredInputError(PermissionError):
    """Una variable intentó leer una tabla que no declaró como input."""


@dataclass
class PitView:
    """Vista de solo lectura ligada a una fecha de decisión y a un conjunto de tablas permitidas.

    Las variables reciben una `PitView`, nunca un lector: no pueden elegir otra fecha `as_of`
    ni leer tablas no declaradas.
    """

    reader: PitReader
    as_of: datetime
    allowed_tables: frozenset[str]
    accessed: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.as_of = ensure_utc(self.as_of)

    def read(
        self,
        table: str,
        *,
        filters: Mapping[str, FilterValue] | None = None,
        valid_from_min: date | datetime | None = None,
        valid_from_max: date | datetime | None = None,
    ) -> pl.DataFrame:
        if table not in self.allowed_tables:
            raise UndeclaredInputError(f"tabla no declarada: {table}")
        self.accessed.add(table)
        return self.reader.read(
            table,
            self.as_of,
            filters=filters,
            valid_from_min=valid_from_min,
            valid_from_max=valid_from_max,
        )


def make_view(reader: PitReader, as_of: datetime, tables: Iterable[str]) -> PitView:
    return PitView(reader=reader, as_of=as_of, allowed_tables=frozenset(tables))
