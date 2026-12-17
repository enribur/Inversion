"""Ciclo diario con la cuenta paper de IBKR (hito 2.5-2.6), de extremo a extremo, contra un IBKR
FALSO: un mercado que ejecuta las limitadas del día (al cierre, como aproximación del precio en
sesión) y entrega cada noche el extracto Flex.

Lo que se comprueba es la fontanería real: extracto → libro (con la hora real de llegada) →
decisión → conciliación con el extracto → verificador → envío por el adaptador → ejecución →
extracto siguiente. Durante meses, con aportaciones, el libro cuadra al céntimo con el bróker cada
día, nada se congela y repetir un momento no duplica nada. Mercado sintético
(test_orders_runtime._market); conId = instrument_id e ISIN sintéticos de `etf()`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pytest
import sqlalchemy as sa
from test_ibkr_flex import cash_tx, statement_xml, trade
from test_orders_runtime import IDS, _market
from test_shadow import TABLES

import inversion.runtime.ibkr_paper as IB
from inversion.backtest.config import load_costs, load_tax
from inversion.backtest.engine import first_session_of_month
from inversion.backtest.synthetic import pit_reader
from inversion.broker.flex import FlexArchive, parse
from inversion.broker.ibkr import load_ibkr_config
from inversion.calendar.exchanges import is_session
from inversion.db.schema import alert, guard_event, order_submission, portfolio_event, risk_decision
from inversion.guard import killswitch as K
from inversion.guard.killswitch import load_guard_config
from inversion.portfolio.ledger import load, replay
from inversion.risk.risk_engine import month_key
from inversion.risk.system import load_system
from inversion.runtime.daily import Context
from inversion.runtime.submit import SubmitOutcome

SYS = load_system()
MAD = ZoneInfo("Europe/Madrid")
SYM = {SYS.instruments[c]: iid for c, iid in IDS.items()}  # símbolo → conId (= instrument_id)
TICKS = [NS(lowEdge=0.0, increment=0.01)]
FEE = 1.25


@dataclass
class FakeExchange:
    """La cuenta paper: caja, posiciones, órdenes del día y el extracto de cada cierre."""

    market: Any
    cash: float = 0.0
    pos: dict[int, float] = field(default_factory=dict)
    placed: list[tuple[date, Any, Any]] = field(default_factory=list)
    today: date | None = None
    trades: list[str] = field(default_factory=list)
    txs: list[str] = field(default_factory=list)
    eod: dict[date, bytes] = field(default_factory=dict)
    held: set[int] = field(default_factory=set)  # permId de órdenes que IBKR mantiene vivas
    no_fill: set[date] = field(default_factory=set)  # días sin ejecuciones (mercado sin cruce)
    partial: dict[date, float] = field(default_factory=dict)  # día → fracción ejecutada (parciales)
    reject: set[date] = field(default_factory=set)  # días en que IBKR rechaza todas las órdenes
    seq: int = 0

    def open(self, day: date, deposit: float = 0.0) -> None:
        self.today, self.trades, self.txs = day, [], []
        if deposit:
            self.seq += 1
            self.cash += deposit
            self.txs.append(cash_tx(f"D{self.seq}", "Deposits/Withdrawals", deposit,
                                    day.strftime("%Y%m%d")))  # fmt: skip

    def credit(self, kind: str, amount: float) -> None:
        """Un movimiento de caja de IBKR hoy (p. ej., intereses): cambia la caja del bróker."""
        assert self.today is not None
        self.seq += 1
        self.cash += amount
        self.txs.append(cash_tx(f"X{self.seq}", kind, amount, self.today.strftime("%Y%m%d")))

    def close(self) -> None:
        day = self.today
        assert day is not None
        for d, contract, order in self.placed:
            if d != day or order.orderType != "LMT" or day in self.no_fill:
                continue
            con, qty, side = contract.conId, float(order.totalQuantity), order.action
            if day in self.partial:
                qty = float(math.floor(qty * self.partial[day]))
                if qty <= 0:
                    continue
            px = round(self.market.bars[con][day].close, 2)
            value = round(qty * px, 2)
            if side == "BUY" and px <= order.lmtPrice and self.cash >= value + FEE:
                self.cash, self.pos[con] = self.cash - value - FEE, self.pos.get(con, 0) + qty
            elif side == "SELL" and px >= order.lmtPrice and self.pos.get(con, 0) >= qty:
                self.cash, self.pos[con] = self.cash + value - FEE, self.pos[con] - qty
            else:
                continue
            self.seq += 1
            self.trades.append(
                trade(
                    order.orderRef,
                    con,
                    side,
                    qty,
                    px,
                    FEE,
                    day.strftime("%Y%m%d") + ";113500",
                    f"E{self.seq}",
                )
            )
        self.eod[day] = statement_xml(day, {c: q for c, q in self.pos.items() if q},
                                      {"EUR": round(self.cash, 2)}, self.trades, self.txs,
                                      generated=day.strftime("%Y%m%d") + ";230000")  # fmt: skip


@dataclass
class FakeIB:
    ex: FakeExchange
    disconnected: int = 0

    def isConnected(self) -> bool:
        return True

    def managedAccounts(self) -> list[str]:
        return ["DU0000001"]

    def _c(self, con: int) -> Any:
        return NS(conId=con, exchange="IBIS", currency="EUR")

    def positions(self, account: str = "") -> list[Any]:
        return [NS(contract=self._c(c), position=q) for c, q in self.ex.pos.items() if q]

    def accountValues(self, account: str = "") -> list[Any]:
        return [NS(tag="CashBalance", value=str(round(self.ex.cash, 2)), currency="EUR")]

    def qualifyContracts(self, *contracts: Any) -> list[Any]:
        c = contracts[0]
        if getattr(c, "secId", ""):  # por ISIN (el adaptador real)
            day = self.ex.today
            return [self._c(next(i for i in SYM.values()
                                 if self.ex.market.info[i].isin_on(day) == c.secId))]  # fmt: skip
        sym = next(s for s in SYM if s.rpartition(".")[0] == c.symbol)
        return [self._c(SYM[sym])]

    def reqContractDetails(self, contract: Any) -> list[Any]:
        return [NS(marketRuleIds="1", validExchanges="IBIS")]

    def reqMarketRule(self, marketRuleId: int) -> Any:
        return TICKS

    def placeOrder(self, contract: Any, order: Any) -> Any:
        assert self.ex.today is not None
        self.ex.placed.append((self.ex.today, contract, order))
        order.permId = 7000 + len(self.ex.placed)
        if self.ex.today in self.ex.reject:  # IBKR la recibe y la rechaza (tiene identificador)
            self.ex.placed.pop()
            log = [NS(message="Order rejected - reason: sintético")]
            return NS(order=order, orderStatus=NS(status="Inactive", filled=0), log=log)
        return NS(order=order, orderStatus=NS(status="PreSubmitted", filled=0), log=[])

    def cancelOrder(self, order: Any) -> Any:
        """Anula una orden del día: sale del libro de órdenes y no se ejecuta al cierre."""
        self.ex.placed = [x for x in self.ex.placed if x[2] is not order]
        return NS(order=order, orderStatus=NS(status="Cancelled", filled=0))

    def trades(self) -> list[Any]:
        """Órdenes vivas: las de hoy (una orden del día caduca al cierre, como en IBKR) y las que
        el bróker retiene (`ex.held`, p. ej., un día con su bolsa cerrada)."""
        return [NS(order=o, orderStatus=NS(status="Submitted", filled=0))
                for d, _, o in self.ex.placed
                if d == self.ex.today or o.permId in self.ex.held]  # fmt: skip

    def reqCompletedOrders(self, apiOnly: bool) -> list[Any]:
        return [NS(order=o, orderStatus=NS(status="Cancelled", filled=0))
                for d, _, o in self.ex.placed
                if d != self.ex.today and o.permId not in self.ex.held]  # fmt: skip

    def sleep(self, secs: float) -> None:
        return None

    def disconnect(self) -> None:
        self.disconnected += 1


def _db() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    for t in TABLES:
        t.create(eng)
    return eng


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    market, rets = _market()
    days = [d for d in sorted(rets) if is_session(d)][:130]
    tables = {month_key(d): np.zeros(len(SYS.steps)) for d in days}
    ctx = Context(market, pit_reader(market), IDS, load_costs(), load_tax(), tables,
                  guard=load_guard_config())  # fmt: skip
    monkeypatch.setattr(IB, "build_context", lambda engine, today, now=None: (SYS, ctx))
    real = replace(
        load_ibkr_config(),
        virtual=False,
        drill=False,
        drill_round=1,
        drill_from=None,
        scale_eur=0.0,
        scale_from=None,
    )  # aportaciones reales (Flex)
    monkeypatch.setattr(IB, "load_ibkr_config", lambda: real)
    return market, days, ctx, FlexArchive(tmp_path / "flex")


CUSHION = 1_000_000.0


@pytest.fixture
def virtual(world: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """La cuenta paper real: nace con 1.000.000 EUR ficticios y el sistema opera una subcuenta."""
    cfg = replace(
        load_ibkr_config(),
        virtual=True,
        drill=False,
        drill_round=1,
        drill_from=None,
        scale_eur=0.0,
        scale_from=None,
    )
    monkeypatch.setattr(IB, "load_ibkr_config", lambda: cfg)
    return world


def _run(db: sa.Engine, ex: FakeExchange, days: list[date], arch: FlexArchive,
         repeat: int = 1, deposits: bool = True,
         skip: frozenset[date] = frozenset(),
         credits: dict[date, tuple[str, float]] | None = None) -> list[Any]:  # fmt: skip
    ib, outs, prev = FakeIB(ex), list[Any](), None

    def fetch(day: date) -> bytes:  # IBKR entrega el extracto de la fecha pedida
        return bytes(ex.eod[day])

    for d in days:
        first = prev is None
        due = (100.0 if first else 250.0) if first_session_of_month(d, prev) else 0.0
        ex.open(d, due if deposits else 0.0)
        if credits and d in credits:
            ex.credit(*credits[d])
        if prev is not None and d not in skip:  # `skip`: ni mañana ni envío ese día
            assert prev in ex.eod
            for _ in range(repeat):
                outs.append(IB.morning(db, datetime.combine(d, time(7, 30), MAD),
                                       fetch=fetch, archive=arch))  # fmt: skip
                outs.append(IB.submit_window(db, datetime.combine(d, time(11, 0), MAD),
                                             client=ib, archive=arch))  # fmt: skip
        ex.close()
        prev = d
    return outs


def test_the_ibkr_cycle_trades_and_the_ledger_matches_the_broker_every_day(world: Any) -> None:
    market, days, ctx, arch = world
    db, ex = _db(), FakeExchange(market)
    outs = _run(db, ex, days, arch)
    with db.connect() as conn:
        frozen = conn.execute(sa.select(guard_event.c.reason).where(
            guard_event.c.kind.in_([K.TOTAL, K.RISK]))).scalars().all()  # fmt: skip
        assert not frozen, frozen
        alerts = conn.execute(sa.select(alert.c.kind, alert.c.message)).all()
        assert not alerts, alerts
        events = load(conn, IB.ACCOUNT, datetime.combine(days[-1], time(23, 59), MAD))
    buys = [e for e in events if e.kind.value == "compra"]
    assert len(buys) >= 3  # aportaciones acumuladas hasta la orden mínima, y ejecutadas
    assert all("@" in e.ref and e.note and e.note.startswith("IBKR") for e in buys)
    # El libro (solo con lo que trajo el extracto) es la cuenta del bróker al penúltimo cierre.
    state = replay([e for e in events if e.valid_from <= days[-2]], ctx.tax_cfg)
    last = parse(ex.eod[days[-2]])
    assert {p.con_id: p.qty for p in last.positions} == state.positions()
    assert round(state.cash, 2) == last.cash["EUR"]
    sub = [o for o in outs if isinstance(o, SubmitOutcome)]
    assert sum(len(o.sent) for o in sub) >= len(buys)
    assert not [o for o in sub if o.blocked == "reconciliación fallida"]


def test_repeating_each_moment_duplicates_nothing(world: Any) -> None:
    market, days, _ctx, arch = world
    once, twice = _db(), _db()
    _run(once, FakeExchange(market), days[:70], arch)
    outs = _run(twice, FakeExchange(market), days[:70], FlexArchive(arch.root.parent / "b"),
                repeat=2)  # fmt: skip
    assert any(isinstance(o, IB.Waiting) and "ya importado" in o.reason for o in outs)
    with once.connect() as a, twice.connect() as b:
        for t in (portfolio_event, risk_decision):
            n = a.execute(sa.select(sa.func.count()).select_from(t)).scalar()
            m = b.execute(sa.select(sa.func.count()).select_from(t)).scalar()
            assert n == m, t.name


def test_a_late_statement_waits_and_only_the_last_try_alerts(world: Any) -> None:
    market, days, _ctx, arch = world
    db, ex = _db(), FakeExchange(market)
    ex.open(days[0], 100.0)
    ex.close()
    ex.open(days[1])
    ex.close()
    now = datetime.combine(days[2], time(7, 30), MAD)
    stale = IB.morning(db, now, fetch=lambda _d: ex.eod[days[0]], archive=arch)  # aún el de antes
    assert isinstance(stale, IB.Waiting) and "no del" in stale.reason
    with db.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(alert)).scalar() == 0
    IB.morning(db, now, fetch=lambda _d: ex.eod[days[0]], archive=arch, last_try=True)
    with db.connect() as conn:
        assert conn.execute(sa.select(alert.c.kind)).scalars().all() == ["flex"]
        assert conn.execute(sa.select(sa.func.count()).select_from(risk_decision)).scalar() == 0


def test_without_a_statement_the_submission_abstains(world: Any) -> None:
    market, days, _ctx, arch = world
    db, ex = _db(), FakeExchange(market)
    ex.open(days[0], 100.0)
    ex.close()
    ex.open(days[1])
    out = IB.submit_window(db, datetime.combine(days[1], time(11, 0), MAD), client=FakeIB(ex),
                           archive=arch)  # fmt: skip
    assert isinstance(out, SubmitOutcome) and not out.sent


def test_a_foreign_trade_in_the_statement_freezes_nothing_but_is_not_booked(world: Any) -> None:
    market, days, _ctx, arch = world
    db, ex = _db(), FakeExchange(market)
    ex.open(days[0], 100.0)
    ex.trades.append(trade("manual", 1, "BUY", 1, 10.0, 1.0, "20270104;113500", "X1"))
    ex.close()
    out = IB.morning(db, datetime.combine(days[1], time(7, 30), MAD),
                     fetch=lambda _d: ex.eod[days[0]], archive=arch)  # fmt: skip
    assert isinstance(out, IB.Waiting) and "revisión manual" in out.reason
    with db.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(portfolio_event)).scalar() == 0
        assert conn.execute(sa.select(alert.c.kind)).scalars().all() == ["flex"]


def test_the_virtual_subaccount_trades_and_reconciles_inside_a_big_paper_account(
        virtual: Any) -> None:  # fmt: skip
    """La cuenta paper nace con 1.000.000 EUR: el sistema opera 100 € + 250 €/mes (flujos
    virtuales del libro) y concilia restando el colchón; nada se congela."""
    market, days, ctx, arch = virtual
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    outs = _run(db, ex, days, arch, deposits=False)
    with db.connect() as conn:
        frozen = conn.execute(sa.select(guard_event.c.reason).where(
            guard_event.c.kind.in_([K.TOTAL, K.RISK]))).scalars().all()  # fmt: skip
        assert not frozen, frozen
        assert not conn.execute(sa.select(alert.c.kind, alert.c.message)).all()
        events = load(conn, IB.ACCOUNT, datetime.combine(days[-1], time(23, 59), MAD))
    assert len([e for e in events if e.kind.value == "compra"]) >= 3
    flows = [e for e in events if IB.is_virtual(e)]
    assert flows and flows[0].cash_eur == 100.0 and all(e.cash_eur == 250.0 for e in flows[1:])
    state = replay([e for e in events if e.valid_from <= days[-2]], ctx.tax_cfg)
    last = parse(ex.eod[days[-2]])
    assert {p.con_id: p.qty for p in last.positions} == state.positions()
    offset = IB.virtual_offset(events, CUSHION)(days[-2])
    assert round(last.cash["EUR"] - offset, 2) == round(state.cash, 2)
    sub = [o for o in outs if isinstance(o, SubmitOutcome)]
    assert not [o for o in sub if o.blocked == "reconciliación fallida"]
    assert sum(len(o.sent) for o in sub) >= 3


def test_a_gap_beyond_the_tolerance_in_the_virtual_subaccount_freezes(virtual: Any) -> None:
    """Una desviación mayor que la tolerancia (config/operacion.yaml) congela: ya en la mañana,
    con el extracto (2026-12-17), y el envío de las 11:00 no sale."""
    market, days, _ctx, arch = virtual
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    _run(db, ex, days[:40], arch, deposits=False)
    ex.cash -= 1.01  # el bróker se desvía del libro + colchón más que la tolerancia
    ex.open(days[40])
    ex.close()
    IB.morning(db, datetime.combine(days[41], time(7, 30), MAD),
               fetch=lambda d: bytes(ex.eod[d]), archive=arch)  # fmt: skip
    out = IB.submit_window(db, datetime.combine(days[41], time(11, 0), MAD), client=FakeIB(ex),
                           archive=arch)  # fmt: skip
    assert isinstance(out, SubmitOutcome) and out.blocked is not None
    assert out.blocked.startswith("congelado: reconciliación fallida") and not out.sent


def test_a_gap_is_caught_each_morning_even_without_orders(virtual: Any) -> None:
    """La conciliación del envío solo corre con órdenes; con 100 € no las habrá en meses. La de
    la mañana, con el extracto, congela el mismo día haya plan o no, y una sola vez aunque el
    descuadre siga (2026-12-17)."""
    market, days, _ctx, arch = virtual
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    _run(db, ex, days[:40], arch, deposits=False)
    with db.connect() as conn:
        assert K.frozen(conn, IB.ACCOUNT) is None  # 40 mañanas cuadradas al céntimo
    ex.cash -= 0.02  # dos céntimos fuera del libro + colchón (tolerancia 0,01)
    for i in (40, 41):
        ex.open(days[i])
        ex.close()
        IB.morning(db, datetime.combine(days[i + 1], time(7, 30), MAD),
                   fetch=lambda d: bytes(ex.eod[d]), archive=arch)  # fmt: skip
    with db.connect() as conn:
        reason = K.frozen(conn, IB.ACCOUNT)
        freezes = conn.execute(sa.select(guard_event.c.reason).where(
            guard_event.c.kind == K.TOTAL)).scalars().all()  # fmt: skip
    assert reason is not None and "caja" in reason and f"extracto del {days[40]}" in reason
    assert len(freezes) == 1


def test_a_real_deposit_in_the_virtual_subaccount_is_not_booked(virtual: Any) -> None:
    """Un ingreso en el extracto (p. ej., el saldo ficticio inicial) es del colchón: no se apunta
    (el sistema lo invertiría), se avisa una vez y el resto del día sigue (antes bloqueaba el
    extracto entero)."""
    market, days, _ctx, arch = virtual
    db, ex = _db(), FakeExchange(market, cash=0.0)
    ex.open(days[0], CUSHION)
    ex.close()
    for minute in (30, 59):  # dos intentos de la mañana: una sola alerta
        IB.morning(db, datetime.combine(days[1], time(7, minute), MAD),
                   fetch=lambda _d: ex.eod[days[0]], archive=arch)  # fmt: skip
    with db.connect() as conn:
        refs = conn.execute(sa.select(portfolio_event.c.ref)).scalars().all()
        alerts = conn.execute(sa.select(alert.c.kind, alert.c.message)).all()
    assert not [r for r in refs if r.startswith("ibkr-tx-")]
    assert [k for k, _ in alerts] == ["flex"] and "colchón" in alerts[0][1]


def test_interest_on_the_paper_cushion_is_the_cushions_and_reconciles(virtual: Any) -> None:
    """IBKR abona intereses sobre el saldo ficticio: no son del sistema (no entran en el libro)
    y se suman al desfase del colchón, así que la conciliación sigue cuadrando al céntimo y no
    hay alerta (revisión independiente 2026-12-16, 3)."""
    market, days, _ctx, arch = virtual
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    credit = {days[25]: ("Broker Interest Received", 1234.56)}
    outs = _run(db, ex, days[:32], arch, deposits=False, credits=credit)
    with db.connect() as conn:
        frozen = conn.execute(sa.select(guard_event.c.reason).where(
            guard_event.c.kind.in_([K.TOTAL, K.RISK]))).scalars().all()  # fmt: skip
        kinds = conn.execute(sa.select(alert.c.kind)).scalars().all()
        events = load(conn, IB.ACCOUNT, datetime.combine(days[31], time(23, 0), MAD))
    assert not frozen, (frozen, outs)
    assert "flex" not in kinds
    assert not [e for e in events if e.cash_eur == 1234.56]
    offset = IB.measured_offset(events, arch, IB.load_ibkr_config())
    state = replay([e for e in events if e.valid_from <= days[30]], _ctx.tax_cfg)
    broker = parse(ex.eod[days[30]]).cash["EUR"]
    assert round(broker - offset(days[30]), 2) == round(state.cash, 2)


def test_a_missed_morning_is_caught_up_and_its_fills_reach_the_book(virtual: Any) -> None:
    """Una mañana que no corre (o un extracto que IBKR entrega con otra fecha) justo después de
    una sesión con ejecuciones: al día siguiente el extracto de esa sesión se pide por su fecha y
    entra en el libro antes de decidir. Antes no se importaba nunca y la conciliación congelaba
    (revisión independiente 2026-12-16, 2)."""
    market, days, _ctx, arch = virtual
    ref_db, ref_ex = _db(), FakeExchange(market, cash=CUSHION)
    _run(ref_db, ref_ex, days, arch, deposits=False)
    k = next(i for i in range(5, len(days) - 4) if parse(ref_ex.eod[days[i]]).fills)
    arch2 = FlexArchive(arch.root.parent / "otra")
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    outs = _run(db, ex, days[: k + 4], arch2, deposits=False, skip=frozenset({days[k + 1]}))
    with db.connect() as conn:
        frozen = conn.execute(sa.select(guard_event.c.reason).where(
            guard_event.c.kind.in_([K.TOTAL, K.RISK]))).scalars().all()  # fmt: skip
        events = load(conn, IB.ACCOUNT, datetime.combine(days[k + 3], time(23, 0), MAD))
    assert not frozen, (frozen, outs)
    booked = {e.ref for e in events if e.valid_from == days[k]}
    assert {f.order_ref for f in parse(ex.eod[days[k]]).fills} <= booked
    sub = [o for o in outs if isinstance(o, SubmitOutcome)]
    assert not [o for o in sub if o.blocked == "reconciliación fallida"]


def test_a_long_outage_is_caught_up_and_the_subaccount_decides_again(virtual: Any) -> None:
    """Más de 3 sesiones sin la mañana (IB Gateway caído una semana, la pausa del repaso): los
    días se recuperan por tandas de 3 descargas y la subcuenta vuelve a decidir. Antes el tope
    era de días: se recuperaban siempre los mismos 3 y la subcuenta no volvía (2026-12-17)."""
    market, days, _ctx, arch = virtual
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    gap = frozenset(days[10:18])  # 8 sesiones sin mañana ni envío
    outs = _run(db, ex, days[:26], arch, deposits=False, skip=gap)
    waits = [str(o) for o in outs if "sigue en el próximo intento" in str(o)]
    assert waits  # hubo tandas: el tope de descargas se respetó
    with db.connect() as conn:
        last = conn.execute(sa.select(sa.func.max(risk_decision.c.day)).where(
            risk_decision.c.account == IB.ACCOUNT)).scalar()  # fmt: skip
        frozen = conn.execute(sa.select(guard_event.c.reason).where(
            guard_event.c.kind.in_([K.TOTAL, K.RISK]))).scalars().all()  # fmt: skip
    assert not frozen, frozen
    assert last == days[24]  # vuelve a decidir cada día tras recuperar


def test_the_phase4_scale_enters_once_and_the_subaccount_trades_and_reconciles(
    virtual: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fase 4 (D2): una aportación virtual única lleva la subcuenta a su escala en la fecha fijada;
    no se repite, entra en el desfase (la conciliación cuadra) y con ella el sistema opera."""
    market, days, _ctx, arch = virtual
    start = days[15]
    cfg = replace(IB.load_ibkr_config(), scale_eur=4900.0, scale_from=start)
    monkeypatch.setattr(IB, "load_ibkr_config", lambda: cfg)
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    _run(db, ex, days[:40], arch, deposits=False, repeat=2)  # cada mañana dos veces: sin duplicar
    with db.connect() as conn:
        events = load(conn, IB.ACCOUNT, datetime.combine(days[39], time(23, 0), MAD))
        frozen = conn.execute(sa.select(guard_event.c.reason).where(
            guard_event.c.kind.in_([K.TOTAL, K.RISK]))).scalars().all()  # fmt: skip
    scale = [e for e in events if e.ref.startswith(IB.SCALE_REF)]
    assert len(scale) == 1 and scale[0].cash_eur == 4900.0
    assert scale[0].valid_from >= start and IB.is_virtual(scale[0])
    assert not frozen, frozen
    assert any(d >= start for d, _c, _o in ex.placed)  # con la escala, el sistema opera
    assert not any(d < start for d, _c, _o in ex.placed)  # con 100 €, no


def _scaled(virtual: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    market, days, _ctx, arch = virtual
    cfg = replace(IB.load_ibkr_config(), scale_eur=4900.0, scale_from=days[3])
    monkeypatch.setattr(IB, "load_ibkr_config", lambda: cfg)
    ref = FakeExchange(market, cash=CUSHION)
    _run(_db(), ref, days[:40], FlexArchive(arch.root.parent / "ref"), deposits=False)
    first = min(d for d, _c, _o in ref.placed)  # primer día con órdenes del sistema
    return market, days, arch, first


def _booked(db: sa.Engine, day: date) -> dict[str, float]:
    from inversion.runtime.submit import filled_qty

    with db.connect() as conn:
        return filled_qty(load(conn, IB.ACCOUNT, datetime.combine(day, time(23, 0), MAD)))


def test_a_partial_fill_sends_only_the_rest_and_ends_complete(
    virtual: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Condición 2 de la Fase 2: una parcial ya no cuenta como orden completa. El resto se reenvía
    en la sesión siguiente con los títulos que faltan; al final se ejecuta lo que quiso el plan."""
    market, days, arch, first = _scaled(virtual, monkeypatch)
    db, ex = _db(), FakeExchange(market, cash=CUSHION, partial={first: 0.5})
    _run(db, ex, days[:40], arch, deposits=False)
    day1 = [(c.conId, float(o.totalQuantity), o.orderRef) for d, c, o in ex.placed if d == first]
    nxt = min(d for d, _c, _o in ex.placed if d > first)
    day2 = {o.orderRef.split("@")[0]: float(o.totalQuantity)
            for d, _c, o in ex.placed if d == nxt}  # fmt: skip
    big = [(q, r.split("@")[0]) for _c, q, r in day1 if q >= 2]
    assert big, day1
    for q, r in big:  # cada orden con al menos 2 títulos se reenvía con lo que falta
        assert day2.get(r) == q - math.floor(q * 0.5), (r, day2)
    booked = _booked(db, days[39])
    for q, r in big:
        assert booked[r] == q  # completa, sin reenvío de más
    with db.connect() as conn:
        frozen = conn.execute(sa.select(guard_event.c.reason).where(
            guard_event.c.kind.in_([K.TOTAL, K.RISK]))).scalars().all()  # fmt: skip
    assert not frozen, frozen


def test_an_order_rejected_by_ibkr_is_retried_in_its_window(
    virtual: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Condición 2 de la Fase 2: un rechazo de IBKR se reintenta en la sesión siguiente de la
    ventana (el motor retiene sus órdenes); el lote acaba ejecutado."""
    market, days, arch, first = _scaled(virtual, monkeypatch)
    db, ex = _db(), FakeExchange(market, cash=CUSHION, reject={first})
    _run(db, ex, days[:40], arch, deposits=False)
    assert not [o for d, _c, o in ex.placed if d == first]  # todas rechazadas ese día
    with db.connect() as conn:
        rejected = set(conn.execute(sa.select(order_submission.c.order_ref).where(
            order_submission.c.status == "rechazada")).scalars().all())  # fmt: skip
    assert rejected
    booked = _booked(db, days[39])
    assert rejected <= set(booked)  # reintentadas y ejecutadas después


def test_the_statement_is_requested_for_the_exact_session() -> None:
    """Con fecha, la petición a Flex lleva fd = td = esa sesión (sustituyen al «último día
    hábil» de la consulta, que puede ser otro día)."""
    seen: list[str] = []
    xml = statement_xml(date(2027, 1, 18))

    def http(url: str) -> bytes:
        seen.append(url)
        if "SendRequest" in url:
            return (b"<FlexStatementResponse><Status>Success</Status>"
                    b"<ReferenceCode>1</ReferenceCode><Url>https://ndcdyn.interactivebrokers.com/x/GetStatement</Url>"
                    b"</FlexStatementResponse>")  # fmt: skip
        return xml

    from inversion.broker import flex as F

    F.fetch("tok", "q", http=http, day=date(2027, 1, 18))
    assert "fd=20270118" in seen[0] and "td=20270118" in seen[0]
    assert "fd=" not in seen[1]


def test_a_caught_up_first_session_of_the_month_still_books_the_contribution(
        virtual: Any) -> None:  # fmt: skip
    """Si el día recuperado era la primera sesión del mes, la aportación virtual de ese mes se
    apunta igual (segunda revisión independiente 2026-12-16, 9)."""
    market, days, _ctx, arch = virtual
    m = next(i for i in range(2, len(days) - 3) if days[i].month != days[i - 1].month)
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    _run(db, ex, days[: m + 3], arch, deposits=False, skip=frozenset({days[m + 1]}))
    with db.connect() as conn:
        refs = conn.execute(sa.select(portfolio_event.c.ref)).scalars().all()
    assert f"aportacion-{days[m]}" in refs


def test_a_submit_that_cannot_reconcile_raises_an_urgent_alert(virtual: Any) -> None:
    """Sin el extracto del primer día de la subcuenta no hay colchón ni conciliación: no sale
    nada y, ahora, con alerta urgente (antes solo quedaba en el registro)."""
    market, days, _ctx, arch = virtual
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    _run(db, ex, days[:6], arch, deposits=False)
    for p in arch.root.glob(f"{days[0]}*.xml"):
        p.unlink()
    out = IB.submit_window(db, datetime.combine(days[6], time(11, 0), MAD), client=FakeIB(ex),
                           archive=arch)  # fmt: skip
    assert isinstance(out, IB.Waiting)
    with db.connect() as conn:
        kinds = conn.execute(sa.select(alert.c.kind)).scalars().all()
    assert "envio_bloqueado" in kinds


def _placed_on(ex: FakeExchange, day: date) -> list[str]:
    return [o.orderRef.split("@")[0] for d, _, o in ex.placed if d == day]


def test_an_order_the_broker_still_holds_is_not_sent_again(world: Any) -> None:
    """Una orden del día que IBKR sigue teniendo viva al día siguiente (p. ej., retenida por una
    bolsa cerrada) no se reenvía: se pregunta antes y se avisa. Antes se daba por caducada y se
    mandaba otra: dos órdenes vivas (revisión independiente 2026-12-16, 1)."""
    market, days, _ctx, arch = world
    ref_ex = FakeExchange(market)
    _run(_db(), ref_ex, days[:60], FlexArchive(arch.root.parent / "ref"))
    k = next(i for i in range(2, 58) if _placed_on(ref_ex, days[i]))
    again = set(_placed_on(ref_ex, days[k]))

    def run(held: bool) -> tuple[FakeExchange, sa.Engine]:
        db, ex = _db(), FakeExchange(market, no_fill={days[k]})  # el día k no se ejecuta nada
        _run(db, ex, days[: k + 1], FlexArchive(arch.root.parent / f"h{held}"))
        if held:  # IBKR las mantiene vivas pasado su día
            ex.held |= {o.permId for d, _, o in ex.placed if d == days[k]}
        _run(db, ex, days[k : k + 2], FlexArchive(arch.root.parent / f"h{held}"))
        return ex, db

    plain, _ = run(held=False)
    assert again & set(_placed_on(plain, days[k + 1]))  # sin retener: se reenvían (caducaron)
    ex, db = run(held=True)
    assert not again & set(_placed_on(ex, days[k + 1]))
    with db.connect() as conn:
        assert "orden_viva" in conn.execute(sa.select(alert.c.kind)).scalars().all()


def test_orders_wait_while_their_exchange_is_closed(
        world: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """Con Xetra cerrada y Madrid abierta (24 y 31 de diciembre), las órdenes de Xetra no salen
    ese día y salen en la sesión siguiente de su ventana."""
    import inversion.runtime.submit as S
    from inversion.calendar.exchanges import exchange_sessions as real

    market, days, _ctx, arch = world
    ref_ex = FakeExchange(market)
    _run(_db(), ref_ex, days[:60], FlexArchive(arch.root.parent / "ref"))
    xetra = {s for s, i in SYM.items() if market.info[i].exchange == "XETRA"}
    k = next(i for i in range(2, 58)
             if any(c.conId in {SYM[s] for s in xetra} for d, c, _ in ref_ex.placed
                    if d == days[i]))  # fmt: skip
    shut = days[k]
    monkeypatch.setattr(
        S,
        "exchange_sessions",
        lambda ex, a, b: [d for d in real(ex, a, b) if not (ex == "XETRA" and d == shut)],
    )
    db, ex = _db(), FakeExchange(market)
    outs = _run(db, ex, days[: k + 2], arch)
    placed_shut = [c.conId for d, c, _ in ex.placed if d == shut]
    assert not {SYM[s] for s in xetra} & set(placed_shut)
    assert any(isinstance(o, SubmitOutcome) and o.closed for o in outs)
    assert any(c.conId in {SYM[s] for s in xetra} for d, c, _ in ex.placed if d == days[k + 1])
