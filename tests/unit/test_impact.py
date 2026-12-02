"""Impacto de mercado (hito 0.9): ley de la raíz cuadrada con estimadores solo del pasado."""

from __future__ import annotations

import math
from datetime import date

import pytest

from inversion.backtest.config import Tariff, load_costs
from inversion.backtest.costs import impact_bp, trade_costs
from inversion.backtest.market import Bar, Market
from inversion.backtest.synthetic import etf, weekdays

DAYS = weekdays(date(2023, 1, 2), date(2023, 6, 30))


def _market(volume: float) -> Market:
    bars = {
        d: Bar(open=p, close=p, volume=volume)
        for n, d in enumerate(DAYS)
        for p in [100 * math.exp(0.01 * math.sin(n))]
    }
    return Market(info={1: etf(1)}, bars={1: bars})


def test_zero_order_has_zero_impact() -> None:
    assert impact_bp(load_costs(), _market(1e4), 1, DAYS[-1], 0.0) == 0.0


def test_impact_grows_with_order_size_as_square_root() -> None:
    costs, m = load_costs(), _market(1e4)
    small = impact_bp(costs, m, 1, DAYS[-1], 1_000)
    big = impact_bp(costs, m, 1, DAYS[-1], 4_000)
    assert small is not None and big is not None and 0 < small < big
    assert big == pytest.approx(2 * small)  # √4 = 2


def test_small_order_in_liquid_etf_is_small() -> None:
    """250 € frente a 1 M€ negociados al día: un par de pb (unos céntimos). La raíz cuadrada exagera
    con órdenes que caben en el spread: es una estimación prudente, no cero."""
    imp = impact_bp(load_costs(), _market(1e4), 1, DAYS[-1], 250)  # 100 € × 10.000 = 1 M€/día
    assert imp is not None and 0 < imp < 3.0


def test_no_volume_abstains_and_flags() -> None:
    costs, m = load_costs(), _market(0.0)
    assert impact_bp(costs, m, 1, DAYS[-1], 1_000) is None
    c = trade_costs(costs, m, Tariff.FIJA, 1, DAYS[-1], +1, 10, 100.0)
    assert c.sin_negociado and c.impact == 0.0


def test_vol_floor_applies_to_stale_prices() -> None:
    """Precio plano (ETF que no negocia): σ medida 0, se usa el mínimo declarado."""
    costs = load_costs()
    flat = Market(
        info={1: etf(1)}, bars={1: {d: Bar(open=100, close=100, volume=1e4) for d in DAYS}}
    )
    imp = impact_bp(costs, flat, 1, DAYS[-1], 1e6)
    expected = costs.impacto.y * costs.impacto.vol_diaria_min * math.sqrt(1e6 / 1e6) * 1e4
    assert imp == pytest.approx(expected)


def test_impact_is_in_the_fill_price() -> None:
    costs, m = load_costs(), _market(10.0)  # poco negociado: impacto visible
    c = trade_costs(costs, m, Tariff.FIJA, 1, DAYS[-1], +1, 100, 100.0)
    assert c.impact > 0
    assert c.fill_price > 100.0 * (1 + (c.spread_slippage / (100 * 100)))


def test_impact_and_daily_vol_do_not_look_ahead() -> None:
    """Envenenar el día de la decisión y los posteriores no cambia σ ni el impacto de ese día;
    envenenar el anterior sí (control: el test no es vacío)."""
    costs, t = load_costs(), DAYS[100]
    base = _market(10.0)

    def poisoned(from_day: date) -> Market:
        bars = {
            d: (
                Bar(open=b.open * 3, close=b.close * 3, volume=b.volume * 50)
                if d >= from_day
                else b
            )
            for d, b in base.bars[1].items()
        }
        return Market(info={1: etf(1)}, bars={1: bars})

    future = poisoned(t)
    assert future.daily_vol(1, t) == base.daily_vol(1, t)
    assert impact_bp(costs, future, 1, t, 5_000) == impact_bp(costs, base, 1, t, 5_000)
    past = poisoned(DAYS[99])
    assert impact_bp(costs, past, 1, t, 5_000) != impact_bp(costs, base, 1, t, 5_000)
