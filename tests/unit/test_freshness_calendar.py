"""Frescura de los precios con el calendario publicado de cada bolsa (auditoría 2026-12-08, D2).

Antes, el calendario salía de los días con precio: en el backtest incluía barras futuras, así que
un hueco de datos pasaba por festivo (decidía) y en producción, sin barras futuras, un festivo local
parecía un calendario desactualizado (se abstenía). Ahora backtest y producción ven el mismo
calendario y deciden lo mismo.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest
import sqlalchemy as sa
from test_orders_runtime import IDS, _market

from inversion.backtest.config import load_costs, load_tax
from inversion.backtest.market import Market
from inversion.backtest.synthetic import pit_reader
from inversion.calendar.exchanges import exchange_sessions
from inversion.db.schema import instrument, order_plan, portfolio_event, risk_decision
from inversion.risk.risk_engine import month_key
from inversion.risk.system import load_system
from inversion.runtime.daily import Context, run_day

SYS = load_system()


def test_exchange_calendars() -> None:
    xetra = exchange_sessions("XETRA", date(2027, 12, 20), date(2028, 1, 5))
    mc = exchange_sessions("MC", date(2027, 12, 20), date(2028, 1, 5))
    assert date(2027, 12, 24) in mc and date(2027, 12, 31) in mc
    assert date(2027, 12, 24) not in xetra and date(2027, 12, 31) not in xetra
    assert date(2027, 12, 27) in xetra and date(2028, 1, 3) in xetra  # 25-26 y 1 de enero, TARGET
    with pytest.raises(ValueError, match="sin calendario"):
        exchange_sessions("NYSE", date(2027, 1, 4), date(2027, 1, 8))


def _decide(market: Market, day: date) -> str | None:
    eng = sa.create_engine("sqlite://")
    for t in (instrument, portfolio_event, risk_decision, order_plan):
        t.create(eng)
    calm = np.zeros(len(SYS.steps))
    ctx = Context(market, pit_reader(market), IDS, load_costs(), load_tax(),
                  {month_key(day): calm})  # fmt: skip
    with eng.begin() as conn:
        return run_day(conn, "t", SYS, ctx, day).decision.abstain


def _without(market: Market, drop: dict[int, set[date]], upto: date | None = None) -> Market:
    """Mercado sin las barras de `drop` y, con `upto`, sin nada posterior (como en producción)."""
    bars = {i: {d: b for d, b in bs.items()
                if d not in drop.get(i, set()) and (upto is None or d <= upto)}
            for i, bs in market.bars.items()}  # fmt: skip
    return Market(info=market.info, bars=bars)


def test_a_local_holiday_is_fresh_in_the_backtest_and_in_production() -> None:
    """24-12: XETRA cierra y Madrid abre. Con el último precio de XETRA del 23, nadie se abstiene,
    tenga el mercado barras futuras (backtest) o no (producción)."""
    full, _ = _market()
    day = date(2027, 12, 24)
    xetra = {i for c, i in IDS.items() if c != "es"}
    holiday = {i: {day, date(2027, 12, 31)} for i in xetra}
    backtest = _without(full, holiday)
    production = _without(full, holiday, upto=day)
    assert _decide(backtest, day) is None
    assert _decide(production, day) is None


def test_a_data_gap_is_stale_in_the_backtest_as_in_production() -> None:
    """Un día de sesión sin precio de la RV: el backtest ya no lo hace pasar por festivo gracias a
    las barras futuras; se abstiene, como haría producción."""
    full, _ = _market()
    day = date(2027, 11, 10)
    gap = {IDS["rv"]: {day}}
    backtest, production = _without(full, gap), _without(full, gap, upto=day)
    a, b = _decide(backtest, day), _decide(production, day)
    assert a is not None and "precio antiguo" in a and "rv" in a
    assert a == b
