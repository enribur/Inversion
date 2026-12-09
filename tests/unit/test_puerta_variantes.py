"""Sexta ejecución de la puerta (config/preregistro_2_7e.yaml): las variantes cambian costes y
precio de ejecución en el motor y en el gemelo a la vez, sin tocar la configuración, y el motor
recibe la liquidez mínima siempre del sistema (si no, la fidelidad compararía dos sistemas
distintos)."""

from __future__ import annotations

import math
import sys
from datetime import date
from typing import Any

import numpy as np
import pytest
import sqlalchemy as sa
from test_orders_runtime import IDS, _market

import inversion.backtest.engine as E
import inversion.simulation.validate as V
from inversion.backtest.config import Execution, load_costs, load_delisting, load_tax
from inversion.backtest.market import Bar, Market
from inversion.backtest.synthetic import pit_reader
from inversion.core.config import REPO_ROOT
from inversion.db.schema import instrument, order_plan, portfolio_event, risk_decision
from inversion.portfolio.ledger import load
from inversion.risk.overlay import SurvivalWeights
from inversion.risk.risk_engine import month_key
from inversion.risk.system import load_system
from inversion.runtime.daily import Context
from inversion.runtime.twin import run_twin
from inversion.simulation.run import Mix
from inversion.validation.tracking import SinRegistro

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import puerta_fase2 as P

SYS = load_system()
TAX, COSTS = load_tax(), load_costs()


def test_the_variants_are_the_preregistered_ones_and_config_is_untouched() -> None:
    v = P.load_variants()
    assert list(v) == ["A", "B", "C", "D", "A3"]
    assert [k for k, x in v.items() if x["papel"] == "veredicto"] == ["A", "B"]
    assert COSTS.tarifas["ibkr_fija"].min_eur == 3.75  # config = preregistro (cambio 4)
    for name, slip, fee in (("A", 2, 3.75), ("B", 10, 3.75), ("C", 20, 3.75), ("A3", 2, 3.0)):
        c = P.variant_costs(COSTS, v[name])
        assert (c.slippage_bp, c.tarifas["ibkr_fija"].min_eur) == (slip, fee)
        assert c.tarifas["ibkr_escalonada"] == COSTS.tarifas["ibkr_escalonada"]
    assert P.EXECUTIONS[v["D"]["ejecucion"]] == (Execution.APERTURA_SIGUIENTE, "apertura")
    assert load_costs().slippage_bp == 2 and load_costs().tarifas["ibkr_fija"].min_eur == 3.75


def _with_opens() -> tuple[Market, dict[date, np.ndarray]]:
    """El mercado de los tests del runtime con la apertura distinta del cierre (±0,6 %)."""
    market, rets = _market()
    bars = {i: {d: Bar(b.close * (1 + 0.006 * math.sin(k + i)), b.close, b.volume)
                for k, (d, b) in enumerate(sorted(bs.items()))}
            for i, bs in market.bars.items()}  # fmt: skip
    return Market(info=market.info, bars=bars), rets


def _db() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    for t in (instrument, portfolio_event, risk_decision, order_plan):
        t.create(eng)
    return eng


def _trades(execution: Execution, twin_exec: str) -> tuple[list[Any], list[Any]]:
    market, rets = _with_opens()
    days = sorted(rets)
    calm = np.zeros(len(SYS.steps))
    strat = SurvivalWeights(SYS.classes, IDS, list(SYS.steps), rets,
                            {(d.year, d.month): calm for d in days}, SYS.max_dd,
                            SYS.max_change)  # fmt: skip
    cfg = V.owner_config(IDS, SYS.classes, window=(days[0], days[-1]), fractional=False,
                         limits=True, tariff=SYS.tariff, min_order=SYS.min_order_eur,
                         min_liquidity=SYS.min_cash, spain_cap=SYS.spain_cap,
                         class_cap=SYS.class_cap, cap_band=SYS.cap_band,
                         liquidity_floor=0.0)  # fmt: skip
    cfg = cfg.model_copy(update={"execution": execution})
    res = E.run_backtest(cfg, strat, market, pit_reader(market), COSTS, TAX, load_delisting(),
                         tracker=SinRegistro("apertura"))  # fmt: skip
    from dataclasses import replace

    db = _db()
    ctx = Context(market, pit_reader(market), IDS, COSTS, TAX, {month_key(d): calm for d in days},
                  execution=twin_exec)  # fmt: skip
    run_twin(db, "a", replace(SYS, liquidity_floor=0.0), ctx, days, cfg.initial_capital,
             cfg.monthly_contribution)  # fmt: skip
    with db.connect() as conn:
        evs = load(conn, "a", E.decision_as_of(days[-1]))
    trades = [e for e in evs if e.kind.value in ("compra", "venta")]
    twin = sorted((e.valid_from, e.instrument_id, 1 if e.kind.value == "compra" else -1, e.qty,
                   round(e.cash_eur, 6)) for e in trades)  # fmt: skip
    engine = sorted((t.day, t.iid, t.side, t.qty) for t in res.trades)
    return twin, engine


def test_twin_at_the_open_makes_exactly_the_engine_trades_at_the_open() -> None:
    """Variante D: la misma fidelidad que al cierre (mismas operaciones, día a día)."""
    twin, engine = _trades(Execution.APERTURA_SIGUIENTE, "apertura")
    assert len(engine) >= 10 and [t[:4] for t in twin] == engine
    close_twin, _ = _trades(Execution.CIERRE_SIGUIENTE, "cierre")
    # Y la apertura cuenta de verdad: los importes de las operaciones cambian.
    assert [t[4] for t in twin] != [t[4] for t in close_twin]


def test_an_unknown_execution_is_refused() -> None:
    from inversion.runtime.twin import _reference

    bar = Bar(10.0, 11.0, 1.0)
    assert (_reference(bar, "cierre"), _reference(bar, "apertura")) == (11.0, 10.0)
    assert _reference(Bar(None, 11.0, 1.0), "apertura") == 11.0  # sin apertura: el cierre
    with pytest.raises(ValueError):
        _reference(bar, "subasta")


def test_engine_run_takes_the_variant_costs_execution_and_floor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    got: dict[str, Any] = {}

    def fake(cfg: Any, strat: Any, market: Any, reader: Any, costs: Any, *a: Any, **k: Any) -> Any:
        got.update(cfg=cfg, costs=costs, variante=k["variante"])
        return None

    monkeypatch.setattr(V, "run_backtest", fake)
    costs = P.variant_costs(COSTS, P.load_variants()["B"])
    market, _ = _market()
    V.engine_run(market, pit_reader(market), IDS, Mix("x", dict.fromkeys(IDS, 0.2)),
                 SinRegistro("x"), fractional=False, limits=True, costs=costs,
                 execution=Execution.APERTURA_SIGUIENTE, liquidity_floor=0.05,
                 liquidity_ids=(IDS["mon"],))  # fmt: skip
    assert got["costs"].slippage_bp == 10
    assert got["cfg"].execution is Execution.APERTURA_SIGUIENTE
    assert (got["cfg"].liquidity_floor, got["cfg"].liquidity_ids) == (0.05, (IDS["mon"],))
    assert got["variante"].endswith("_liquidez_minima_siempre")
    V.engine_run(market, pit_reader(market), IDS, Mix("x", dict.fromkeys(IDS, 0.2)),
                 SinRegistro("x"), fractional=False)  # fmt: skip
    assert got["costs"] == load_costs() and got["cfg"].execution is Execution.CIERRE_SIGUIENTE
    assert got["cfg"].liquidity_floor == 0.0
