"""Venta por límite exterior en el motor (hito 1.4): misma regla que policy.simulate, paso 3."""

from __future__ import annotations

from datetime import date

import pytest

from inversion.backtest.config import BacktestConfig, OrderPolicy
from inversion.backtest.orders import make_orders

RV, ES, BON, ORO = 1, 2, 3, 4
TARGETS = {RV: 0.27, ES: 0.03, BON: 0.35, ORO: 0.15}
PRICES = dict.fromkeys(TARGETS, 1.0)


def _cfg(**kw: object) -> BacktestConfig:
    base: dict[str, object] = {
        "start": date(2020, 1, 1), "end": date(2020, 12, 31),
        "order_policy": OrderPolicy.APORTACIONES_CON_BANDA, "rebalance_band": 0.075,
        "fractional": True, "caps": {BON: 0.60, ORO: 0.15}, "group_caps": (((RV, ES), 0.50),),
    }  # fmt: skip
    return BacktestConfig(**(base | kw))  # type: ignore[arg-type]


def _sales(cfg: BacktestConfig, values: dict[int, float], cash: float) -> dict[int, float]:
    nav = sum(values.values()) + cash
    orders = make_orders(cfg, date(2020, 6, 1), TARGETS, values, dict(values), PRICES, cash, nav,
                         0.0, 0.0)  # fmt: skip
    return {o.iid: o.qty for o in orders if o.side < 0}


def test_gold_above_its_cap_is_sold_back_to_target() -> None:
    # Oro al 16 % con objetivo = límite = 15 %: vende 1 punto (no espera a objetivo + banda).
    s = _sales(_cfg(), {RV: 270, ES: 30, BON: 340, ORO: 160}, 200.0)
    assert set(s) == {ORO}
    assert abs(s[ORO] - 10.0) < 1e-6  # (0,16 − 0,15) × 1.000


def test_group_cap_sells_members_above_target() -> None:
    # Renta variable 52 % (> 50 %): venden global y España, cada una hasta su objetivo.
    s = _sales(_cfg(), {RV: 470, ES: 50, BON: 300, ORO: 100}, 80.0)
    assert abs(s[RV] - 200.0) < 1e-6 and abs(s[ES] - 20.0) < 1e-6
    assert BON not in s and ORO not in s


def test_within_limits_nothing_is_sold() -> None:
    assert _sales(_cfg(), {RV: 280, ES: 30, BON: 350, ORO: 150}, 190.0) == {}


def test_without_caps_only_the_band_sells() -> None:
    # Sin límites configurados, el 16 % de oro no vende (no pasa objetivo + banda).
    assert _sales(_cfg(caps={}, group_caps=()), {RV: 270, ES: 30, BON: 340, ORO: 160}, 200.0) == {}


def test_tiered_tariff_adds_the_per_order_fee_in_engine_and_simulator() -> None:
    import numpy as np

    from inversion.backtest.config import Tariff, load_costs
    from inversion.backtest.costs import commission
    from inversion.simulation.inputs import CLASSES
    from inversion.simulation.policy import simulate
    from inversion.simulation.run import Mix, base_spec

    costs = load_costs()
    assert commission(costs, Tariff.ESCALONADA, "XETRA", 250.0) == pytest.approx(1.45)
    assert commission(costs, Tariff.ESCALONADA, "MC", 250.0) == pytest.approx(3.0)  # sin escalonada
    assert commission(costs, Tariff.FIJA, "XETRA", 250.0) == pytest.approx(3.0)
    # Simulador: una compra de 250 € con la escalonada paga lo mismo que en el motor.
    spec = base_spec(Mix("x", {"rv": 1.0}), {}, 2026, tariff="ibkr_escalonada", caps=None,
                     group_caps=(), min_liquidity=0.0, initial=250.0, taxes=False,
                     distribution_yield=None)  # fmt: skip
    res = simulate(np.zeros((1, 1, len(CLASSES))), spec, 0.0)
    assert res.costs[0] == pytest.approx(1.45, abs=0.01)


def test_tiered_tariff_charges_spain_the_flat_tariff_like_the_engine() -> None:
    import numpy as np

    from inversion.simulation.inputs import CLASSES
    from inversion.simulation.policy import simulate
    from inversion.simulation.run import Mix, base_spec

    # Una compra de 250 € de España: en Madrid no hay escalonada, paga 3 € (motor: sin_escalonada).
    spec = base_spec(Mix("x", {"es": 1.0}), {}, 2026, tariff="ibkr_escalonada", caps=None,
                     group_caps=(), min_liquidity=0.0, initial=250.0, taxes=False,
                     distribution_yield=None)  # fmt: skip
    res = simulate(np.zeros((1, 1, len(CLASSES))), spec, 0.0)
    assert res.costs[0] == pytest.approx(3.0, abs=0.01)


def test_risk_engine_force_sell_and_no_buy() -> None:
    cfg = _cfg(caps={}, group_caps=())
    values = {RV: 270, ES: 30, BON: 350, ORO: 150}
    targets = {**TARGETS, ORO: 0.10}
    nav = 1000.0 + 200.0
    # Sin forzar: el oro (12,5 % frente a 10 %) no pasa la banda y no se vende.
    plain = make_orders(cfg, date(2020, 6, 1), targets, values, dict(values), PRICES, 200.0, nav,
                        0.0, 0.0)  # fmt: skip
    assert not [o for o in plain if o.side < 0]
    forced = make_orders(cfg, date(2020, 6, 1), targets, values, dict(values), PRICES, 200.0, nav,
                         0.0, 0.0, frozenset(), frozenset({ORO}))  # fmt: skip
    sells = {o.iid: o.qty for o in forced if o.side < 0}
    assert sells == pytest.approx({ORO: 150 - 0.10 * nav})
    # Veto: el más rezagado (oro con objetivo 25 %) no se compra; va al siguiente.
    t2 = {**TARGETS, ORO: 0.25}
    buys = make_orders(cfg, date(2020, 6, 1), t2, values, dict(values), PRICES, 200.0, nav,
                       0.0, 0.0, frozenset({ORO}))  # fmt: skip
    assert [o.iid for o in buys if o.side > 0] and all(o.iid != ORO for o in buys)
