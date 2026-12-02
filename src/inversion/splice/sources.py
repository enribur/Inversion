"""Series mensuales de cada tramo, leídas con el lector PIT a una fecha `as_of`.

Todo pasa por `PitReader.read(..., as_of)`: un empalme construido a una fecha solo ve lo que se
conocía entonces (con las reglas de `known_at` de cada fuente). Las filas en `cuarentena` (precios
sin negociación) no se usan.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from datetime import date, datetime
from typing import Protocol

import polars as pl

from inversion.splice.core import (
    MONTHLY,
    empty_monthly,
    month_end_values,
    next_month,
    returns_from_levels,
)

DEM_PER_EUR = 1.95583  # tipo de conversión irrevocable (31-12-1998)
FX_SWITCH = date(1999, 1, 1)
MAX_PRICE_GAP_DAYS = 10  # más días naturales sin precio válido: el mes no tiene rentabilidad


class PitReader(Protocol):
    def read(
        self,
        table: str,
        as_of: datetime,
        *,
        filters: dict[str, object] | None = None,
        valid_from_min: date | datetime | None = None,
        valid_from_max: date | datetime | None = None,
    ) -> pl.DataFrame: ...


def _usable(df: pl.DataFrame) -> pl.DataFrame:
    if df.is_empty() or "quality_flag" not in df.columns:
        return df
    return df.filter(pl.col("quality_flag") != "cuarentena")


def long_history(reader: PitReader, as_of: datetime, series: str) -> pl.DataFrame:
    """(`month`, `value`) de una serie de `long_history_series`."""
    df = reader.read("long_history_series", as_of, filters={"series_code": series})
    if df.is_empty():
        return pl.DataFrame(schema={"month": pl.Date(), "value": pl.Float64()})
    return df.select(pl.col("valid_from").alias("month"), pl.col("value").cast(pl.Float64)).sort(
        "month"
    )


def french_total_usd(reader: PitReader, as_of: datetime, prefix: str) -> pl.DataFrame:
    """Rentabilidad total del mercado de French en USD: (Mkt-RF + RF) / 100."""
    mkt = long_history(reader, as_of, f"{prefix}_MKTRF")
    rf = long_history(reader, as_of, f"{prefix}_RF")
    return (
        mkt.join(rf, on="month", suffix="_rf")
        .select("month", ((pl.col("value") + pl.col("value_rf")) / 100).alias("ret"))
        .sort("month")
    )


def usd_per_eur(reader: PitReader, as_of: datetime) -> pl.DataFrame:
    """USD por EUR a fin de mes: BCE desde 1999; antes, marco alemán de FRED (media mensual)."""
    ecb = _usable(reader.read("fx_rate_daily", as_of, filters={"pair": "EURUSD"}))
    after = (
        month_end_values(ecb, "valid_from", "rate")
        if not ecb.is_empty()
        else pl.DataFrame(schema={"month": pl.Date(), "value": pl.Float64()})
    )
    dem = reader.read("macro_observation", as_of, filters={"series_code": "DEMUSD"})
    before = (
        dem.filter(pl.col("valid_from") < FX_SWITCH)
        .select(
            pl.col("valid_from").alias("month"),
            (DEM_PER_EUR / pl.col("value").cast(pl.Float64)).alias("value"),
        )
        .sort("month")
        if not dem.is_empty()
        else pl.DataFrame(schema={"month": pl.Date(), "value": pl.Float64()})
    )
    return pl.concat([before, after]).sort("month")


def index_returns(reader: PitReader, as_of: datetime, code: str) -> pl.DataFrame:
    df = _usable(reader.read("index_level_daily", as_of, filters={"index_code": code}))
    if df.is_empty():
        return empty_monthly()
    return returns_from_levels(month_end_values(df, "valid_from", "level"))


def zero_bond_returns(
    reader: PitReader, as_of: datetime, curve: str, tenor_months: int
) -> pl.DataFrame:
    """Bono cupón cero de vencimiento constante desde la curva (tipos en %, compuestos en continuo).

    r = exp(−y_t·(M − 1/12)) / exp(−y_{t−1}·M) − 1, con y_t al plazo M (se ignora el efecto de
    paso del tiempo por la curva, pequeño en un mes). Es una **estimación** del índice de bonos.
    """
    df = reader.read(
        "yield_curve", as_of, filters={"curve_code": curve, "tenor_months": tenor_months}
    )
    if df.is_empty():
        return empty_monthly()
    y = month_end_values(df, "valid_from", "yield_pct").sort("month")
    m = tenor_months / 12
    rows = []
    prev: tuple[date, float] | None = None
    for month, value in y.iter_rows():
        if prev is not None and next_month(prev[0]) == month:
            ret = math.exp(-value / 100 * (m - 1 / 12)) / math.exp(-prev[1] / 100 * m) - 1
            rows.append({"month": month, "ret": ret})
        prev = (month, value)
    return pl.DataFrame(rows, schema=MONTHLY)


def eur_cash_monthly(reader: PitReader, as_of: datetime) -> pl.DataFrame:
    """Liquidez en EUR: media mensual del dinero a un día en Fráncfort (hasta 1998, supuesto),
    EONIA (hasta 09-2019) y €STR, /12."""
    frames = []
    for code in ("DE_TAGESGELD", "EONIA", "ESTR"):
        df = reader.read("risk_free_rate", as_of, filters={"rate_code": code})
        if not df.is_empty():
            frames.append(df.select("valid_from", pl.col("rate_pct").cast(pl.Float64)))
    if not frames:
        return empty_monthly()
    return (
        pl.concat(frames)
        .with_columns(pl.col("valid_from").dt.truncate("1mo").alias("month"))
        .group_by("month")
        .agg((pl.col("rate_pct").mean() / 100 / 12).alias("ret"))
        .sort("month")
    )


def instrument_returns(
    reader: PitReader,
    as_of: datetime,
    instrument_id: int,
    blocked: frozenset[date] = frozenset(),
) -> pl.DataFrame:
    """Rentabilidad total mensual de un instrumento: precio sin ajustar + splits + distribuciones.

    Diaria: r_d = (P_d·s_d + D_d) / P_{d−1} − 1 (s = acciones nuevas por antigua del split con ex
    ese día; D = distribución con ex ese día, reinvertida). Después se encadena por meses. Las
    sesiones en cuarentena se saltan (el precio anterior válido sigue siendo la base). Las
    bloqueadas por los controles de calidad (`quality_issue`, hito 0.5) cortan la serie: se
    descartan su mes y el de la siguiente sesión válida, para que ninguna rentabilidad cruce un dato
    malo (un salto de unidad o un contrasplit no registrado reaparecería al día siguiente).
    """
    prices = _usable(reader.read("price_daily", as_of, filters={"instrument_id": instrument_id}))
    blocked_months: set[date] = set()
    blocked_sorted = sorted(blocked)
    if blocked and not prices.is_empty():
        blocked_months = {date(d.year, d.month, 1) for d in blocked}
        prices = prices.filter(~pl.col("valid_from").is_in(list(blocked)))
    if prices.is_empty():
        return empty_monthly()
    splits = reader.read("corporate_action", as_of, filters={"instrument_id": instrument_id})
    divs = reader.read("distribution", as_of, filters={"instrument_id": instrument_id})
    split_on = (
        {r["ex_date"]: float(r["ratio"]) for r in splits.iter_rows(named=True) if r["ratio"]}
        if not splits.is_empty()
        else {}
    )
    div_on: dict[date, float] = {}
    if not divs.is_empty():
        for r in divs.iter_rows(named=True):
            div_on[r["ex_date"]] = div_on.get(r["ex_date"], 0.0) + float(r["amount"])
    daily = prices.sort("valid_from").select("valid_from", "close").rows()
    growth: dict[date, float] = {}
    broken: set[date] = set()
    prev_close: float | None = None
    prev_day: date | None = None
    pending_split, pending_div = 1.0, 0.0
    events = sorted(set(split_on) | set(div_on))
    ev_idx = 0
    for day, close in daily:
        # Eventos con ex en días sin precio válido se aplican en la siguiente sesión válida.
        while ev_idx < len(events) and events[ev_idx] <= day:
            ex = events[ev_idx]
            pending_split *= split_on.get(ex, 1.0)
            pending_div += div_on.get(ex, 0.0)
            ev_idx += 1
        key = date(day.year, day.month, 1)
        crosses_block = prev_day is not None and bisect_right(
            blocked_sorted, prev_day
        ) < bisect_left(blocked_sorted, day)
        if crosses_block:
            broken.add(key)
        if prev_day is not None and (day - prev_day).days > MAX_PRICE_GAP_DAYS:
            # Hueco de precios: la variación acumulada no se atribuye a un solo mes.
            broken.add(key)
        elif prev_close is not None and prev_close > 0:
            r = (close * pending_split + pending_div) / prev_close
            growth[key] = growth.get(key, 1.0) * r
        pending_split, pending_div = 1.0, 0.0
        prev_close, prev_day = float(close), day
    months = sorted(growth)
    if not months:
        return empty_monthly()
    # El primer mes está incompleto (empieza a mitad) y los meses con huecos, también: se descartan.
    broken |= blocked_months
    rows = [{"month": m, "ret": growth[m] - 1.0} for m in months[1:] if m not in broken]
    return pl.DataFrame(rows, schema=MONTHLY)
