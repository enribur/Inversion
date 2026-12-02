"""Variables de precio de instrumentos cotizados (base de las señales de tendencia y riesgo)."""

from __future__ import annotations

import math

import polars as pl

from inversion.features.registry import feature
from inversion.pit.api import PitView

TRADING_DAYS_YEAR = 252
# Último precio utilizable como mucho N días naturales antes de la decisión; si no, abstención
# (un valor suspendido o deslistado no tiene "rentabilidad de 252 sesiones": auditoría 2026-12-02).
MAX_STALE_DAYS = 10


def adjusted_closes(view: PitView, instrument_id: int) -> pl.DataFrame:
    """Cierres ajustados por splits y ampliaciones liberadas (scrip) conocidos en `view.as_of`.

    Las filas en cuarentena (sin negociación: volumen 0 y O=H=L=C, relleno del proveedor) no son
    sesiones y se excluyen, igual que en el backtester.

    Los precios se guardan sin ajustar; los factores se aplican al vuelo usando solo las acciones
    corporativas con `known_at <= as_of`. Así un split anunciado después no altera precios pasados
    (trampa clásica de los precios ajustados hacia atrás).
    """
    prices = view.read(
        "price_daily", filters={"instrument_id": instrument_id}, valid_from_max=view.as_of.date()
    )
    prices = prices.filter(pl.col("quality_flag") != "cuarentena").select("valid_from", "close")
    if prices.is_empty():
        return prices
    actions = view.read(
        "corporate_action",
        filters={"instrument_id": instrument_id, "action_type": ["split", "contrasplit", "scrip"]},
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


def _fresh(view: PitView, px: pl.DataFrame) -> bool:
    """El último precio utilizable es reciente respecto a la fecha de decisión."""
    return not px.is_empty() and (view.as_of.date() - px["valid_from"][-1]).days <= MAX_STALE_DAYS


@feature(
    "trailing_price_return_252d",
    inputs=("price_daily", "corporate_action"),
    entity_kind="instrument_id",
    description="Rentabilidad de precio de las últimas 252 sesiones (ajustada por splits).",
)
def trailing_price_return_252d(view: PitView, instrument_id: int) -> float | None:
    px = adjusted_closes(view, instrument_id)
    if px.height < TRADING_DAYS_YEAR + 1 or not _fresh(view, px):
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
    if px.height < TRADING_DAYS_YEAR + 1 or not _fresh(view, px):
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
