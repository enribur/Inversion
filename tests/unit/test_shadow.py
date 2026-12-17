"""Cuenta sombra del 2.6: el ciclo de producción (mañana: cierre y decisión; media mañana: envío),
con la base reiniciada en cada momento, hace las mismas operaciones que el gemelo validado por el
circuito real. Mercado sintético (test_orders_runtime._market)."""

from __future__ import annotations

from datetime import UTC, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pytest
import sqlalchemy as sa
from test_orders_runtime import IDS, _market

import inversion.runtime.shadow as SH
from inversion.backtest.config import load_costs, load_tax
from inversion.backtest.engine import decision_as_of
from inversion.backtest.synthetic import pit_reader
from inversion.calendar.exchanges import is_session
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
from inversion.guard.killswitch import load_guard_config
from inversion.portfolio.ledger import load
from inversion.risk.risk_engine import month_key
from inversion.risk.system import load_system
from inversion.runtime.daily import Context
from inversion.runtime.twin import run_twin

SYS = load_system()
MAD = ZoneInfo("Europe/Madrid")
TABLES = (instrument, portfolio_event, risk_decision, order_plan, order_submission, guard_event,
          alert, decision_input, quality_issue)  # fmt: skip


def _db() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    for t in TABLES:
        t.create(eng)
    return eng


def _trades(db: sa.Engine, account: str, until: Any) -> list[tuple[Any, ...]]:
    with db.connect() as conn:
        evs = load(conn, account, decision_as_of(until))
    return sorted((e.valid_from, e.instrument_id, e.kind.value, e.qty) for e in evs
                  if e.kind.value in ("compra", "venta"))  # fmt: skip


@pytest.fixture
def setup(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, list[Any], Context]:
    market, rets = _market()
    days = [d for d in sorted(rets) if is_session(d)][:170]  # ≥ 5 operaciones también con 3,75 €
    tables = {month_key(d): np.zeros(len(SYS.steps)) for d in days}
    ctx = Context(market, pit_reader(market), IDS, load_costs(), load_tax(), tables,
                  guard=load_guard_config())  # fmt: skip
    monkeypatch.setattr(SH, "build_context", lambda engine, today, now=None: (SYS, ctx))
    return market, days, ctx


def test_the_shadow_cycle_makes_the_same_trades_as_the_validated_twin(setup: Any) -> None:
    _, days, ctx = setup
    shadow = _db()
    outs = []
    for d in days[1:]:  # la primera mañana cierra days[0]
        outs.append(SH.morning(shadow, datetime.combine(d, time(7, 30), MAD)))
        SH.submit_window(shadow, datetime.combine(d, time(11, 0), MAD))
    twin = _db()
    run_twin(twin, "sombra", SYS, ctx, days[:-1], SH.INITIAL, SH.MONTHLY, via_broker=ctx.guard)
    a, b = _trades(shadow, "sombra", days[-2]), _trades(twin, "sombra", days[-2])
    assert len(b) >= 5 and a == b
    assert not [o for o in outs if isinstance(o, SH.Skipped)]


def test_repeating_a_moment_duplicates_nothing(setup: Any) -> None:
    _, days, _ctx = setup
    db = _db()
    for d in days[1:60]:
        for _ in range(2):
            SH.morning(db, datetime.combine(d, time(7, 30), MAD))
            SH.submit_window(db, datetime.combine(d, time(11, 0), MAD))
    once = _db()
    for d in days[1:60]:
        SH.morning(once, datetime.combine(d, time(7, 30), MAD))
        SH.submit_window(once, datetime.combine(d, time(11, 0), MAD))
    assert _trades(db, "sombra", days[59]) == _trades(once, "sombra", days[59])
    with db.connect() as conn, once.connect() as c2:
        n = conn.execute(sa.select(sa.func.count()).select_from(portfolio_event)).scalar()
        m = c2.execute(sa.select(sa.func.count()).select_from(portfolio_event)).scalar()
    assert n == m


def test_no_session_no_work(setup: Any) -> None:
    db = _db()
    sat = datetime(2027, 3, 6, 7, 30, tzinfo=UTC)
    assert isinstance(SH.morning(db, sat), SH.Skipped)
    assert isinstance(SH.submit_window(db, sat), SH.Skipped)
