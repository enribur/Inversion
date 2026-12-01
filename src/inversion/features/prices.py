"""Variables de precio de instrumentos cotizados (base de las señales de tendencia y riesgo)."""

from __future__ import annotations

import math

import polars as pl

from inversion.features.registry import feature
from inversion.pit.api import PitView

TRADING_DAYS_YEAR = 252


def adjusted_closes(view: PitView, instrument_id: int) -> pl.DataFrame:
    """Cierres ajustados por splits conocidos en `view.as_of`.

    Los precios se guardan sin ajustar; los factores se aplican al vuelo usando solo las acciones
    corporativas con `known_at <= as_of`. Así un split anunciado después no altera precios pasados
    (trampa clásica de los precios ajustados hacia atrás).
    """
    prices = view.read(
        "price_daily", filters={"instrument_id": instrument_id}, valid_from_max=view.as_of.date()
    ).select("valid_from", "close")
    if prices.is_empty():
        return prices
    actions = view.read(
        "corporate_action",
        filters={"instrument_id": instrument_id, "action_type": ["split", "contrasplit"]},
    )
    out = prices.sort("valid_from").with_columns(pl.lit(1.0).alias("factor"))
    for row in actions.iter_rows(named=True):
        ratio = row["ratio"]
        if ratio is None or ratio <= 0 or row["ex_date"] > view.as_of.date():
            continue
        out = out.with_columns(
            pl.when(pl.col("valid_from") < row["ex_date"])
            .then(pl.col("factor") / ratio)
            .otherwise(pl.col("factor"))
            .alias("factor")
        )
    return out.select("valid_from", (pl.col("close") * pl.col("factor")).alias("adj_close"))


@feature(
    "trailing_price_return_252d",
    inputs=("price_daily", "corporate_action"),
    entity_kind="instrument_id",
    description="Rentabilidad de precio de las últimas 252 sesiones (ajustada por splits).",
)
def trailing_price_return_252d(view: PitView, instrument_id: int) -> float | None:
    px = adjusted_closes(view, instrument_id)
    if px.height < TRADING_DAYS_YEAR + 1:
        return None
    closes = px["adj_close"].to_list()
    start, end = closes[-(TRADING_DAYS_YEAR + 1)], closes[-1]
    if start is None or end is None or start <= 0:
        return None
    return float(end / start - 1.0)


@feature(
    "realized_vol_252d",
    inputs=("price_daily", "corporate_action"),
    entity_kind="instrument_id",
    description="Volatilidad anualizada de rentabilidades logarítmicas diarias (252 sesiones).",
)
def realized_vol_252d(view: PitView, instrument_id: int) -> float | None:
    px = adjusted_closes(view, instrument_id)
    if px.height < TRADING_DAYS_YEAR + 1:
        return None
    rets = (
        px.tail(TRADING_DAYS_YEAR + 1)
        .select(pl.col("adj_close").log().diff().alias("r"))
        .drop_nulls()["r"]
    )
    std = rets.std()
    if std is None or not isinstance(std, float) or math.isnan(std):
        return None
    return float(std * math.sqrt(TRADING_DAYS_YEAR))
