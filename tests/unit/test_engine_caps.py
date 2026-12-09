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
    fija = costs.tarifas["ibkr_fija"].min_eur  # 3,75 € desde el preregistro 2.7e
    assert commission(costs, Tariff.ESCALONADA, "MC", 250.0) == pytest.approx(
        fija
    )  # sin escalonada
    assert commission(costs, Tariff.FIJA, "XETRA", 250.0) == pytest.approx(fija)
    # Simulador: una compra de 250 € con la escalonada paga lo mismo que en el motor.
    spec = base_spec(Mix("x", {"rv": 1.0}), {}, 2026, tariff="ibkr_escalonada", caps=None,
                     group_caps=(), min_liquidity=0.0, initial=250.0, taxes=False,
                     distribution_yield=None)  # fmt: skip
    res = simulate(np.zeros((1, 1, len(CLASSES))), spec, 0.0)
    assert res.costs[0] == pytest.approx(1.45, abs=0.01)


def test_tiered_tariff_charges_spain_the_flat_tariff_like_the_engine() -> None:
    import numpy as np

    from inversion.backtest.config import load_costs
    from inversion.simulation.inputs import CLASSES
    from inversion.simulation.policy import simulate
    from inversion.simulation.run import Mix, base_spec

    # Una compra de 250 € de España: en Madrid no hay escalonada, paga el mínimo de la fija (motor:
    # sin_escalonada).
    spec = base_spec(Mix("x", {"es": 1.0}), {}, 2026, tariff="ibkr_escalonada", caps=None,
                     group_caps=(), min_liquidity=0.0, initial=250.0, taxes=False,
                     distribution_yield=None)  # fmt: skip
    res = simulate(np.zeros((1, 1, len(CLASSES))), spec, 0.0)
    assert res.costs[0] == pytest.approx(load_costs().tarifas["ibkr_fija"].min_eur, abs=0.01)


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


SPAIN = ((ES, (RV, ES), 0.15),)


def test_spain_is_bought_only_up_to_its_band_within_equity() -> None:
    """Preregistro 2.7: con 200 € de global y nada de España, España solo admite
    (0,15 × 200) / 0,85 = 35,29 € aunque sea la más rezagada."""
    tg = {RV: 0.15, ES: 0.25, BON: 0.35, ORO: 0.15}
    vals = {RV: 200.0, BON: 300.0, ORO: 150.0}
    cash = 350.0
    nav = sum(vals.values()) + cash

    def buys(cfg: BacktestConfig) -> dict[int, float]:
        orders = make_orders(cfg, date(2020, 6, 1), tg, vals, dict(vals), PRICES, cash, nav,
                             0.0, 0.0)  # fmt: skip
        return {o.iid: o.qty for o in orders if o.side > 0}

    assert buys(_cfg(share_caps=SPAIN))[ES] == pytest.approx(0.15 * 200 / 0.85)
    assert buys(_cfg())[ES] == pytest.approx(250.0)  # sin la corrección, todo lo invertible
    # Con compra mínima de 50 €, lo que cabe (35 €) no llega: la compra va a la siguiente (bonos).
    b = buys(_cfg(share_caps=SPAIN, min_order_eur=50.0))
    assert set(b) == {BON}, b


def test_spain_above_its_band_plus_tolerance_is_sold_to_target() -> None:
    # España = 30 / 120 = 25 % de la renta variable (> 15 + 7,5): vende hasta su objetivo DENTRO de
    # la renta variable (3 / 30 = 10 %): (30 − 0,10 × 120) / 0,9 = 20.
    s = _sales(_cfg(share_caps=SPAIN), {RV: 90, ES: 30, BON: 350, ORO: 150}, 380.0)
    assert set(s) == {ES} and s[ES] == pytest.approx(20.0)
    assert _sales(_cfg(), {RV: 90, ES: 30, BON: 350, ORO: 150}, 380.0) == {}


def test_the_system_uses_the_adopted_spain_correction() -> None:
    """Adoptada con el preregistro 2.7: el sistema la activa y el runtime la recibe."""
    from inversion.risk.system import load_system
    from inversion.simulation.validate import owner_config

    sys_ = load_system()
    assert sys_.spain_cap and sys_.class_cap and sys_.cap_band
    ids = {c: i for i, c in enumerate(sys_.classes, start=1)}
    cfg = owner_config(ids, sys_.classes, window=(date(2027, 1, 4), date(2027, 1, 4)),
                       fractional=False, limits=True, tariff=sys_.tariff,
                       min_order=sys_.min_order_eur, min_liquidity=sys_.min_cash,
                       spain_cap=sys_.spain_cap, class_cap=sys_.class_cap,
                       cap_band=sys_.cap_band)  # fmt: skip
    assert cfg.share_caps == ((ids["es"], (ids["rv"], ids["es"]), 0.15),)
    assert cfg.buy_caps_from == pytest.approx(sys_.min_order_eur / 0.075)
    assert cfg.cap_sell_band


def _buys(cfg: BacktestConfig, tg: dict[int, float], values: dict[int, float], cash: float,
          ) -> dict[int, float]:  # fmt: skip
    nav = sum(values.values()) + cash
    orders = make_orders(cfg, date(2020, 6, 1), tg, values, dict(values), PRICES, cash, nav,
                         0.0, 0.0)  # fmt: skip
    return {o.iid: o.qty for o in orders if o.side > 0}


def test_a_buy_does_not_take_its_class_above_its_max() -> None:
    """Preregistro 2.7b (el caso de 2015 en la puerta): con 1.700 € invertibles y el oro rezagado,
    el oro solo se compra hasta su 15 %; si lo que cabe no llega a la compra mínima, compra bonos;
    por debajo del umbral de patrimonio no se recorta."""
    vals = {RV: 2700.0, ES: 300.0, BON: 3000.0, ORO: 300.0}  # patrimonio 10.000 con 3.700 de caja
    assert _buys(_cfg(), TARGETS, vals, 3700.0) == {ORO: pytest.approx(1700.0)}
    assert _buys(_cfg(buy_caps_from=6667.0), TARGETS, vals, 3700.0) == {ORO: pytest.approx(1200.0)}
    assert _buys(_cfg(buy_caps_from=6667.0, min_order_eur=1300.0), TARGETS, vals, 3700.0) == {
        BON: pytest.approx(1700.0)}  # fmt: skip
    assert _buys(_cfg(buy_caps_from=20000.0), TARGETS, vals, 3700.0) == {ORO: pytest.approx(1700.0)}


def test_a_buy_does_not_take_its_group_above_its_max() -> None:
    # Renta variable 46 % con su máximo del 50 %: la global solo se compra 400 € de los 700.
    tg = {RV: 0.48, ES: 0.02, BON: 0.30, ORO: 0.0}
    vals = {RV: 4300.0, ES: 300.0, BON: 2700.0}
    assert _buys(_cfg(), tg, vals, 2700.0) == {RV: pytest.approx(700.0)}
    assert _buys(_cfg(buy_caps_from=6667.0), tg, vals, 2700.0) == {RV: pytest.approx(400.0)}


def test_limit_sales_trigger_above_max_plus_band_when_enabled() -> None:
    """Preregistro 2.7c: con `cap_sell_band`, el oro al 16 % (objetivo = máximo = 15 %) no se vende;
    al 23 % (> 15 % + 7,5) se vende hasta su objetivo."""
    assert _sales(_cfg(cap_sell_band=True), {RV: 270, ES: 30, BON: 340, ORO: 160}, 200.0) == {}
    s = _sales(_cfg(cap_sell_band=True), {RV: 270, ES: 30, BON: 270, ORO: 230}, 200.0)
    assert set(s) == {ORO} and abs(s[ORO] - 80.0) < 1e-6
