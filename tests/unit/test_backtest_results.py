"""Métricas (TWR, TIR) y registro en MLflow del backtester."""

from __future__ import annotations

from datetime import date

import pytest

from inversion.backtest.config import BacktestConfig, load_delisting, load_tax
from inversion.backtest.engine import FixedWeights, run_backtest
from inversion.backtest.market import Market
from inversion.backtest.results import metrics, xirr
from inversion.backtest.synthetic import etf, flat_bars, pit_reader, simple_costs, weekdays
from inversion.validation.tracking import SinRegistro


def test_xirr_known_values() -> None:
    assert xirr([(date(2020, 1, 1), -100), (date(2021, 1, 1), 110)]) == pytest.approx(0.1, abs=1e-3)
    assert xirr([(date(2020, 1, 1), -100)]) is None


def _flat_run() -> tuple[object, Market]:
    days = weekdays(date(2023, 1, 2), date(2023, 12, 29))
    m = Market(info={1: etf(1)}, bars={1: flat_bars(days, 10.0)})
    cfg = BacktestConfig(
        start=days[0], end=days[-1], initial_capital=1000, monthly_contribution=250, costs=False
    )
    res = run_backtest(
        cfg,
        FixedWeights({1: 1.0}),
        m,
        pit_reader(m),
        simple_costs(),
        load_tax(),
        load_delisting(),
        tracker=SinRegistro("test"),
    )
    return res, m


def test_flat_price_without_costs_has_zero_return_despite_contributions() -> None:
    res, m = _flat_run()
    k = metrics(res, m)  # type: ignore[arg-type]
    assert k["aportado"] == 1000 + 11 * 250
    assert k["patrimonio_final"] == pytest.approx(k["aportado"])
    assert k["twr_anual"] == pytest.approx(0.0, abs=1e-12)  # las aportaciones no son rentabilidad
    assert k["mwr_anual"] == pytest.approx(0.0, abs=1e-6)
