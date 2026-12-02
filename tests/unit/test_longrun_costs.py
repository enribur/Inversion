"""Costes de negociación en la historia larga (hito 0.9)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from inversion.reference import longrun


def _df(months: int = 36) -> pd.DataFrame:
    idx = pd.date_range("2000-01-01", periods=months, freq="MS")
    rng = np.random.default_rng(1)
    return pd.DataFrame(
        {
            "rv": rng.normal(0.006, 0.04, months),
            "bonos": rng.normal(0.003, 0.01, months),
            "oro": rng.normal(0.003, 0.05, months),
            "cash": np.full(months, 0.002),
        },
        index=idx,
    )


def test_net_is_below_gross_and_first_month_pays_the_initial_purchase() -> None:
    run = longrun.run(_df(), "60_40")
    gross, net = run.returns, run.net_returns
    assert (net <= gross + 1e-15).all() and (net < gross).any()
    first_cost = (0.6 * 10 + 0.4 * 10) / 10_000  # compra inicial del 60/40
    assert (1 + net.iloc[0]) == pytest.approx((1 + gross.iloc[0]) * (1 - first_cost))


def test_buy_and_hold_months_cost_nothing() -> None:
    run = longrun.run(_df(), "cartera_permanente")  # rebalanceo solo en enero
    gross, net = run.returns, run.net_returns
    not_january = gross.index.month != 1
    assert np.allclose(net[not_january], gross[not_january])
