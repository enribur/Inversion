"""Hito 2.3: las órdenes del runtime son las del motor validado (fidelidad por construcción).

El motor corre 24 meses con la estrategia validada (SurvivalWeights, regla v4) en un mercado
sintético con una caída fuerte. En cada decisión mensual se capturan lo que vio y las órdenes que
aprobó; después, el runtime reconstruye la cartera DESDE EL LIBRO DE MOVIMIENTOS (las ejecuciones y
aportaciones del motor como movimientos) y tiene que proponer exactamente las mismas órdenes.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pytest

import inversion.backtest.engine as E
from inversion.backtest.config import load_costs, load_delisting, load_tax
from inversion.backtest.market import Bar, Market
from inversion.backtest.synthetic import etf, pit_reader, weekdays
from inversion.portfolio.ledger import Event, Kind, replay
from inversion.portfolio.orders import engine_inputs, plan_orders
from inversion.risk.overlay import SurvivalWeights
from inversion.risk.risk_engine import Decision, month_key
from inversion.risk.system import load_system
from inversion.simulation.validate import owner_config
from inversion.validation.tracking import SinRegistro

SYS = load_system()
IDS = {c: i + 1 for i, c in enumerate(SYS.classes)}
TAX, COSTS = load_tax(), load_costs()
A = "paper"


def _market(seed: int = 3) -> tuple[Market, dict[date, np.ndarray]]:
    rng = np.random.default_rng(seed)
    days = weekdays(date(2027, 1, 4), date(2028, 12, 29))
    start = {"rv": 100.0, "es": 30.0, "bonos": 140.0, "oro": 250.0, "mon": 140.0}
    vol = {"rv": 0.012, "es": 0.014, "bonos": 0.004, "oro": 0.009, "mon": 0.0002}
    crash = set(days[180:215])  # unos −35 % en la renta variable
    bars: dict[int, dict[date, Bar]] = {}
    rets: dict[date, np.ndarray] = {d: np.zeros(len(SYS.classes)) for d in days}
    for j, c in enumerate(SYS.classes):
        p, out = start[c], {}
        for d in days:
            r = rng.normal(0.0003, vol[c]) - (0.012 if c in ("rv", "es") and d in crash else 0.0)
            p *= 1 + r
            rets[d][j] = r
            out[d] = Bar(open=p, close=p, volume=5e6)
        bars[IDS[c]] = out
    info = {i: etf(i, exchange="MC" if c == "es" else "XETRA") for c, i in IDS.items()}
    return Market(info=info, bars=bars), rets


def _run_engine(market: Market, rets: dict[date, np.ndarray],
                monkeypatch: pytest.MonkeyPatch) -> tuple[Any, list[dict[str, Any]]]:  # fmt: skip
    seen: list[dict[str, Any]] = []
    orig_make, orig_check = E.make_orders, E.risk_check

    def make(cfg: Any, day: date, targets: Any, values: Any, qty: Any, prices: Any, cash: float,
             nav: float, reserve: float, buffer: float, no_buy: Any,
             force: Any) -> Any:  # fmt: skip
        seen.append({"day": day, "targets": dict(targets), "values": dict(values), "cash": cash,
                     "nav": nav, "reserve": reserve, "buffer": buffer, "prices": dict(prices),
                     "force": frozenset(force)})  # fmt: skip
        return orig_make(cfg, day, targets, values, qty, prices, cash, nav, reserve, buffer,
                         no_buy, force)  # fmt: skip

    def check(*a: Any) -> Any:
        approved, vetoed = orig_check(*a)
        seen[-1]["approved"] = sorted((o.iid, o.side, o.qty) for o in approved)
        return approved, vetoed

    monkeypatch.setattr(E, "make_orders", make)
    monkeypatch.setattr(E, "risk_check", check)
    days = sorted(rets)
    months = {(d.year, d.month) for d in days}
    s_tables = {m: np.linspace(0.20, 0.02, len(SYS.steps)) for m in months}
    strat = SurvivalWeights(SYS.classes, IDS, list(SYS.steps), rets, s_tables, SYS.max_dd,
                            SYS.max_change)  # fmt: skip
    cfg = owner_config(IDS, SYS.classes, window=(days[0], days[-1]), fractional=False, limits=True,
                       tariff=SYS.tariff, min_order=SYS.min_order_eur,
                       min_liquidity=SYS.min_cash)  # fmt: skip
    res = E.run_backtest(cfg, strat, market, pit_reader(market), COSTS, TAX, load_delisting(),
                         tracker=SinRegistro("fidelidad 2.3"))  # fmt: skip
    return res, seen


def _ledger(res: Any, until: date) -> list[Event]:
    """Las ejecuciones y aportaciones del motor como movimientos del libro."""
    from datetime import UTC, datetime

    def at(d: date) -> datetime:
        return datetime(d.year, d.month, d.day, 18, tzinfo=UTC)

    evs = [Event(A, f"ap-{d}", Kind.APORTACION, d, at(d), -amount)
           for d, amount in res.flows if amount < 0 and d <= until]  # fmt: skip
    for n, t in enumerate(res.trades):
        if t.day > until:
            continue
        if t.side > 0:
            evs.append(Event(A, f"t{n:04d}", Kind.COMPRA, t.day, at(t.day),
                             -(t.value_eur + t.costs.explicit), t.iid, t.qty,
                             fee_eur=t.costs.explicit))  # fmt: skip
        else:
            evs.append(Event(A, f"t{n:04d}", Kind.VENTA, t.day, at(t.day),
                             t.value_eur - t.costs.explicit, t.iid, t.qty,
                             fee_eur=t.costs.explicit))  # fmt: skip
    prev_paid = 0.0
    for r in res.records:
        if r.day <= until and r.taxes_paid > prev_paid + 1e-9:
            evs.append(Event(A, f"irpf-{r.day}", Kind.IMPUESTO, r.day, at(r.day),
                             -(r.taxes_paid - prev_paid)))  # fmt: skip
        prev_paid = r.taxes_paid
    return evs


def test_runtime_orders_equal_the_validated_engine_month_by_month(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    market, rets = _market()
    res, seen = _run_engine(market, rets, monkeypatch)
    reader = pit_reader(market)
    cls_of = {i: c for c, i in IDS.items()}
    prev: dict[str, float] | None = None
    compared = forced = bought = 0
    for s in seen:
        day = s["day"]
        targets = {cls_of[i]: w for i, w in s["targets"].items()}
        step = next(k for k in range(len(SYS.steps)) if SYS.weights(k) == pytest.approx(targets))
        decision = Decision(day, step, targets, step > 0, changed=prev is None or targets != prev,
                            month=month_key(day), config_sha=SYS.config_sha)  # fmt: skip
        events = _ledger(res, day)
        state = replay(events, TAX, until=day)
        inp = engine_inputs(SYS, decision, prev, state, events, market, reader, IDS, COSTS, TAX)
        assert inp.cash == pytest.approx(s["cash"], abs=0.05), day
        assert inp.nav == pytest.approx(s["nav"], abs=0.05), day
        assert inp.reserve == pytest.approx(s["reserve"], abs=0.05), day
        assert inp.prices == s["prices"] and inp.buffer == s["buffer"], day
        assert inp.force_sell == s["force"], day
        plan = plan_orders(SYS, decision, prev, state, events, market, reader, IDS, COSTS, TAX, A)
        got = sorted((o.instrument_id, o.side, o.qty) for o in plan.orders)
        assert got == s["approved"], day
        compared += 1
        forced += bool(s["force"])
        bought += any(side > 0 for _, side, _ in got)
        prev = targets
    assert compared >= 23 and forced >= 1 and bought >= 8  # ejercita compras y ventas forzosas


def test_no_orders_without_a_monthly_decision_or_with_abstention() -> None:
    market, _ = _market()
    reader = pit_reader(market)
    day = date(2027, 2, 10)
    state = replay([], TAX)
    calm = Decision(day, 0, SYS.weights(0), False, config_sha=SYS.config_sha)
    plan = plan_orders(SYS, calm, None, state, [], market, reader, IDS, COSTS, TAX, A)
    assert not plan.orders and plan.abstain == "sin decisión mensual hoy"
    stale = Decision(day, 0, SYS.weights(0), False, abstain="precio antiguo: oro",
                     month="2027-02")  # fmt: skip
    plan = plan_orders(SYS, stale, None, state, [], market, reader, IDS, COSTS, TAX, A)
    assert not plan.orders and "precio antiguo" in (plan.abstain or "")


def test_whole_share_buy_of_the_most_underweight_with_costs_and_stable_refs() -> None:
    """600 € en caja y cartera vacía: compra entera del más infraponderado (bonos, 35 %) con toda
    la liquidez invertible menos la holgura de costes; referencia idempotente."""
    market, _ = _market()
    reader = pit_reader(market)
    day = date(2027, 3, 1)
    evs = [Event(A, "ap1", Kind.APORTACION, date(2027, 1, 4),
                 E.decision_as_of(date(2027, 1, 4)), 600.0)]  # fmt: skip
    state = replay(evs, TAX, until=day)
    d = Decision(day, 0, SYS.weights(0), False, changed=True, month="2027-03")
    plan = plan_orders(SYS, d, None, state, evs, market, reader, IDS, COSTS, TAX, A)
    (o,) = plan.orders
    assert o.asset_class == "bonos" and o.side == 1 and o.qty == float(int(o.qty)) > 0
    assert o.qty * o.ref_price_eur <= 600.0 - 3.0
    assert o.est_costs_eur >= 3.0  # tarifa fija de IBKR: mínimo por orden
    again = plan_orders(SYS, d, None, state, evs, market, reader, IDS, COSTS, TAX, A)
    assert again.orders[0].order_ref == o.order_ref


def test_tax_reserve_counts_unpaid_prior_year_and_current_estimate() -> None:
    """Ganancia de 1.500 € en 2027 (19 %: 285 €). En marzo de 2028, sin el IRPF pagado, se reservan
    los 285 €; con el pago anotado en 2028, nada. Dentro de 2027, la estimación del año."""
    from inversion.portfolio.orders import tax_reserve

    def e(ref: str, kind: Kind, d: date, cash: float, **kw: Any) -> Event:
        return Event(A, ref, kind, d, E.decision_as_of(d), cash, **kw)

    evs = [e("ap", Kind.APORTACION, date(2027, 1, 4), 5000.0),
           e("c", Kind.COMPRA, date(2027, 2, 1), -1000.0, instrument_id=4, qty=10.0),
           e("v", Kind.VENTA, date(2027, 5, 3), 2500.0, instrument_id=4, qty=10.0)]  # fmt: skip
    rate = TAX.escalas[max(y for y in TAX.escalas if y <= 2027)][0][1]  # año más reciente
    for day in (date(2027, 6, 1), date(2028, 3, 1)):
        assert tax_reserve(replay(evs, TAX, until=day), evs, day, TAX) == pytest.approx(
            1500 * rate
        ), day
    paid = [*evs, e("irpf", Kind.IMPUESTO, date(2028, 6, 30), -1500 * rate)]
    day = date(2028, 7, 3)
    assert tax_reserve(replay(paid, TAX, until=day), paid, day, TAX) == pytest.approx(0.0)


def test_a_loss_sale_with_a_recent_buy_reports_the_two_month_rule() -> None:
    """Oro comprado caro hace un mes y muy por encima de su peso: la venta hasta el objetivo es con
    pérdida y quedan títulos de esa compra reciente, así que parte de la pérdida se difiere. La
    orden no cambia (es la del sistema validado); el coste fiscal queda anotado."""
    market, _ = _market()
    reader = pit_reader(market)
    day = date(2027, 6, 1)
    t0, t1 = date(2027, 1, 4), date(2027, 5, 3)
    evs = [Event(A, "ap1", Kind.APORTACION, t0, E.decision_as_of(t0), 5000.0),
           Event(A, "c1", Kind.COMPRA, t1, E.decision_as_of(t1), -3000.0, IDS["oro"],
                 10.0)]  # fmt: skip
    state = replay(evs, TAX, until=day)
    d = Decision(day, 0, SYS.weights(0), False, changed=True, month="2027-06")
    plan = plan_orders(SYS, d, None, state, evs, market, reader, IDS, COSTS, TAX, A)
    sale = [o for o in plan.orders if o.side < 0]
    assert sale and sale[0].asset_class == "oro" and sale[0].qty < 10
    assert any("dos meses" in n for n in plan.notes)
