"""No-lookahead del backtester (docs/plan_hito_0_6.md §3).

1. Invariancia: alterar los datos posteriores a T (precios ×3 de un instrumento, una distribución)
   no cambia ni una operación ni un valor liquidativo hasta T.
2. La estrategia solo ve su vista PIT: nunca un dato con valid_from posterior al día.
3. Control del propio test: una estrategia con una puerta trasera al futuro (el `Market`) lo
   incumple. Si no lo incumpliera, el test 1 no serviría para detectar fugas.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import pytest

from inversion.backtest.config import BacktestConfig, OrderPolicy, load_delisting, load_tax
from inversion.backtest.engine import BacktestResult, FixedWeights, run_backtest
from inversion.backtest.market import Bar, Market
from inversion.backtest.synthetic import etf, pit_reader, simple_costs, weekdays
from inversion.pit.api import PitView
from inversion.validation.tracking import SinRegistro

DAYS = weekdays(date(2022, 1, 3), date(2024, 12, 31))
T = date(2023, 6, 15)  # a mitad de mes: la mirada al futuro del oráculo cruza T


def price_path(seed: int) -> dict[date, Bar]:
    out, p = {}, 50.0
    for n, d in enumerate(DAYS):
        p *= math.exp(0.012 * math.sin(n * 0.37 * seed + seed) + 0.0002)
        out[d] = Bar(open=p * 0.999, close=p, volume=2e5)
    return out


def market(future_factor: float = 1.0) -> Market:
    bars = {i: price_path(i) for i in (1, 2, 3)}
    if future_factor != 1.0:
        bars = {
            i: {
                d: (Bar(b.open, b.close * future_factor, b.volume) if d > T and i == 3 else b)
                for d, b in bs.items()
            }
            for i, bs in bars.items()
        }
    dists = {1: {date(2022, 6, 15): (0.4, "EUR")}}
    if future_factor != 1.0:
        dists[1][date(2023, 9, 15)] = (25.0, "EUR")  # distribución futura absurda
    return Market(info={i: etf(i) for i in (1, 2, 3)}, bars=bars, distributions=dists)


def run(strategy: object, m: Market) -> BacktestResult:
    cfg = BacktestConfig(
        start=DAYS[0],
        end=DAYS[-1],
        initial_capital=1000,
        monthly_contribution=250,
        order_policy=OrderPolicy.COMPLETO,
        rebalance_band=0.02,
    )
    return run_backtest(
        cfg,
        strategy,
        m,
        pit_reader(m),
        simple_costs(),
        load_tax(),
        load_delisting(),
        tracker=SinRegistro("test"),
    )  # type: ignore[arg-type]


def until_t(res: BacktestResult) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
    trades = [
        (t.day, t.iid, t.side, t.qty, round(t.value_eur, 9)) for t in res.trades if t.day <= T
    ]
    navs = [(r.day, round(r.nav, 9), round(r.cash, 9)) for r in res.records if r.day <= T]
    return trades, navs


@dataclass
class Momentum:
    """Honesta: el instrumento con mejor rentabilidad de 60 sesiones, según su vista PIT."""

    name: str = "momento"
    tables: frozenset[str] = frozenset({"price_daily"})
    seen_max: list[tuple[date, date]] = field(default_factory=list)

    def is_rebalance_day(self, day: date, prev: date | None) -> bool:
        return prev is None or day.month != prev.month

    def target_weights(self, view: PitView, day: date) -> dict[int, float]:
        df = view.read("price_daily", filters={"instrument_id": [1, 2, 3]})
        if df.is_empty():
            return {}
        self.seen_max.append((day, df["valid_from"].max()))  # type: ignore[arg-type]
        best, best_ret = None, -1e9
        for iid in (1, 2, 3):
            closes = df.filter(df["instrument_id"] == iid).sort("valid_from")["close"].to_list()
            if len(closes) > 60:
                r = closes[-1] / closes[-61] - 1
                if r > best_ret:
                    best, best_ret = iid, r
        return {best: 1.0} if best else {}


@dataclass
class Oracle:
    """Trampa deliberada: mira el precio de dentro de 20 sesiones en el `Market`."""

    m: Market
    name: str = "oraculo"
    tables: frozenset[str] = frozenset({"price_daily"})

    def is_rebalance_day(self, day: date, prev: date | None) -> bool:
        return prev is None or day.month != prev.month

    def target_weights(self, view: PitView, day: date) -> dict[int, float]:
        del view
        i = DAYS.index(day)
        future = DAYS[min(i + 20, len(DAYS) - 1)]
        rets = {k: self.m.bars[k][future].close / self.m.bars[k][day].close for k in (1, 2, 3)}
        return {max(rets, key=lambda k: rets[k]): 1.0}


@pytest.mark.parametrize(
    "strategy_factory", [lambda m: FixedWeights({1: 0.5, 2: 0.3, 3: 0.2}), lambda m: Momentum()]
)
def test_future_data_does_not_change_the_past(strategy_factory: object) -> None:
    base, altered = market(), market(future_factor=3.0)
    a = until_t(run(strategy_factory(base), base))  # type: ignore[operator]
    b = until_t(run(strategy_factory(altered), altered))  # type: ignore[operator]
    assert a[0], "sin operaciones antes de T: el test no probaría nada"
    assert a == b


def test_strategy_only_sees_its_pit_view() -> None:
    s = Momentum()
    m = market()
    run(s, m)
    assert s.seen_max and all(seen <= day for day, seen in s.seen_max)


def test_control_backdoor_strategy_is_caught() -> None:
    base, altered = market(), market(future_factor=3.0)
    a = until_t(run(Oracle(base), base))
    b = until_t(run(Oracle(altered), altered))
    assert a != b  # el test de invariancia detecta la fuga
    honest = run(Momentum(), base)
    cheat = run(Oracle(base), base)
    assert cheat.final_nav > honest.final_nav  # y la trampa "rinde" de forma imposible


def test_spread_estimators_only_use_past_sessions() -> None:
    """Auditoría 2026-12-02: estimadores del spread sin test efectivo (simple_costs los anulaba)."""
    clean, poisoned = market(), market(3.0)  # el instrumento 3 se multiplica ×3 después de T
    for d in [x for x in DAYS if x <= T][-60:]:
        for iid in (1, 2, 3):
            assert clean.traded_value_median(iid, d) == poisoned.traded_value_median(iid, d), d
            assert clean.vol_ratio(iid, d) == poisoned.vol_ratio(iid, d), d
    # Control: después de T sí cambian (el test detectaría una ventana que mirase adelante).
    later = [x for x in DAYS if x > T][30]
    assert clean.traded_value_median(3, later) != poisoned.traded_value_median(3, later)


@pytest.mark.parametrize(
    "strategy_factory", [lambda m: FixedWeights({1: 0.5, 2: 0.3, 3: 0.2}), lambda m: Momentum()]
)
def test_future_data_does_not_change_the_past_with_real_costs(strategy_factory: object) -> None:
    """Invariancia con costes reales (tramos de spread y multiplicador de volatilidad activos)."""
    from inversion.backtest.config import load_costs

    def run_real(strategy: object, m: Market) -> BacktestResult:
        cfg = BacktestConfig(
            start=DAYS[0],
            end=DAYS[-1],
            initial_capital=1000,
            monthly_contribution=250,
            order_policy=OrderPolicy.COMPLETO,
            rebalance_band=0.02,
        )
        return run_backtest(
            cfg,
            strategy,
            m,
            pit_reader(m),
            load_costs(),
            load_tax(),
            load_delisting(),
            tracker=SinRegistro("test"),
        )  # type: ignore[arg-type]

    a = run_real(strategy_factory(market()), market())  # type: ignore[operator]
    b = run_real(strategy_factory(market(3.0)), market(3.0))  # type: ignore[operator]
    assert until_t(a) == until_t(b)
