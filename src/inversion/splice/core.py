"""Empalmes índice → instrumento: funciones puras sobre rentabilidades mensuales (hito 0.4).

Convenciones:
- Una serie mensual es un `pl.DataFrame` con `month` (Date, día 1 del mes) y `ret` (Float64,
  rentabilidad simple del mes, en decimal). Puede llevar `naturaleza`.
- Los empalmes trabajan con rentabilidades, no con niveles: en la fecha de empalme no hay salto de
  nivel por construcción; la continuidad se comprueba comparando las rentabilidades del solape.
- El lastre (`annual_drag`) es **fijo y declarado** (TER + diferencia de seguimiento), nunca
  estimado con datos posteriores a su uso (`docs/plan_hito_0_4.md` §2, decisión C).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import polars as pl

MONTHLY: dict[str, pl.DataType] = {"month": pl.Date(), "ret": pl.Float64()}


def month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def next_month(d: date) -> date:
    return date(d.year + d.month // 12, d.month % 12 + 1, 1)


def empty_monthly() -> pl.DataFrame:
    return pl.DataFrame(schema=MONTHLY)


MONTH_END_TOLERANCE_DAYS = 5  # último dato diario a como mucho N días naturales del fin de mes


def month_end_values(
    daily: pl.DataFrame, date_col: str, value_col: str, require_month_end: bool = True
) -> pl.DataFrame:
    """Último valor de cada mes → (`month`, `value`).

    Con `require_month_end`, un mes solo cuenta si su último dato (conocido en la fecha de la
    lectura) está cerca del fin de mes: si falta, el valor del día 27 no se hace pasar por el
    cierre del mes (auditoría 2026-12-02: el mes en curso o un hueco final se daban por cerrados).
    """
    if daily.is_empty():
        return pl.DataFrame(schema={"month": pl.Date(), "value": pl.Float64()})
    out = (
        daily.sort(date_col)
        .with_columns(pl.col(date_col).dt.truncate("1mo").alias("month"))
        .group_by("month", maintain_order=True)
        .agg(
            pl.col(value_col).last().cast(pl.Float64).alias("value"),
            pl.col(date_col).last().alias("_last"),
        )
        .sort("month")
    )
    if require_month_end:
        out = out.filter(
            (pl.col("month").dt.month_end() - pl.col("_last").cast(pl.Date)).dt.total_days()
            <= MONTH_END_TOLERANCE_DAYS
        )
    return out.drop("_last")


def returns_from_levels(levels: pl.DataFrame) -> pl.DataFrame:
    """(`month`, `value`) → (`month`, `ret`). Tras un mes que falta no hay rentabilidad."""
    if levels.height < 2:
        return empty_monthly()
    df = levels.sort("month").with_columns(
        pl.col("value").shift(1).alias("prev"), pl.col("month").shift(1).alias("prev_month")
    )
    rows = [
        {"month": r["month"], "ret": r["value"] / r["prev"] - 1.0}
        for r in df.iter_rows(named=True)
        if r["prev"] is not None and r["prev"] > 0 and next_month(r["prev_month"]) == r["month"]
    ]
    return pl.DataFrame(rows, schema=MONTHLY)


def to_eur(usd: pl.DataFrame, usd_per_eur: pl.DataFrame) -> pl.DataFrame:
    """Rentabilidad en USD → EUR con el tipo de fin de mes (USD por EUR): (1+r)·fx₋₁/fx − 1."""
    fx = usd_per_eur.sort("month").with_columns(pl.col("value").shift(1).alias("prev"))
    fx = fx.filter(
        pl.col("prev").is_not_null()
        & (pl.col("month") == pl.col("month").shift(1).dt.offset_by("1mo"))
    )
    return (
        usd.join(fx.select("month", "value", "prev"), on="month", how="inner")
        .with_columns(((1 + pl.col("ret")) * pl.col("prev") / pl.col("value") - 1).alias("ret"))
        .drop("value", "prev")
        .sort("month")
    )


def apply_drag(df: pl.DataFrame, annual_drag: float) -> pl.DataFrame:
    """Resta un lastre anual compuesto mes a mes: (1+r)·(1−d)^(1/12) − 1."""
    factor = (1.0 - annual_drag) ** (1.0 / 12.0)
    return df.with_columns(((1 + pl.col("ret")) * factor - 1).alias("ret"))


@dataclass(frozen=True)
class Segment:
    """Tramo de un empalme. Los tramos posteriores en la lista tienen prioridad donde hay datos."""

    name: str
    returns: pl.DataFrame  # month, ret (y opcionalmente naturaleza)
    naturaleza: str = "hecho"


def chain(segments: list[Segment]) -> pl.DataFrame:
    """Une tramos: en cada mes manda el último tramo con dato. → month, ret, segment, naturaleza."""
    frames = []
    for priority, seg in enumerate(segments):
        if seg.returns.is_empty():
            continue
        f = seg.returns.select("month", "ret").with_columns(
            pl.lit(seg.name).alias("segment"),
            pl.lit(seg.naturaleza).alias("naturaleza"),
            pl.lit(priority).alias("priority"),
        )
        frames.append(f)
    if not frames:
        return pl.DataFrame(schema={**MONTHLY, "segment": pl.String(), "naturaleza": pl.String()})
    out = (
        pl.concat(frames)
        .sort(["month", "priority"])
        .group_by("month", maintain_order=True)
        .last()
        .drop("priority")
        .sort("month")
    )
    return contiguous_tail(out)


def contiguous_tail(df: pl.DataFrame) -> pl.DataFrame:
    """Último tramo de meses consecutivos: un empalme no salta huecos (no se inventan meses)."""
    if df.is_empty():
        return df
    months = df["month"].to_list()
    start = 0
    for i in range(1, len(months)):
        if next_month(months[i - 1]) != months[i]:
            start = i
    return df.slice(start)


def splice_with_instrument(
    reference: pl.DataFrame, instrument: pl.DataFrame, launch: date, annual_drag: float
) -> pl.DataFrame:
    """Referencia (menos lastre) antes del primer mes completo del instrumento; después, el
    instrumento. Un mes sin dato del instrumento tras el lanzamiento (hueco del proveedor) se cubre
    con la referencia menos el lastre, marcado `empalmado`, para no cortar la serie.

    Resultado: month, ret, segment, naturaleza, quality_flag.
    """
    first = next_month(month_start(launch)) if launch.day > 1 else month_start(launch)
    inst = instrument.filter(pl.col("month") >= first).with_columns(
        pl.lit("instrumento").alias("segment"),
        pl.lit("hecho").alias("naturaleza"),
        pl.lit("ok").alias("quality_flag"),
    )
    covered = set(inst["month"].to_list())
    ref = apply_drag(reference, annual_drag).filter(~pl.col("month").is_in(list(covered)))
    before = ref.filter(pl.col("month") < first)
    holes = ref.filter(pl.col("month") >= first).with_columns(
        (pl.col("segment") + " (hueco del instrumento)").alias("segment")
    )
    filled = pl.concat([before, holes]).with_columns(pl.lit("empalmado").alias("quality_flag"))
    cols = ["month", "ret", "segment", "naturaleza", "quality_flag"]
    return contiguous_tail(pl.concat([filled.select(cols), inst.select(cols)]).sort("month"))


@dataclass(frozen=True)
class Stats:
    start: date
    end: date
    months: int
    cagr: float
    vol: float
    max_drawdown: float


def stats(df: pl.DataFrame) -> Stats | None:
    if df.height < 12:
        return None
    rets = df.sort("month")["ret"].to_list()
    level, peak, mdd = 1.0, 1.0, 0.0
    for r in rets:
        level *= 1 + r
        peak = max(peak, level)
        mdd = min(mdd, level / peak - 1)
    n = len(rets)
    mean = sum(rets) / n
    var = sum((r - mean) ** 2 for r in rets) / (n - 1)
    return Stats(
        start=df["month"].min(),  # type: ignore[arg-type]
        end=df["month"].max(),  # type: ignore[arg-type]
        months=n,
        cagr=level ** (12 / n) - 1,
        vol=math.sqrt(var * 12),
        max_drawdown=mdd,
    )


@dataclass(frozen=True)
class Overlap:
    months: int
    tracking_difference: float  # anualizada: instrumento − referencia (negativa = lastre)
    tracking_error: float
    first_month_gap: float  # diferencia de rentabilidad en el primer mes del instrumento


def overlap(reference: pl.DataFrame, instrument: pl.DataFrame) -> Overlap | None:
    """Comparación en los meses con ambas series (control del lastre supuesto, no su estimación)."""
    both = reference.select("month", pl.col("ret").alias("ref")).join(
        instrument.select("month", pl.col("ret").alias("inst")), on="month"
    )
    if both.height < 12:
        return None
    both = both.sort("month")
    diff = (both["inst"] - both["ref"]).to_list()
    n = len(diff)
    ref_cum = math.prod(1 + r for r in both["ref"].to_list())
    inst_cum = math.prod(1 + r for r in both["inst"].to_list())
    mean = sum(diff) / n
    te = math.sqrt(sum((d - mean) ** 2 for d in diff) / (n - 1) * 12)
    return Overlap(
        months=n,
        tracking_difference=inst_cum ** (12 / n) - ref_cum ** (12 / n),
        tracking_error=te,
        first_month_gap=diff[0],
    )
