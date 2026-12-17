"""Liquidez mínima siempre (auditoría 2026-12-08, O4; `operativa.liquidez_minima_siempre`).

Antes, la liquidez mínima de las compras (caja + monetario ≥ 5 %) solo se comprobaba desde ≈
6.667 €. Comprobarla siempre sin más bloqueaba al sistema unos dos años (el plan compraba la clase
más atrasada con toda la caja y el verificador vetaba el lote mes tras mes;
scripts/diagnosticos/liquidez_minima.py). Ahora el plan (y el motor, con la misma fórmula) reserva
esa liquidez al dimensionar las compras, el envío recorta el margen del precio límite y el
verificador la comprueba siempre: el sistema invierte, nunca queda por debajo y no hay vetos.
"""

from __future__ import annotations

import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import sqlalchemy as sa
import yaml
from test_orders_runtime import IDS, _market
from test_verifier import RULES, buy, payload

import inversion.backtest.engine as E
import inversion.runtime.submit as SUB
from inversion.backtest.config import load_costs, load_delisting, load_tax
from inversion.backtest.market import Bar, Market
from inversion.backtest.synthetic import pit_reader
from inversion.core.config import config_dir
from inversion.db.schema import (
    alert,
    decision_input,
    guard_event,
    instrument,
    order_plan,
    order_submission,
    portfolio_event,
    quality_issue,
    risk_decision,
)
from inversion.guard import verifier as Vf
from inversion.guard.killswitch import load_guard_config
from inversion.portfolio.ledger import load, replay
from inversion.portfolio.orders import owner_floor
from inversion.risk.overlay import SurvivalWeights
from inversion.risk.risk_engine import month_key
from inversion.risk.system import load_system
from inversion.runtime.daily import Context, last_close_eur
from inversion.runtime.twin import run_twin
from inversion.simulation.validate import owner_config
from inversion.validation.tracking import SinRegistro

CONFIG = load_system()  # con el suelo activo desde el preregistro 2.7e (2026-12-09)
SYS = replace(CONFIG, liquidity_floor=0.0)  # el control: lo validado hasta la quinta ejecución
FLOOR = replace(SYS, liquidity_floor=SYS.limits.min_liquidity)
TAX, COSTS = load_tax(), load_costs()
MON = IDS["mon"]


def _db() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    for t in (instrument, portfolio_event, risk_decision, order_plan, order_submission,
              guard_event, alert, decision_input, quality_issue):  # fmt: skip
        t.create(eng)
    return eng


def _ctx(market: Any, days: list[date]) -> Context:
    calm = np.zeros(len(SYS.steps))
    return Context(market, pit_reader(market), IDS, COSTS, TAX,
                   {month_key(d): calm for d in days})  # fmt: skip


def _liquidity_after_buys(db: sa.Engine, ctx: Context, account: str) -> list[tuple[date, float]]:
    """(día, caja + monetario sobre el patrimonio) al cierre de cada día con compras."""
    with db.connect() as conn:
        evs = load(conn, account, E.decision_as_of(date(2100, 1, 1)))
    out = []
    for d in sorted({e.valid_from for e in evs if e.kind.value == "compra"}):
        st = replay([e for e in evs if e.valid_from <= d], ctx.tax_cfg, until=d)
        px = {i: last_close_eur(ctx.market, i, d) or 0.0 for i in st.positions()}
        nav = st.cash + sum(q * px[i] for i, q in st.positions().items())
        liq = st.cash + st.positions().get(MON, 0.0) * px.get(MON, 0.0)
        out.append((d, liq / nav))
    return out


def test_the_flag_reads_the_minimum_from_risk_limits(tmp_path: Path) -> None:
    assert CONFIG.liquidity_floor == CONFIG.limits.min_liquidity == 0.05  # activada (2.7e)
    assert owner_floor(CONFIG, IDS).liquidity_ids == (MON,)
    for f in ("sistema_fase1.yaml", "risk_limits.yaml"):
        shutil.copy(config_dir() / f, tmp_path / f)
    doc = yaml.safe_load((tmp_path / "sistema_fase1.yaml").read_text(encoding="utf-8"))
    doc["operativa"]["liquidez_minima_siempre"] = False
    (tmp_path / "sistema_fase1.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True),
                                                 encoding="utf-8")  # fmt: skip
    off = load_system(tmp_path)
    assert off.liquidity_floor == 0.0
    assert owner_floor(off, IDS).liquidity_ids == ()


def test_the_verifier_checks_it_below_the_steady_threshold_only_with_the_flag() -> None:
    """Un arranque de 600 €: la compra de 4 EUNL deja la liquidez en ≈ 0,3 %."""
    p = payload([buy(sym="EUNL.XETRA", qty=4, limit=101.0)])
    p["account"]["positions"] = {}
    p["account"]["cash"] = p["plan"]["cash"] = p["plan"]["nav"] = 410.0
    assert Vf.verify(p, replace(RULES, liquidity_always=False)).ok
    v = Vf.verify(p, replace(RULES, liquidity_always=True))
    assert not v.ok and any("liquidez en" in r for r in v.reasons), v.reasons
    p["orders"] = [buy(sym="EUNL.XETRA", qty=3, limit=101.0)]  # deja ≈ 25 %
    assert Vf.verify(p, replace(RULES, liquidity_always=True)).ok


def _cheap(k: float = 5.0) -> tuple[Market, dict[date, np.ndarray]]:
    """El mercado de los tests del runtime con precios k veces menores: títulos baratos, así una
    compra puede gastar casi toda la caja y el suelo actúa."""
    market, rets = _market()
    bars = {i: {d: Bar(b.open / k if b.open else None, b.close / k, b.volume)
                for d, b in bs.items()} for i, bs in market.bars.items()}  # fmt: skip
    return Market(info=market.info, bars=bars), rets


def test_the_twin_with_the_floor_makes_exactly_the_engine_trades() -> None:
    """La fidelidad de extremo a extremo se mantiene con el suelo activo: misma fórmula en el plan,
    en el motor y en el gemelo."""
    market, rets = _cheap()
    days = sorted(rets)
    calm = np.zeros(len(SYS.steps))
    strat = SurvivalWeights(SYS.classes, IDS, list(SYS.steps), rets,
                            {(d.year, d.month): calm for d in days}, SYS.max_dd,
                            SYS.max_change)  # fmt: skip
    fl = owner_floor(FLOOR, IDS)
    cfg = owner_config(IDS, SYS.classes, window=(days[0], days[-1]), fractional=False,
                       limits=True, tariff=SYS.tariff, min_order=SYS.min_order_eur,
                       min_liquidity=SYS.min_cash, spain_cap=SYS.spain_cap,
                       class_cap=SYS.class_cap, cap_band=SYS.cap_band,
                       liquidity_floor=fl.liquidity_floor,
                       liquidity_ids=fl.liquidity_ids)  # fmt: skip
    res = E.run_backtest(cfg, strat, market, pit_reader(market), COSTS, TAX, load_delisting(),
                         tracker=SinRegistro("gemelo"))  # fmt: skip
    db = _db()
    ctx = _ctx(market, days)
    run_twin(db, "a", FLOOR, ctx, days, cfg.initial_capital, cfg.monthly_contribution)
    with db.connect() as conn:
        evs = load(conn, "a", E.decision_as_of(days[-1]))
    twin = sorted((e.valid_from, e.instrument_id, 1 if e.kind.value == "compra" else -1, e.qty)
                  for e in evs if e.kind.value in ("compra", "venta"))  # fmt: skip
    engine = sorted((t.day, t.iid, t.side, t.qty) for t in res.trades)
    assert len(engine) >= 10 and twin == engine
    # Y el suelo actúa de verdad: sin él, el motor hace otras operaciones.
    res0 = E.run_backtest(cfg.model_copy(update={"liquidity_floor": 0.0}), strat, market,
                          pit_reader(market), COSTS, TAX, load_delisting(),
                          tracker=SinRegistro("sin suelo"))  # fmt: skip
    assert sorted((t.day, t.iid, t.side, t.qty) for t in res0.trades) != engine


Run = tuple[list[Any], sa.Engine, Context]


def _broker_run(system: Any, always: bool, monkeypatch: pytest.MonkeyPatch) -> Run:
    rules = replace(Vf.load_rules(), liquidity_always=always)
    monkeypatch.setattr(SUB, "load_rules", lambda *a, **k: rules)
    market, rets = _cheap()
    days = sorted(rets)[:300]
    db, ctx = _db(), _ctx(market, days)
    subs: list[Any] = []
    run_twin(db, "b", system, ctx, days, 100.0, 250.0, via_broker=load_guard_config(),
             on_submit=lambda d, s: subs.append(s))  # fmt: skip
    return subs, db, ctx


def test_through_the_real_path_the_floor_never_vetoes_and_always_holds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    subs, db, ctx = _broker_run(FLOOR, True, monkeypatch)
    real = [s for s in subs if s.blocked not in (None, "plan caducado")]
    assert not real, [(s.day, s.blocked, s.reasons) for s in real]
    liq = _liquidity_after_buys(db, ctx, "b")
    assert len(liq) >= 5
    assert min(x for _, x in liq) >= 0.05 - 1e-9, [x for x in liq if x[1] < 0.05]


def test_control_checking_it_always_without_the_reserve_blocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sin la reserva del plan, el mismo verificador veta lotes (lo que midió el diagnóstico)."""
    subs = _broker_run(SYS, True, monkeypatch)[0]
    vetoed = [s for s in subs if s.blocked and "liquidez en" in s.blocked]
    assert vetoed
