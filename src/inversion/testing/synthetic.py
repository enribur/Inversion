"""Datos sintéticos bitemporales para tests.

Incluyen deliberadamente las situaciones que provocan lookahead: revisiones de precios conocidas
más tarde, splits anunciados antes y después de su fecha efectiva, y vintages macroeconómicos.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

import numpy as np
import polars as pl

from inversion.core.timeutil import market_close_utc

INSTRUMENTS = (1, 2)
MACRO_SERIES = ("HICP_ES",)
START = date(2020, 1, 1)


def business_days(start: date, n: int) -> list[date]:
    days: list[date] = []
    d = start
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


def _meta(n: int, source: str) -> dict[str, list[object]]:
    return {
        "valid_to": [None] * n,
        "source": [source] * n,
        "naturaleza": ["hecho"] * n,
        "quality_flag": ["ok"] * n,
    }


def make_prices(seed: int = 7, n_days: int = 600) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    days = business_days(START, n_days)
    rows: list[dict[str, object]] = []
    for inst in INSTRUMENTS:
        log_px = np.cumsum(rng.normal(0.0003, 0.01, size=n_days)) + np.log(100.0)
        closes = np.exp(log_px)
        # Split 2:1 del instrumento 1 en la sesión 400: el precio bruto se divide entre 2.
        if inst == 1:
            closes[400:] = closes[400:] / 2.0
        # Split 3:1 del instrumento 2 en la sesión 300 (comunicado tarde).
        if inst == 2:
            closes[300:] = closes[300:] / 3.0
        for i, d in enumerate(days):
            known = market_close_utc(d, time(17, 35), "Europe/Madrid")
            c = float(closes[i])
            rows.append({"instrument_id": inst, "valid_from": d, "close": c, "known_at": known})
            if rng.random() < 0.05:  # revisión conocida días después
                revised_known = known + timedelta(days=int(rng.integers(1, 30)))
                rows.append(
                    {
                        "instrument_id": inst,
                        "valid_from": d,
                        "close": c * float(rng.uniform(0.97, 1.03)),
                        "known_at": revised_known,
                    }
                )
    df = pl.DataFrame(rows)
    n = df.height
    return df.with_columns(
        pl.col("close").alias("open"),
        pl.col("close").alias("high"),
        pl.col("close").alias("low"),
        pl.lit(1000.0).alias("volume"),
        pl.lit("EUR").alias("currency"),
        **{k: pl.Series(v) for k, v in _meta(n, "synthetic").items()},
    )


def make_corporate_actions() -> pl.DataFrame:
    days = business_days(START, 600)
    ex1 = days[400]
    ex2 = days[300]
    rows = [
        # Split del instrumento 1, anunciado 10 días antes de la fecha ex.
        {
            "instrument_id": 1,
            "action_type": "split",
            "ex_date": ex1,
            "ratio": 2.0,
            "valid_from": ex1,
            "known_at": datetime.combine(ex1 - timedelta(days=10), time(8), tzinfo=UTC),
        },
        # Split ficticio del instrumento 2 conocido tarde (después de su fecha ex): no debe
        # aplicarse antes de conocerse.
        {
            "instrument_id": 2,
            "action_type": "split",
            "ex_date": ex2,
            "ratio": 3.0,
            "valid_from": ex2,
            "known_at": datetime.combine(ex2 + timedelta(days=5), time(8), tzinfo=UTC),
        },
    ]
    df = pl.DataFrame(rows).with_columns(pl.lit(None, dtype=pl.Object).alias("detail"))
    return df.with_columns(**{k: pl.Series(v) for k, v in _meta(df.height, "synthetic").items()})


def make_macro(seed: int = 11) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    rows: list[dict[str, object]] = []
    level = 100.0
    for k in range(60):
        y, m = divmod((START.year - 2) * 12 + k, 12)
        period = date(y, m + 1, 1)
        level *= 1 + float(rng.normal(0.002, 0.003))
        pub = datetime(y + (m + 1) // 12, (m + 1) % 12 + 1, 15, 10, tzinfo=UTC)
        rows.append(
            {"series_code": "HICP_ES", "valid_from": period, "value": level, "known_at": pub}
        )
        # Revisión (vintage posterior) un mes después de la primera publicación.
        rows.append(
            {
                "series_code": "HICP_ES",
                "valid_from": period,
                "value": level * float(rng.uniform(0.998, 1.002)),
                "known_at": pub + timedelta(days=31),
            }
        )
    df = pl.DataFrame(rows).with_columns(pl.lit("indice").alias("unit"))
    return df.with_columns(**{k: pl.Series(v) for k, v in _meta(df.height, "synthetic").items()})


def make_tables() -> dict[str, pl.DataFrame]:
    return {
        "price_daily": make_prices(),
        "corporate_action": make_corporate_actions(),
        "macro_observation": make_macro(),
    }


def entities_for(kind: str) -> tuple[object, ...]:
    return {"instrument_id": INSTRUMENTS, "series_code": MACRO_SERIES}[kind]
