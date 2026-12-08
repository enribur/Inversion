"""Arnés de no-lookahead (docs/plan_fase0.md §6).

Para una variable y una fecha `as_of`:
1. Truncamiento: el resultado con la base completa debe ser idéntico al obtenido con una base
   físicamente truncada a `known_at <= as_of`.
2. Envenenamiento: sustituir todos los valores numéricos de registros con `known_at > as_of` por
   valores absurdos no debe cambiar el resultado.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import polars as pl

from inversion.core.timeutil import ensure_utc
from inversion.features.registry import FeatureDef, compute
from inversion.pit.api import FramePitReader, make_view
from inversion.pit.specs import TABLE_SPECS, get_spec

POISON_VALUE = 9.99e11


def truncate(tables: Mapping[str, pl.DataFrame], as_of: datetime) -> dict[str, pl.DataFrame]:
    as_of = ensure_utc(as_of)
    return {name: df.filter(pl.col("known_at") <= pl.lit(as_of)) for name, df in tables.items()}


def poison(tables: Mapping[str, pl.DataFrame], as_of: datetime) -> dict[str, pl.DataFrame]:
    as_of = ensure_utc(as_of)
    out: dict[str, pl.DataFrame] = {}
    for name, df in tables.items():
        future = pl.col("known_at") > pl.lit(as_of)
        keys = set(get_spec(name).entity_keys) if name in TABLE_SPECS else set()
        numeric = [c for c, t in df.schema.items()
                   if t.is_numeric() and not c.endswith("_id") and c not in keys]  # fmt: skip
        out[name] = df.with_columns(
            [
                pl.when(future).then(pl.lit(POISON_VALUE)).otherwise(pl.col(c)).alias(c)
                for c in numeric
            ]
        )
    return out


def _same(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    return a == b


@dataclass(frozen=True)
class LookaheadResult:
    feature: str
    entity: Any
    as_of: datetime
    full: float | None
    truncated: float | None
    poisoned: float | None

    @property
    def ok(self) -> bool:
        return _same(self.full, self.truncated) and _same(self.full, self.poisoned)


def check_feature(
    defn: FeatureDef, tables: Mapping[str, pl.DataFrame], as_of: datetime, entity: Any
) -> LookaheadResult:
    inputs = {k: v for k, v in tables.items() if k in defn.inputs}

    def run(data: Mapping[str, pl.DataFrame]) -> float | None:
        return compute(defn, make_view(FramePitReader(data), as_of, defn.inputs), entity)

    return LookaheadResult(
        feature=defn.name,
        entity=entity,
        as_of=as_of,
        full=run(inputs),
        truncated=run(truncate(inputs, as_of)),
        poisoned=run(poison(inputs, as_of)),
    )
