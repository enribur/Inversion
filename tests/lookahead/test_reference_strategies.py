"""No-lookahead de las estrategias de referencia del motor: deciden igual si se altera el futuro."""

from __future__ import annotations

import math
from datetime import date

from inversion.backtest.engine import decision_as_of
from inversion.backtest.market import Bar, Market
from inversion.backtest.synthetic import etf, pit_reader, weekdays
from inversion.pit.api import make_view
from inversion.reference.strategies import RiskParity, Trend

DAYS = weekdays(date(2020, 1, 1), date(2023, 12, 29))
T = date(2022, 6, 15)
IDS = {"rv": 1, "bonos": 2, "oro": 3}


def market(poison: bool) -> Market:
    bars = {}
    for i in (1, 2, 3):
        p, bars[i] = 50.0, {}
        for n, d in enumerate(DAYS):
            p *= math.exp(0.01 * math.sin(n * 0.3 * i + i) + 0.0003 * i)
            close = p * (5 if poison and d > T else 1)
            bars[i][d] = Bar(open=close, close=close, volume=1e5)
    return Market(info={i: etf(i) for i in (1, 2, 3)}, bars=bars)


def test_reference_strategies_ignore_future() -> None:
    clean, poisoned = market(False), market(True)
    for strat in (RiskParity(IDS), Trend(IDS)):
        for d in [x for x in DAYS if date(2021, 3, 1) <= x <= T][::20]:
            a = strat.target_weights(
                make_view(pit_reader(clean), decision_as_of(d), strat.tables), d
            )
            b = strat.target_weights(
                make_view(pit_reader(poisoned), decision_as_of(d), strat.tables), d
            )
            assert a == b, (strat.name, d)
