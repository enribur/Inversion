"""Venta por límite exterior en el motor (hito 1.4): misma regla que policy.simulate, paso 3."""

from __future__ import annotations

from datetime import date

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
