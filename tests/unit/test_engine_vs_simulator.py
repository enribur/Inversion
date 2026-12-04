"""Prueba diferencial motor ↔ simulador (auditoría 2026-12-04, menor 10): con la configuración del
sistema, `backtest.orders.make_orders` y `simulation.policy.simulate` (pasos 3 y 4) dejan las mismas
posiciones en estados aleatorios, con y sin cada corrección del 2.7 (España dentro de la renta
variable, máximos en las compras, venta por límite con banda). Fracciones y sin costes."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from inversion.backtest.config import BacktestConfig, OrderPolicy
from inversion.backtest.orders import make_orders
from inversion.simulation.policy import PolicySpec, simulate

K = 5  # rv, es, bonos, oro, mon
TG = np.array([0.27, 0.03, 0.35, 0.15, 0.20])
CAPS = np.array([1, 1, 0.60, 0.15, 1.0])
GROUP = (((0, 1), 0.50),)
SHARE = ((1, (0, 1), 0.15),)
IDS = list(range(1, K + 1))


def _engine(vals: np.ndarray, cash: float, mo: float, bcf: float | None, band: bool) -> np.ndarray:
    cfg = BacktestConfig(
        start=date(2020, 1, 1), end=date(2020, 12, 31),
        order_policy=OrderPolicy.APORTACIONES_CON_BANDA, rebalance_band=0.075, fractional=True,
        caps={IDS[j]: float(CAPS[j]) for j in range(K) if CAPS[j] < 1},
        group_caps=tuple((tuple(IDS[i] for i in m), c) for m, c in GROUP),
        share_caps=tuple((IDS[j], tuple(IDS[i] for i in m), c) for j, m, c in SHARE),
        min_order_eur=mo, buy_caps_from=bcf, min_liquidity=0.0, cap_sell_band=band,
    )  # fmt: skip
    values = {IDS[j]: float(vals[j]) for j in range(K) if vals[j] > 0}
    nav = sum(values.values()) + cash
    tg = {IDS[j]: float(TG[j]) for j in range(K)}
    orders = make_orders(cfg, date(2020, 6, 1), tg, values, dict(values), dict.fromkeys(IDS, 1.0),
                         cash, nav, 0.0, 0.0)  # fmt: skip
    out = vals.astype(float).copy()
    for o in orders:
        out[o.iid - 1] += o.side * o.qty
    return out


def _simulator(vals: np.ndarray, cash: float, mo: float, bcf: float | None,
               band: bool) -> np.ndarray:  # fmt: skip
    spec = PolicySpec(targets=TG, caps=CAPS, group_caps=GROUP, share_caps=SHARE, buy_caps_from=bcf,
                      cap_sell_band=band, min_liquidity=0.0, initial=0.0, monthly=0.0,
                      commission_rate=0.0, commission_min=0.0, taxes=False,
                      min_order=mo)  # fmt: skip
    rets = np.zeros((K + 1, 1, K))
    for k in range(K):  # trayectoria k + 1: la clase k sube un 100 % → su ganancia = lo que tiene
        rets[k + 1, 0, k] = 1.0
    res = simulate(rets, spec, 0.0, start_month=1, initial_values=vals.astype(float),
                   initial_cash=cash)  # fmt: skip
    return np.asarray(res.nav[1:, 1] - res.nav[0, 1])


@pytest.mark.parametrize("band", [False, True])
def test_engine_and_simulator_place_the_same_orders(band: bool) -> None:
    rng = np.random.default_rng(7)
    bad = []
    for n in range(1500):
        w = rng.dirichlet(np.ones(K) * rng.choice([0.5, 2, 10]))
        nav = float(rng.choice([800, 3000, 8000, 20000, 100000]))
        cashf = rng.uniform(0, 0.3)
        vals, cash = w * nav * (1 - cashf), nav * cashf
        mo = float(rng.choice([0.0, 500.0]))
        bcf = [None, 500.0 / 0.075][int(rng.integers(2))]
        e, s = _engine(vals, cash, mo, bcf, band), _simulator(vals, cash, mo, bcf, band)
        if np.abs(e - s).max() > 1e-6 * nav + 1e-6:
            bad.append((n, np.round(vals / nav, 3), round(cash / nav, 3), nav, mo, bcf))
    assert not bad, f"{len(bad)} discrepancias, p. ej. {bad[:3]}"
