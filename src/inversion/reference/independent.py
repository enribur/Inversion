"""Cálculo diario independiente del motor (docs/plan_hito_0_8.md §3.1).

Escrito aparte, sin usar `run_backtest`, `orders` ni la vista PIT: pesos con los cierres del
`Market` hasta el día de decisión (primera sesión del mes) y ajuste exacto al peso objetivo al
cierre de la sesión siguiente; la liquidez rinde el tipo a un día (sin negativos, como el motor).
Sin costes ni impuestos. Mide el motor, no los datos.
"""

from __future__ import annotations

import bisect
from collections.abc import Callable
from datetime import date, timedelta

from inversion.backtest.market import Market
from inversion.reference import rules

WeightsFn = Callable[[Market, dict[str, int], date], dict[str, float]]


def points_until(market: Market, iid: int, day: date) -> list[tuple[date, float]]:
    blocked = market.blocked.get(iid, set())
    return [(d, b.close) for d, b in market.bars[iid].items() if d <= day and d not in blocked]


def cash_return(market: Market, day: date, days: int = 365) -> float | None:
    """Media del tipo publicado ANTES del día de decisión × días/365 (el del día no se conoce)."""
    vals = [v for d, v in market.cash_rate_pct.items() if day - timedelta(days=days) <= d < day]
    if len(vals) < days // 2:
        return None
    return sum(vals) / len(vals) / 100 * days / 365


def fixed(weights: dict[str, float]) -> WeightsFn:
    return lambda m, ids, d: dict(weights)


def risk_parity(m: Market, ids: dict[str, int], day: date) -> dict[str, float]:
    rets = {}
    for k, i in ids.items():
        window = rules.year_window(points_until(m, i, day), day)
        rets[k] = rules.log_returns([c for _, c in window])
    return rules.inverse_realized_vol(rets, rules.MIN_DAILY_OBS)


def trend(m: Market, ids: dict[str, int], day: date) -> dict[str, float]:
    trailing = {
        k: rules.trailing_return(rules.year_window(points_until(m, i, day), day))
        for k, i in ids.items()
    }
    return rules.trend(trailing, cash_return(m, day))


STRATEGIES: dict[str, tuple[WeightsFn, bool]] = {
    "60_40": (fixed(rules.SIXTY_FORTY), False),
    "cartera_permanente": (fixed(rules.PERMANENT), True),
    "paridad_de_riesgo": (risk_parity, False),
    "tendencia": (trend, False),
}


def run(
    market: Market, ids: dict[str, int], name: str, start: date, end: date, capital: float
) -> list[tuple[date, float]]:
    fn, annual = STRATEGIES[name]
    days = market.sessions(start, end)
    cash, qty = capital, dict.fromkeys(ids.values(), 0.0)
    pending: dict[int, float] | None = None
    out: list[tuple[date, float]] = []
    prev: date | None = None
    rate_days = sorted(market.cash_rate_pct)

    def price(iid: int, d: date) -> float:
        lv = market.last_valid(iid, d)
        assert lv is not None, (iid, d)
        return lv[1]

    for d in days:
        if prev is not None and cash > 0:
            j = bisect.bisect_right(rate_days, prev)
            r = market.cash_rate_pct[rate_days[j - 1]] / 100 if j else 0.0
            cash += cash * max(r, 0.0) * (d - prev).days / 365
        if pending is not None:
            nav = cash + sum(q * price(i, d) for i, q in qty.items())
            for i in qty:
                target = pending.get(i, 0.0) * nav / price(i, d)
                cash -= (target - qty[i]) * price(i, d)
                qty[i] = target
            pending = None
        out.append((d, cash + sum(q * price(i, d) for i, q in qty.items())))
        new_period = prev is None or (d.year != prev.year if annual else d.month != prev.month)
        if new_period:
            w = fn(market, ids, d)
            pending = {ids[k]: x for k, x in w.items()}
        prev = d
    return out
