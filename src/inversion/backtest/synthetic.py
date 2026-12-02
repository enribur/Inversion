"""Mercados sintéticos para tests y reconciliaciones (hito 0.6 y 0.7).

Un mismo conjunto de datos da el `Market` (ejecutar y valorar) y las tablas PIT (decidir), con
known_at = sesión a las 20:00 UTC: antes de la decisión de las 23:00 UTC del mismo día.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

import polars as pl

from inversion.backtest.config import CostConfig
from inversion.backtest.market import Bar, InstrumentInfo, Market
from inversion.pit.api import FramePitReader

KNOWN_TIME = time(20, 0)


def weekdays(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def flat_bars(days: list[date], price: float, volume: float = 1e6) -> dict[date, Bar]:
    return {d: Bar(open=price, close=price, volume=volume) for d in days}


def pit_reader(market: Market, raw_currency: dict[int, str] | None = None) -> FramePitReader:
    """Tablas PIT de precios a partir del mercado (una versión por sesión)."""
    rows = []
    for iid, bars in market.bars.items():
        ccy = (raw_currency or {}).get(iid, market.info[iid].currency)
        for d, b in bars.items():
            rows.append(
                {
                    "instrument_id": iid,
                    "valid_from": d,
                    "open": b.open,
                    "high": b.close,
                    "low": b.close,
                    "close": b.close,
                    "volume": b.volume,
                    "currency": ccy,
                    "valid_to": None,
                    "known_at": datetime.combine(d, KNOWN_TIME, UTC),
                    "naturaleza": "hecho",
                    "quality_flag": "ok",
                }
            )
    schema: dict[str, pl.DataType] = {
        "instrument_id": pl.Int64(),
        "valid_from": pl.Date(),
        "open": pl.Float64(),
        "high": pl.Float64(),
        "low": pl.Float64(),
        "close": pl.Float64(),
        "volume": pl.Float64(),
        "currency": pl.String(),
        "valid_to": pl.Date(),
        "known_at": pl.Datetime("us", "UTC"),
        "naturaleza": pl.String(),
        "quality_flag": pl.String(),
    }
    return FramePitReader({"price_daily": pl.DataFrame(rows, schema=schema)})


def etf(
    iid: int, currency: str = "EUR", isin: str | None = None, exchange: str = "XETRA"
) -> InstrumentInfo:
    return InstrumentInfo(iid, currency, "etf", exchange, isin or f"IE{iid:010d}")


def simple_costs(spread_bp: float = 10.0, min_eur: float = 3.0) -> CostConfig:
    """Costes redondos para calcular a mano: un tramo de spread, sin slippage ni impacto."""
    return CostConfig.model_validate(
        {
            "consultado": "2026-12-02",
            "tarifas": {
                "ibkr_fija": {"rate": 0.0005, "min_eur": min_eur},
                "ibkr_escalonada": {"rate": 0.0005, "min_eur": 1.0, "sin_escalonada": ["MC"]},
            },
            "cambio_divisa": {"rate": 0.00002, "min_eur": 2.0},
            "spread_bp_por_tramo": [{"min_negociado_eur": 0, "bp": spread_bp}],
            "spread_mult_volatilidad": {"min": 1.0, "max": 1.0},
            "slippage_bp": 0,
            "impacto": {"y": 0.0, "vol_diaria_min": 0.0, "sesiones_vol": 60},  # sin impacto
            "itf": {"rate": 0.002, "desde": "2021-01-16"},
            "interes_liquidez": {
                "umbral_eur": 10000,
                "patrimonio_completo_eur": 100000,
                "diferencial": 0.005,
            },
        }
    )
