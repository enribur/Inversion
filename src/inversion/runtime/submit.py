"""Envío de las órdenes del plan al bróker, con los guardarraíles del 2.4 delante.

Orden de las comprobaciones (cualquiera que falle deja el lote sin enviar y alerta):
1. **Congelación** vigente (un kill switch disparado; solo el titular descongela).
2. **Hombre muerto:** el proceso diario no ha dado señal de vida en las últimas horas.
3. **Plan del día:** solo el plan con éxito decidido en la sesión anterior (el motor ejecuta en la
   sesión siguiente a decidir).
4. **Conciliación** del libro con la foto del bróker → si no cuadra, congelar.
5. **Verificador** en un proceso aparte (`python -I -m inversion.guard.verifier`) con la foto del
   BRÓKER, no la del motor: dos llaves. Si rechaza, ninguna orden sale.
6. **Envío idempotente:** se registra `enviando` antes de llamar al bróker; una orden que quedó en
   `enviando` (reinicio a mitad) se busca en el bróker por su referencia antes de reenviarla.
7. Bróker caído → `no_enviada`, alerta y reintento en la siguiente ventana. Demasiados rechazos →
   congelar.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

import sqlalchemy as sa

from inversion.backtest.engine import decision_as_of
from inversion.backtest.market import Market
from inversion.db.schema import order_submission
from inversion.guard import killswitch as K
from inversion.guard.verifier import Verdict, load_rules, verify
from inversion.portfolio.ledger import load, replay
from inversion.portfolio.orders import plan_state
from inversion.risk.system import System


class BrokerDown(ConnectionError):
    """El bróker no responde (o la sesión no está autenticada): no se envía nada."""


@dataclass(frozen=True)
class Ack:
    status: str  # enviada | rechazada
    broker_id: str | None = None
    detail: str = ""


@dataclass(frozen=True)
class BrokerSnapshot:
    positions: dict[str, float]  # símbolo → títulos
    cash: float  # EUR


class Broker(Protocol):
    def snapshot(self) -> BrokerSnapshot: ...
    def find(self, order_ref: str) -> Ack | None: ...
    def submit(self, order: Mapping[str, Any]) -> Ack: ...


@dataclass
class SubmitOutcome:
    day: date
    sent: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    blocked: str | None = None
    reasons: list[str] = field(default_factory=list)


def run_verifier(payload: dict[str, Any], separate_process: bool = True) -> Verdict:
    """El verificador en un proceso aparte (aislado: `-I`). Si falla el proceso, el lote se
    rechaza."""
    if not separate_process:
        return verify(payload, load_rules())
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-m", "inversion.guard.verifier"], input=json.dumps(payload),
            capture_output=True, text=True, timeout=60, check=False)  # fmt: skip
        out = json.loads(proc.stdout)
        return Verdict(bool(out["ok"]), list(out["send"]), list(out["skipped"]),
                       list(out["reasons"]))  # fmt: skip
    except (subprocess.SubprocessError, json.JSONDecodeError, KeyError, OSError) as err:
        return Verdict(False, [], [], [f"el verificador no respondió: {type(err).__name__}"])


def _status(conn: sa.Connection, account: str) -> dict[str, str]:
    rows = conn.execute(sa.select(order_submission.c.order_ref, order_submission.c.status).where(
        order_submission.c.account == account).order_by(order_submission.c.id)).all()  # fmt: skip
    return {ref: st for ref, st in rows}


def _record(conn: sa.Connection, account: str, ref: str, day: date, status: str,
            detail: str = "", broker_id: str | None = None,
            order: Mapping[str, Any] | None = None) -> None:  # fmt: skip
    conn.execute(order_submission.insert().values(
        account=account, order_ref=ref, day=day, status=status, detail=detail, broker_id=broker_id,
        order=dict(order) if order is not None else None))  # fmt: skip


def submit_plan(
    conn: sa.Connection,
    account: str,
    system: System,
    broker: Broker,
    market: Market,
    ids: Mapping[str, int],
    day: date,
    prev_session: date,
    now: datetime,
    cfg: K.GuardConfig,
    tax_cfg: Any,
    separate_process: bool = True,
) -> SubmitOutcome:
    out = SubmitOutcome(day)

    def block(why: str, level: str = "aviso", kind: str = "sin_envio") -> SubmitOutcome:
        out.blocked = why
        K.raise_alert(conn, account, level, kind, why, now)
        return out

    fz = K.freeze_state(conn, account)
    if fz is not None and fz[0] == K.TOTAL:
        return block(f"congelado: {fz[1]}", "urgente", "congelado")
    if why := K.dead_man(conn, account, now, cfg.dead_man_hours):
        return block(why, "urgente", "hombre_muerto")
    ps = plan_state(conn, account)
    sessions = market.sessions(date(1900, 1, 1), day)
    if ps.last is None or not ps.last["orders"] or ps.last["day"] not in sessions:
        out.blocked = "sin plan que ejecutar hoy"
        return out
    plan = ps.last
    waited = len(sessions) - 1 - sessions.index(plan["day"])  # sesiones desde el plan hasta hoy
    if not 1 <= waited <= cfg.retry_sessions:
        out.blocked = "sin plan que ejecutar hoy" if waited < 1 else "plan caducado"
        return out
    symbol = {ids[c]: s for c, s in system.instruments.items()}
    try:
        snap = broker.snapshot()
    except BrokerDown as err:
        return block(f"bróker caído: {err}; reintento en la siguiente ventana", "urgente",
                     "broker_caido")  # fmt: skip
    events = load(conn, account, decision_as_of(prev_session))  # libro al cierre de ayer
    state = replay(events, tax_cfg)
    ledger_pos = {symbol[i]: q for i, q in state.positions().items()}
    diffs = K.reconcile(ledger_pos, state.cash, snap.positions, snap.cash, cfg)
    if diffs:
        K.freeze(conn, account, "reconciliación fallida: " + "; ".join(diffs), now)
        out.blocked = "reconciliación fallida"
        out.reasons = diffs
        return out
    # Órdenes con precio límite sobre el último cierre conocido (el del plan).
    closes: dict[str, list[list[Any]]] = {}
    for c, iid in ids.items():
        info = market.info[iid]
        series = [(d, market.to_eur(b.close, info.currency, d))
                  for d, b in sorted(market.bars.get(iid, {}).items())
                  if d <= prev_session and market.valid_bar(iid, d) is not None][-6:]  # fmt: skip
        closes[system.instruments[c]] = [[str(d), p] for d, p in series]
    status = _status(conn, account)
    orders = []
    for o in plan["orders"]:
        sym = symbol[int(o["instrument_id"])]
        last = closes[sym][-1][1] if closes.get(sym) else 0.0
        limit = round(last * (1 + cfg.limit_price * int(o["side"])), 2)
        orders.append({"ref": o["order_ref"], "symbol": sym, "side": int(o["side"]),
                       "qty": float(o["qty"]), "limit_eur": limit})  # fmt: skip
    if fz is not None:  # congelado sin riesgo nuevo: solo ventas y compras de liquidez
        liquid = {s for c, s in system.instruments.items()
                  if system.limit_class[c].value == "liquidez"}  # fmt: skip
        held_back = [o for o in orders if o["side"] > 0 and o["symbol"] not in liquid]
        for o in held_back:
            if status.get(o["ref"]) is None:
                _record(conn, account, o["ref"], day, "vetada", f"congelado sin riesgo nuevo: "
                        f"{fz[1]}", None, o)  # fmt: skip
        orders = [o for o in orders if o not in held_back]
        K.raise_alert(conn, account, "urgente", "congelado_riesgo",
                      f"sin riesgo nuevo ({fz[1]}): retenidas {len(held_back)} compras",
                      now)  # fmt: skip
        if not orders:
            out.blocked = f"congelado sin riesgo nuevo: {fz[1]}"
            return out
    # Órdenes que quedaron a medias tras un reinicio: se pregunta al bróker antes de reenviar.
    for o in orders:
        if status.get(o["ref"]) == "enviando":
            found = broker.find(o["ref"])
            if found is not None:
                _record(conn, account, o["ref"], day, found.status, "recuperada del bróker tras "
                        "un reinicio", found.broker_id, o)  # fmt: skip
                status[o["ref"]] = found.status
    sent = [r for r, st in status.items() if st in ("enviada", "rechazada")]
    filled = {e.ref for e in events}  # las ejecuciones entran en el libro con la referencia
    pending = [r for r in sent if status[r] == "enviada" and r not in filled]
    # Lo que vio el motor: el plan, si se envía en la sesión siguiente; en un reintento, el libro
    # valorado con los cierres de ayer (los precios del plan ya no son los de hoy).
    if waited == 1:
        view = {"nav": float(plan["nav"]), "cash": float(plan["cash"])}
    else:
        inv = sum(q * closes[symbol[i]][-1][1] for i, q in state.positions().items())
        view = {"nav": state.cash + inv, "cash": state.cash}
    payload = {"day": str(prev_session), "emergency": any(
        float(w) < float(system.base[c]) - 1e-12 for c, w in plan["targets"].items()
        if c in system.equity),
        "plan": view,
        "account": {"cash": snap.cash, "positions": snap.positions,
                    "kinds": {s: market.info[ids[c]].kind for c, s in system.instruments.items()},
                    "closes": closes},
        "orders": orders, "sent": sent, "pending": pending}  # fmt: skip
    verdict = run_verifier(payload, separate_process)
    out.skipped = verdict.skipped
    if not verdict.ok:
        for o in orders:
            if o["ref"] not in sent:
                _record(conn, account, o["ref"], day, "vetada", "; ".join(verdict.reasons), None, o)
        out.reasons = verdict.reasons
        return block("el verificador rechaza el lote: " + "; ".join(verdict.reasons), "urgente",
                     "verificador")  # fmt: skip
    by_ref = {o["ref"]: o for o in orders}
    for ref in verdict.send:
        o = by_ref[ref]
        _record(conn, account, ref, day, "enviando", "", None, o)
        try:
            ack = broker.submit(o)
        except BrokerDown as err:
            _record(conn, account, ref, day, "no_enviada", str(err), None, o)
            return block(f"bróker caído al enviar {ref}: {err}; reintento en la siguiente ventana",
                         "urgente", "broker_caido")  # fmt: skip
        _record(conn, account, ref, day, ack.status, ack.detail, ack.broker_id, o)
        if ack.status == "enviada":
            out.sent.append(ref)
        else:
            out.reasons.append(f"{ref}: rechazada por el bróker: {ack.detail}")
    since = market.sessions(date(1900, 1, 1), day)[-cfg.rejection_window :][0]
    if why := K.rejections(conn, account, since, cfg):
        K.freeze(conn, account, why, now)
    return out


@dataclass
class PaperBroker:
    """Bróker simulado para los simulacros (y hasta que exista la cuenta paper de IBKR)."""

    positions: dict[str, float] = field(default_factory=dict)
    cash: float = 0.0
    down: bool = False
    reject: bool = False
    orders: dict[str, dict[str, Any]] = field(default_factory=dict)
    calls: int = 0

    def snapshot(self) -> BrokerSnapshot:
        if self.down:
            raise BrokerDown("sin conexión")
        return BrokerSnapshot(dict(self.positions), self.cash)

    def find(self, order_ref: str) -> Ack | None:
        if self.down:
            raise BrokerDown("sin conexión")
        o = self.orders.get(order_ref)
        return None if o is None else Ack("enviada", o["broker_id"])

    def submit(self, order: Mapping[str, Any]) -> Ack:
        if self.down:
            raise BrokerDown("sin conexión")
        self.calls += 1
        if self.reject:
            return Ack("rechazada", None, "rechazo simulado")
        if order["ref"] in self.orders:  # el bróker también rechaza referencias repetidas
            return Ack("rechazada", None, "referencia duplicada")
        bid = f"B{len(self.orders) + 1}"
        self.orders[order["ref"]] = {**order, "broker_id": bid}
        return Ack("enviada", bid)
