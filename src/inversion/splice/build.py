"""Construcción de los empalmes de `config/empalmes.yaml` a una fecha `as_of`."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Literal

import polars as pl
from pydantic import Field

from inversion.core.config import FrozenModel, _load_yaml, config_dir
from inversion.splice.core import (
    Segment,
    apply_drag,
    chain,
    empty_monthly,
    month_start,
    splice_with_instrument,
    to_eur,
)
from inversion.splice.sources import (
    PitReader,
    eur_cash_monthly,
    french_total_usd,
    index_returns,
    instrument_returns,
    long_history,
    usd_per_eur,
    zero_bond_returns,
)


class SegmentSpec(FrozenModel):
    kind: Literal["french", "index", "index_plus_yield", "zero_bond", "aqr_trend"]
    prefix: str | None = None
    index: str | None = None
    annual_yield: float | None = Field(default=None, ge=0, le=0.2)
    curve: str | None = None
    tenor_months: int | None = None
    # Divisa del tramo si no es la de la clase (hito 1.1). DEM: tipo fijo con el EUR (1,95583), así
    # que sus rentabilidades son ya rentabilidades en EUR y no se convierten.
    currency: Literal["DEM", "EUR"] | None = None
    start: date | None = None  # primer mes que se usa del tramo


class ClassSpec(FrozenModel):
    segments: tuple[SegmentSpec, ...]
    usd_to_eur: bool
    instrument: str | None
    annual_drag: float = Field(ge=0, le=0.1)
    rationale: str


class SpliceConfig(FrozenModel):
    classes: dict[str, ClassSpec]


def load_splice_config(path: Path | None = None) -> SpliceConfig:
    return SpliceConfig.model_validate(_load_yaml(path or config_dir() / "empalmes.yaml"))


def _segment(reader: PitReader, as_of: datetime, spec: SegmentSpec) -> Segment:
    if spec.kind == "french":
        assert spec.prefix
        return Segment(f"French {spec.prefix}", french_total_usd(reader, as_of, spec.prefix))
    if spec.kind == "index":
        assert spec.index
        return Segment(spec.index, index_returns(reader, as_of, spec.index))
    if spec.kind == "index_plus_yield":
        assert spec.index and spec.annual_yield is not None
        monthly_yield = (1 + spec.annual_yield) ** (1 / 12) - 1
        rets = index_returns(reader, as_of, spec.index).with_columns(
            ((1 + pl.col("ret")) * (1 + monthly_yield) - 1).alias("ret")
        )
        name = f"{spec.index} + dividendo supuesto {spec.annual_yield:.1%}"
        return Segment(name, rets, naturaleza="estimacion")
    if spec.kind == "zero_bond":
        assert spec.curve and spec.tenor_months
        rets = zero_bond_returns(reader, as_of, spec.curve, spec.tenor_months)
        name = f"cupón cero {spec.tenor_months} meses ({spec.curve})"
        return Segment(name, rets, naturaleza="estimacion")
    # aqr_trend: exceso de AQR + liquidez en EUR (antes de 1999: liquidez de EE. UU. de French).
    excess = long_history(reader, as_of, "AQR_TSMOM").rename({"value": "excess"})
    cash_eur = eur_cash_monthly(reader, as_of).rename({"ret": "cash"})
    cash_us = long_history(reader, as_of, "FF_US_RF").select(
        "month", (pl.col("value") / 100).alias("cash_us")
    )
    rets = (
        excess.join(cash_us, on="month", how="left")
        .join(cash_eur, on="month", how="left")
        .with_columns(pl.coalesce("cash", "cash_us").alias("cash"))
        .filter(pl.col("cash").is_not_null())
        .select("month", (pl.col("excess") + pl.col("cash")).alias("ret"))
    )
    return Segment("AQR TSMOM + liquidez", rets, naturaleza="estimacion")


@dataclass(frozen=True)
class ClassSplice:
    name: str
    spec: ClassSpec
    reference: pl.DataFrame  # month, ret, segment, naturaleza (sin lastre)
    instrument: pl.DataFrame  # month, ret (vacío si no hay candidato)
    launch: date | None
    spliced: pl.DataFrame  # month, ret, segment, naturaleza, quality_flag


def build_class(
    reader: PitReader,
    as_of: datetime,
    name: str,
    spec: ClassSpec,
    instrument_ids: dict[str, int],
    blocked: dict[int, frozenset[date]] | None = None,
) -> ClassSplice:
    """Empalme de una clase con los datos conocidos en `as_of` (solo meses cerrados)."""
    current = month_start(as_of.date())
    segments = []
    for seg_spec in spec.segments:
        seg = _segment(reader, as_of, seg_spec)
        if seg_spec.start is not None:
            seg = Segment(
                seg.name, seg.returns.filter(pl.col("month") >= seg_spec.start), seg.naturaleza
            )
        if spec.usd_to_eur and seg_spec.currency is None:
            seg = Segment(seg.name, to_eur(seg.returns, usd_per_eur(reader, as_of)), seg.naturaleza)
        segments.append(seg)
    reference = chain(segments).filter(pl.col("month") < current)
    inst = empty_monthly()
    launch: date | None = None
    if spec.instrument and spec.instrument in instrument_ids:
        iid = instrument_ids[spec.instrument]
        inst = instrument_returns(reader, as_of, iid, (blocked or {}).get(iid, frozenset())).filter(
            pl.col("month") < current
        )
        if not inst.is_empty():
            launch = inst["month"].min()  # type: ignore[assignment]
    if launch is not None:
        spliced = splice_with_instrument(reference, inst, launch, spec.annual_drag)
    else:
        spliced = reference.with_columns(pl.lit("empalmado").alias("quality_flag"))
        if not spliced.is_empty():
            spliced = apply_drag(spliced, spec.annual_drag)
    return ClassSplice(name, spec, reference, inst, launch, spliced)
