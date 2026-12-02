"""Reconciliación del backtester con vectorbt (docs/plan_hito_0_7.md).

Misma estrategia, mismos datos y misma convención en los dos motores: decisión con el cierre de la
primera sesión del mes, ejecución al cierre de la sesión siguiente hasta los pesos objetivo,
fracciones, sin costes ni impuestos.
Criterio: diferencia de CAGR < 0,1 pp/año.
"""

from __future__ import annotations

import math
import os
from datetime import date

import pandas as pd
import pytest

from inversion.backtest.config import BacktestConfig, OrderPolicy, load_delisting, load_tax
from inversion.backtest.engine import (
    BacktestResult,
    FixedWeights,
    first_session_of_month,
    run_backtest,
)
from inversion.backtest.market import Bar, Market
from inversion.backtest.synthetic import etf, pit_reader, simple_costs, weekdays

vbt = pytest.importorskip("vectorbt")

TOLERANCE_PP = 0.1


def ours(
    market: Market, weights: dict[int, float], start: date, end: date, reader: object = None
) -> BacktestResult:
    cfg = BacktestConfig(
        start=start,
        end=end,
        initial_capital=10_000,
        monthly_contribution=0,
        order_policy=OrderPolicy.COMPLETO,
        rebalance_band=0.0,
        max_orders_per_rebalance=len(weights),
        fractional=True,
        costs=False,
        taxes=False,
    )
    return run_backtest(
        cfg,
        FixedWeights(weights),
        market,
        reader or pit_reader(market),
        simple_costs(),
        load_tax(),
        load_delisting(),
    )  # type: ignore[arg-type]


def theirs(market: Market, weights: dict[int, float], start: date, end: date) -> pd.Series:
    days = market.sessions(start, end)
    close = pd.DataFrame(
        {
            i: [
                market.last_valid(i, d)[1] if market.last_valid(i, d) else float("nan")
                for d in days
            ]
            for i in weights
        },
        index=pd.DatetimeIndex(days),
    )
    size = pd.DataFrame(float("nan"), index=close.index, columns=close.columns)
    prev = None
    for n, d in enumerate(days):
        if first_session_of_month(d, prev) and n + 1 < len(days):
            for i, w in weights.items():
                # ejecución al cierre de la sesión siguiente
                size.iloc[n + 1, size.columns.get_loc(i)] = w
        prev = d
    pf = vbt.Portfolio.from_orders(
        close,
        size=size,
        size_type="targetpercent",
        group_by=True,
        cash_sharing=True,
        call_seq="auto",
        init_cash=10_000,
        fees=0.0,
        freq="1D",
    )
    return pf.value()


def replay_in_vectorbt(market: Market, result: BacktestResult, ids: list[int]) -> pd.Series:
    """Mismas operaciones (títulos y precio) en vectorbt: aísla la contabilidad de las órdenes."""
    days = [r.day for r in result.records]
    idx = pd.DatetimeIndex(days)
    price = pd.DataFrame(float("nan"), index=idx, columns=ids)
    for i in ids:
        price[i] = [
            market.last_valid(i, d)[1] if market.last_valid(i, d) else float("nan") for d in days
        ]
    size = pd.DataFrame(float("nan"), index=idx, columns=ids)
    exec_price = price.copy()
    for t in result.trades:
        size.loc[pd.Timestamp(t.day), t.iid] = t.side * t.qty
        exec_price.loc[pd.Timestamp(t.day), t.iid] = t.price_local
    pf = vbt.Portfolio.from_orders(
        price,
        size=size,
        size_type="amount",
        price=exec_price,
        group_by=True,
        cash_sharing=True,
        call_seq="auto",
        init_cash=result.config.initial_capital,
        fees=0.0,
        freq="1D",
    )
    return pf.value()


def cagr(values: list[float], days: list[date]) -> float:
    years = (days[-1] - days[0]).days / 365.25
    return (values[-1] / values[0]) ** (1 / years) - 1


def compare(
    market: Market, weights: dict[int, float], start: date, end: date, reader: object = None
) -> tuple[float, float]:
    a = ours(market, weights, start, end, reader)
    b = theirs(market, weights, start, end)
    days = [r.day for r in a.records]
    ca = cagr([r.nav for r in a.records], days)
    cb = cagr(list(b.values), days)
    return ca, cb


def test_synthetic_matches_vectorbt() -> None:
    days = weekdays(date(2018, 1, 1), date(2024, 12, 31))
    bars = {}
    for i in (1, 2, 3):
        p, bars[i] = 50.0, {}
        for n, d in enumerate(days):
            p *= math.exp(0.012 * math.sin(n * 0.37 * i + i) + 0.0002 * i)
            bars[i][d] = Bar(open=p, close=p, volume=2e5)
    m = Market(info={i: etf(i) for i in (1, 2, 3)}, bars=bars)
    w = {1: 0.5, 2: 0.3, 3: 0.2}
    ca, cb = compare(m, w, days[0], days[-1])
    assert abs(ca - cb) * 100 < TOLERANCE_PP, (ca, cb)
    # Con las mismas operaciones, la contabilidad tiene que coincidir (casi) exactamente.
    res = ours(m, w, days[0], days[-1])
    replay = replay_in_vectorbt(m, res, list(w))
    navs = [r.nav for r in res.records]
    assert max(abs(a / b - 1) for a, b in zip(navs, replay.values, strict=True)) < 1e-9


@pytest.mark.integration
@pytest.mark.skipif(not os.environ.get("INVERSION_DATABASE_URL"), reason="sin base de datos")
def test_real_60_40_matches_vectorbt() -> None:
    import sqlalchemy as sa

    from inversion.backtest.data import load_market, symbol_ids
    from inversion.db.schema import metadata
    from inversion.pit.api import SqlPitReader

    eng = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    ids = symbol_ids(eng, ["EUNL.XETRA", "SXRP.XETRA"])
    start, end = date(2015, 1, 2), date(2026, 11, 30)
    m = load_market(eng, list(ids.values()), start, end)
    w = {ids["EUNL.XETRA"]: 0.6, ids["SXRP.XETRA"]: 0.4}
    ca, cb = compare(m, w, start, end, SqlPitReader(eng, metadata))
    assert abs(ca - cb) * 100 < TOLERANCE_PP, (ca, cb)
