"""Rentabilidades diarias del modelo de riesgo (hito 1.5): casos a mano con un mercado sintético."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from inversion.backtest.market import Bar, Market
from inversion.backtest.synthetic import etf, weekdays
from inversion.risk.data import portfolio_returns, total_returns


def _bars(days: list[date], closes: list[float]) -> dict[date, Bar]:
    return {d: Bar(c, c, 1e6) for d, c in zip(days, closes, strict=True)}


def test_total_return_with_dividend_split_and_missing_day() -> None:
    days = weekdays(date(2024, 1, 1), date(2024, 1, 5))  # 5 sesiones
    m = Market(
        info={1: etf(1), 2: etf(2, exchange="MC")},
        bars={1: _bars(days, [100, 101, 102, 103, 104]),
              2: _bars([days[0], days[1], days[3], days[4]], [10.0, 10.0, 5.5, 5.5])},
        splits={2: {days[3]: 2.0}},          # 1 → 2 títulos el día 4
        distributions={2: {days[1]: (0.5, "EUR")}},  # 0,50 € el día 2
    )  # fmt: skip
    r1 = total_returns(m, 1, days)
    assert np.isnan(r1.iloc[0]) and r1.iloc[1] == pytest.approx(0.01)
    r2 = total_returns(m, 2, days)
    assert r2.iloc[1] == pytest.approx(0.05)  # (10 + 0,5) / 10 − 1
    assert r2.iloc[2] == 0.0  # sin cierre en Madrid ese día
    assert r2.iloc[3] == pytest.approx(5.5 * 2 / 10 - 1)  # split: 2 títulos de 5,5 por uno de 10


def test_instrument_switch_and_quality_flags() -> None:
    days = weekdays(date(2024, 1, 1), date(2024, 1, 31))
    n = len(days)
    old = list(100 * 1.001 ** np.arange(n))
    new = list(50 * 1.002 ** np.arange(n))
    flat = [20.0] * n  # cierres congelados todo el mes
    m = Market(info={1: etf(1), 2: etf(2), 3: etf(3)},
               bars={1: _bars(days, old), 2: _bars(days, new), 3: _bars(days, flat)})  # fmt: skip
    df, q = portfolio_returns(m, {"oro": 1, "mon": 3}, ("oro", 2, days[10]), 1, days[0], days[-1])
    assert df["oro"].iloc[:9].to_numpy() == pytest.approx(0.001)
    assert df["oro"].iloc[9:].to_numpy() == pytest.approx(0.002)  # desde el día del cambio
    assert q.stale["mon"] == n - 1 and q.stale["oro"] == 0
    assert q.jumps["oro"] == [] and q.missing["oro"] == 0


def test_quarantine_closes_only_in_the_declared_sensitivity() -> None:
    days = weekdays(date(2024, 1, 1), date(2024, 1, 3))
    m = Market(info={1: etf(1), 2: etf(2)},
               bars={1: _bars(days, [10, 10, 10]),
                     2: {days[0]: Bar(100, 100, 1e3), days[1]: Bar(101, 101, 0.0),
                         days[2]: Bar(102, 102, 1e3)}},
               blocked={2: {days[1]}})  # fmt: skip
    base, q = portfolio_returns(m, {"bonos": 2}, None, 1, days[0], days[-1])
    assert base["bonos"].tolist() == pytest.approx([0.0, 0.02])  # 0 y salto
    assert q.missing["bonos"] == 1 and q.quarantine["bonos"] == 1
    alt, q2 = portfolio_returns(m, {"bonos": 2}, None, 1, days[0], days[-1], quarantine=True)
    assert alt["bonos"].tolist() == pytest.approx([0.01, 102 / 101 - 1])
    assert q2.missing["bonos"] == 0


def test_foreign_currency_distribution_is_refused() -> None:
    days = weekdays(date(2024, 1, 1), date(2024, 1, 2))
    m = Market(info={1: etf(1)}, bars={1: _bars(days, [10.0, 10.0])},
               distributions={1: {days[1]: (0.1, "USD")}})  # fmt: skip
    with pytest.raises(ValueError, match="USD"):
        total_returns(m, 1, days)
