"""No-lookahead de las estrategias de referencia del motor (auditoría 2026-12-02).

Cada día hasta T, los pesos con datos limpios y con el futuro envenenado (precios ×5 y tipos +20
puntos después de T) tienen que ser idénticos. Para que el test no sea vacío, se exige que las
estrategias decidan algo (pesos no vacíos) en la mayoría de los días y que el envenenamiento sí
cambie las decisiones posteriores a T.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time, timedelta

import polars as pl

from inversion.backtest.engine import decision_as_of
from inversion.backtest.market import Bar, Market
from inversion.backtest.synthetic import etf, pit_reader, weekdays
from inversion.pit.api import FramePitReader, make_view
from inversion.reference.strategies import RiskParity, Trend

DAYS = weekdays(date(2020, 1, 1), date(2023, 12, 29))
T = date(2022, 6, 15)
IDS = {"rv": 1, "bonos": 2, "oro": 3}


def market(poison: bool) -> Market:
    bars = {}
    for i in (1, 2, 3):
        p, bars[i] = 50.0, {}
        for n, d in enumerate(DAYS):
            p *= math.exp(0.01 * math.sin(n * 0.03 * i + i) + 0.0003 * (i - 2))
            close = p * (5 if poison and d > T else 1)
            bars[i][d] = Bar(open=close, close=close, volume=1e5)
    return Market(info={i: etf(i) for i in (1, 2, 3)}, bars=bars)


def reader(m: Market, poison: bool) -> FramePitReader:
    prices = pit_reader(m)._tables["price_daily"]
    rates = pl.DataFrame(
        [
            {
                "rate_code": "ESTR",
                "valid_from": d,
                "rate_pct": 1.0 + math.sin(n / 40) + (20.0 if poison and d > T else 0.0),
                "valid_to": None,
                # el €STR de un día se publica a la mañana siguiente
                "known_at": datetime.combine(d + timedelta(days=1), time(8, 0), UTC),
                "naturaleza": "hecho",
                "quality_flag": "ok",
            }
            for n, d in enumerate(DAYS)
        ],
        schema={
            "rate_code": pl.String(),
            "valid_from": pl.Date(),
            "rate_pct": pl.Float64(),
            "valid_to": pl.Date(),
            "known_at": pl.Datetime("us", "UTC"),
            "naturaleza": pl.String(),
            "quality_flag": pl.String(),
        },
    )
    return FramePitReader({"price_daily": prices, "risk_free_rate": rates})


def weights(strat: RiskParity | Trend, r: FramePitReader, d: date) -> dict[int, float]:
    return strat.target_weights(make_view(r, decision_as_of(d), strat.tables), d)


def test_reference_strategies_ignore_future() -> None:
    clean_m, bad_m = market(False), market(True)
    clean, bad = reader(clean_m, False), reader(bad_m, True)
    for strat in (RiskParity(IDS), Trend(IDS)):
        until_t = [d for d in DAYS if date(2021, 3, 1) <= d <= T]
        decided = 0
        for d in until_t:  # todos los días hasta T, no una muestra
            a, b = weights(strat, clean, d), weights(strat, bad, d)
            assert a == b, (strat.name, d)
            decided += bool(a)
        assert decided > 0.8 * len(until_t), (strat.name, "test vacío: casi nunca decide")
        # Control: el envenenamiento sí cambia decisiones posteriores a T (si no, no probaría nada).
        after = [d for d in DAYS if T < d <= date(2023, 6, 30)]
        assert any(weights(strat, clean, d) != weights(strat, bad, d) for d in after), strat.name


def test_trend_varies_over_time() -> None:
    """El mercado sintético hace que la tendencia cambie de clases (si no, no la ejercita)."""
    r = reader(market(False), False)
    seen = {tuple(sorted(weights(Trend(IDS), r, d))) for d in DAYS if date(2021, 3, 1) <= d <= T}
    assert len(seen) >= 3, seen
