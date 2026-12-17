"""Envío de las órdenes del plan al bróker, con los guardarraíles del 2.4 delante.

Orden de las comprobaciones (cualquiera que falle deja el lote sin enviar y alerta):
1. **Congelación** vigente (un kill switch disparado; solo el titular descongela).
2. **Hombre muerto:** el proceso diario no ha dado señal de vida en las últimas horas.
3. **Plan del día:** solo el plan con éxito decidido en la sesión anterior (el motor ejecuta en la
   sesión siguiente a decidir).
4. **Conciliación** con la MISMA hora de corte en los dos lados: el libro al cierre de la sesión
   anterior frente al extracto del bróker a ese cierre (Flex). Una aportación o un cargo llegados
   después del corte no descuadran (la foto actual solo puede tener más caja). Si no cuadra,
   congelar.
5. **Verificador** en un proceso aparte (`python -I -m inversion.guard.verifier`) con la foto del
   BRÓKER, no la del motor: dos llaves. Si rechaza, ninguna orden sale.
6. **Títulos al precio límite:** el bróker comprueba la caja con el límite (cierre + 1 %), no con
   el cierre; cada compra se recorta a lo que cabe con la caja disponible (menos el IRPF reservado),
   como el motor recorta a lo que cabe al ejecutar. Un recorte queda en `adjusted`.
7. **Envío idempotente** (auditoría 2026-12-04, C2-C3): cada cambio de estado se hace duradero
   (`durable`, un commit) antes y después de llamar al bróker. Una orden en `enviando` (reinicio o
   fallo a mitad, timeout incluido) o `no_enviada` se busca en el bróker por su referencia antes de
   reenviarla: IBKR no exige referencias únicas, así que un reenvío a ciegas duplicaría la orden.
8. Bróker caído o fallo al enviar → la orden queda en `enviando`, alerta y reintento en la
   siguiente ventana (tras preguntar al bróker). Demasiados rechazos → congelar.
9. **Calendario publicado** (C1): las sesiones de espera y el plazo GTD se cuentan con el calendario
   de las bolsas, no con los días que ya tienen precio (por la mañana aún no hay barra de hoy).
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import partial
from typing import Any, Protocol

import sqlalchemy as sa

from inversion.backtest.engine import decision_as_of
from inversion.backtest.market import Market
from inversion.calendar.exchanges import (
    exchange_sessions,
    nth_session_after,
    sessions_between,
    sessions_since,
)
from inversion.db.schema import order_submission, risk_decision
from inversion.guard import killswitch as K
from inversion.guard.verifier import Verdict, cost_of, load_rules, verify
from inversion.portfolio.ledger import Event, Kind, load, order_ref_of, replay
from inversion.portfolio.orders import plan_state, tax_reserve
from inversion.risk.system import System


class BrokerDown(ConnectionError):
    """El bróker no responde (o la sesión no está autenticada): no se envía nada."""


@dataclass(frozen=True)
class Ack:
    status: str  # enviada | rechazada | anulada (simulacro de repaso)
    broker_id: str | None = None
    detail: str = ""
    live: bool | None = None  # `find`: la orden sigue viva en el bróker (None: no se sabe)


@dataclass(frozen=True)
class BrokerSnapshot:
    positions: dict[str, float]  # símbolo → títulos
    cash: float  # EUR


class Broker(Protocol):
    def snapshot(self) -> BrokerSnapshot: ...
    def statement(self, day: date) -> BrokerSnapshot: ...  # extracto al cierre de `day` (Flex)
    def find(self, order_ref: str) -> Ack | None: ...
    def submit(self, order: Mapping[str, Any]) -> Ack: ...


@dataclass
class SubmitOutcome:
    day: date
    sent: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    blocked: str | None = None
    reasons: list[str] = field(default_factory=list)
    adjusted: dict[str, tuple[float, float]] = field(default_factory=dict)  # ref → (plan, enviada)
    deferred: list[str] = field(default_factory=list)  # compras que esperan a sus ventas (I2)
    closed: list[str] = field(default_factory=list)  # su bolsa no abre hoy: esperan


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
            order: Mapping[str, Any] | None = None,
            at: datetime | None = None) -> None:  # fmt: skip
    """`at`: el reloj del envío (el mismo que el de las congelaciones; si no, la hora de la
    base)."""
    values: dict[str, Any] = {"recorded_at": at} if at is not None else {}
    conn.execute(order_submission.insert().values(
        account=account, order_ref=ref, day=day, status=status, detail=detail, broker_id=broker_id,
        order=dict(order) if order is not None else None, **values))  # fmt: skip


def _first_qty(conn: sa.Connection, account: str, ref: str) -> float | None:
    """Títulos de la PRIMERA vez que se registró la orden (tras el recorte al límite): lo que se
    quiso ejecutar. Los reenvíos de un resto parcial se registran con menos títulos."""
    row = conn.execute(sa.select(order_submission.c.order).where(
        order_submission.c.account == account, order_submission.c.order_ref == ref,
        order_submission.c.order.is_not(None)).order_by(order_submission.c.id)
        .limit(1)).scalar()  # fmt: skip
    return float(dict(row)["qty"]) if row and "qty" in dict(row) else None


def _last_broker_id(conn: sa.Connection, account: str, ref: str) -> str | None:
    return conn.execute(sa.select(order_submission.c.broker_id).where(
        order_submission.c.account == account, order_submission.c.order_ref == ref)
        .order_by(order_submission.c.id.desc()).limit(1)).scalar()  # fmt: skip


def filled_qty(events: list[Event]) -> dict[str, float]:
    """Títulos ejecutados por orden del sistema (suma de sus ejecuciones, de todos los días)."""
    done: dict[str, float] = {}
    for e in events:
        if e.kind in (Kind.COMPRA, Kind.VENTA) and e.qty:
            r = order_ref_of(e.ref)
            done[r] = done.get(r, 0.0) + float(e.qty)
    return done


def _recorded(conn: sa.Connection, account: str, ref: str) -> dict[str, Any] | None:
    row = conn.execute(sa.select(order_submission.c.order).where(
        order_submission.c.account == account, order_submission.c.order_ref == ref,
        order_submission.c.order.is_not(None)).order_by(order_submission.c.id.desc())
        .limit(1)).scalar()  # fmt: skip
    return dict(row) if row else None


def _size_to_limit(orders: list[dict[str, Any]], status: Mapping[str, str], sent: list[str],
                   pending: list[str], conn: sa.Connection, account: str, broker_cash: float,
                   state: Any, events: list[Any], day: date, tax_cfg: Any,
                   out: SubmitOutcome, today: date | None = None,
                   good_till: date | None = None) -> None:  # fmt: skip
    """Recorta cada compra a los títulos que caben al precio límite. Caja: la menor entre la del
    bróker y la del libro (una aportación posterior al corte no se invierte hasta el plan
    siguiente, como en el motor), menos el IRPF reservado y menos las compras ya enviadas y aún sin
    ejecutar. El producto de las ventas NO cuenta hasta que se ejecutan (auditoría 2026-12-04, I2:
    una venta limitada puede no ejecutarse y la compra sí, con descubierto): una compra que no cabe
    sin él espera (`deferred`) mientras haya ventas del plan sin ejecutar y quede plazo; en la
    última sesión se envía con lo que quepa. Una orden ya registrada conserva los títulos con que
    se envió (la referencia es la misma); una vetada se recalcula."""
    rules = load_rules()
    for o in orders:
        # Solo las que salieron (o pudieron salir) al bróker conservan sus títulos; una vetada se
        # recalcula con el precio de hoy.
        if status.get(o["ref"]) in ("enviando", "enviada", "rechazada") and (
            rec := _recorded(conn, account, o["ref"])
        ):
            o["qty"] = float(rec["qty"])  # lo que se envió hoy: títulos, límite y plazo
            o["limit_eur"] = float(rec["limit_eur"])
            o["good_till"] = str(rec.get("good_till", o["good_till"]))
            o["broker_ref"] = str(rec.get("broker_ref", o.get("broker_ref", o["ref"])))
    keep = tax_reserve(state, events, day, tax_cfg)
    avail = min(broker_cash, state.cash) - keep
    sells_open = any(o["side"] < 0 and (o["ref"] not in sent or o["ref"] in pending)
                     for o in orders)  # fmt: skip
    can_wait = sells_open and today is not None and good_till is not None and today < good_till
    for o in orders:
        if o["side"] > 0 and o["ref"] in pending:
            v = o["qty"] * o["limit_eur"]
            avail -= v + cost_of(v, rules)
    for o in orders:
        if o["side"] < 0 or o["ref"] in sent:
            continue
        q, planned = float(o["qty"]), float(o["qty"])
        if can_wait and q * o["limit_eur"] + cost_of(q * o["limit_eur"], rules) > avail + 1e-9:
            out.deferred.append(o["ref"])  # espera a que se ejecuten las ventas del plan
            o["qty"] = 0.0
            continue
        while q > 0 and q * o["limit_eur"] + cost_of(q * o["limit_eur"], rules) > avail + 1e-9:
            q -= 1
        if q != planned:
            out.adjusted[o["ref"]] = (planned, q)
        o["qty"] = q
        if q > 0:
            avail -= q * o["limit_eur"] + cost_of(q * o["limit_eur"], rules)


LIQUIDITY_REASON = "la compra deja la liquidez en"


def _trim_to_liquidity(payload: dict[str, Any], out: SubmitOutcome) -> None:
    """Liquidez mínima siempre (auditoría 2026-12-08, O4): quita títulos, de uno en uno, a las
    compras nuevas de lo que no es liquidez (la última primero) hasta que el lote deja la liquidez
    mínima. Lo mide el propio verificador, con sus precios límite y sus costes: el plan ya reserva
    esa liquidez al precio de cierre y esto solo cubre el margen del límite. Solo recorta (menos
    riesgo); el verificador en su proceso aparte lo comprueba después igual."""
    rules = load_rules()
    liquid = {s for s, c in rules.instruments.items() if rules.limit_class[c] == "liquidez"}
    sent = set(payload["sent"])
    while True:
        verdict = verify(payload, rules)
        if not any(LIQUIDITY_REASON in r for r in verdict.reasons):
            return
        cands = [o for o in payload["orders"] if o["side"] > 0 and o["ref"] not in sent
                 and o["symbol"] not in liquid and o["qty"] > 0]  # fmt: skip
        if not cands:
            return
        o = cands[-1]
        planned = out.adjusted.get(o["ref"], (float(o["qty"]), 0.0))[0]
        o["qty"] = float(o["qty"]) - 1
        out.adjusted[o["ref"]] = (planned, o["qty"])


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
    *,
    durable: Callable[[], None],
    known_by: datetime | None = None,
) -> SubmitOutcome:
    """`durable`: hace duradero lo registrado hasta ese momento (en producción, `conn.commit` con
    una conexión sin `begin()` exterior); en la simulación del gemelo, una función vacía."""
    out = SubmitOutcome(day)
    _rec = partial(_record, at=now)

    def block(why: str, level: str = "aviso", kind: str = "sin_envio") -> SubmitOutcome:
        out.blocked = why
        K.raise_alert(conn, account, level, kind, why, now)
        durable()  # la alerta y los estados registrados no dependen del commit de quien llama
        return out

    fz = K.freeze_state(conn, account)
    if fz is not None and fz[0] == K.TOTAL:
        return block(f"congelado: {fz[1]}", "urgente", "congelado")
    if why := K.dead_man(conn, account, now, cfg.dead_man_hours, prev_session):
        return block(why, "urgente", "hombre_muerto")
    # La señal de vida la escribe la decisión; en la cuenta del bróker se decide la mañana
    # siguiente, así que la de ayer cubriría un fallo de hoy (auditoría 2026-12-08, O1): hace falta
    # la decisión de la sesión anterior.
    decided = conn.execute(
        sa.select(sa.func.count()).select_from(risk_decision).where(
            risk_decision.c.account == account, risk_decision.c.day == prev_session)
    ).scalar()  # fmt: skip
    if not decided:
        return block(f"hombre muerto: sin decisión para la sesión {prev_session}", "urgente",
                     "hombre_muerto")  # fmt: skip
    ps = plan_state(conn, account)
    known = market.sessions(date(1900, 1, 1), prev_session)  # con precio al cierre de ayer
    if ps.last is None or not ps.last["orders"] or ps.last["day"] not in known:
        out.blocked = "sin plan que ejecutar hoy"
        return out
    plan = ps.last
    waited = sessions_since(plan["day"], day)  # sesiones del calendario desde el plan hasta hoy
    if not 1 <= waited <= cfg.retry_sessions:
        out.blocked = "sin plan que ejecutar hoy" if waited < 1 else "plan caducado"
        return out
    symbol = {ids[c]: s for c, s in system.instruments.items()}
    try:
        snap = broker.snapshot()
        eod = broker.statement(prev_session)
    except BrokerDown as err:
        return block(f"bróker caído: {err}; reintento en la siguiente ventana", "urgente",
                     "broker_caido")  # fmt: skip
    # Libro al cierre de ayer: lo apuntado hasta la hora de decisión (gemelo y sombra) o, en la
    # cuenta del bróker, lo llegado hasta ahora con fecha valor hasta ayer (`known_by`, run_day).
    events = load(conn, account, known_by or decision_as_of(prev_session))
    if known_by is not None:
        events = [e for e in events if e.valid_from <= prev_session]
    state = replay(events, tax_cfg)
    ledger_pos = {symbol[i]: q for i, q in state.positions().items()}
    diffs = K.reconcile(ledger_pos, state.cash, eod.positions, eod.cash, cfg)
    if diffs:
        K.freeze(conn, account, "reconciliación fallida: " + "; ".join(diffs), now)
        out.blocked = "reconciliación fallida"
        out.reasons = diffs
        durable()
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
    # Preregistro 2.7d: limitada del día (en sesión: IBKR no admite LOC en XETRA ni Madrid; decisión
    # del titular del 2026-12-08) sobre el último cierre
    # ± `limite_precio`, redondeado hacia el cierre (nunca fuera del collar del verificador). Si no
    # se ejecuta, se reenvía en la sesión siguiente con el límite sobre el nuevo cierre, hasta la
    # quinta sesión tras el plan (como el motor retiene sus órdenes); después caduca.
    window_end = nth_session_after(plan["day"], cfg.retry_sessions)
    orders = []
    for o in plan["orders"]:
        sym = symbol[int(o["instrument_id"])]
        last = closes[sym][-1][1] if closes.get(sym) else 0.0
        side = int(o["side"])
        raw = last * (1 + cfg.limit_price * side) * 100
        limit = (math.floor(raw + 1e-9) if side > 0 else math.ceil(raw - 1e-9)) / 100
        orders.append({"ref": o["order_ref"], "symbol": sym, "side": side,
                       "qty": float(o["qty"]), "limit_eur": limit, "tif": "DAY",
                       "good_till": str(day), "broker_ref": f"{o['order_ref']}@{day}"})  # fmt: skip
    # Ya ejecutadas (las ejecuciones entran en el libro con la referencia de la orden): nunca se
    # reenvían, ni tras un envío incierto (revisión del 2026-12-04, I4).
    # Condición 2 de la Fase 2: una ejecución PARCIAL ya no cuenta como orden completa. El resto
    # se reenvía en la ventana como una orden del día no ejecutada (el motor retiene sus órdenes
    # hasta la quinta sesión), con los títulos que faltan.
    done = filled_qty(events)
    remaining: dict[str, float] = {}
    for o in orders:
        want = _first_qty(conn, account, o["ref"])
        want = float(o["qty"]) if want is None else want
        remaining[o["ref"]] = max(0.0, round(want - done.get(o["ref"], 0.0), 9))
    filled = {o["ref"] for o in orders if remaining[o["ref"]] <= 1e-9}
    filled |= {r for r in done if r not in remaining}
    for o in orders:
        if done.get(o["ref"], 0.0) > 0 and o["ref"] not in filled:
            o["qty"] = remaining[o["ref"]]
    orders = [o for o in orders if o["ref"] not in filled]
    if fz is not None:  # congelado sin riesgo nuevo: solo ventas y compras de liquidez
        liquid = {s for c, s in system.instruments.items()
                  if system.limit_class[c].value == "liquidez"}  # fmt: skip
        held_back = [o for o in orders if o["side"] > 0 and o["symbol"] not in liquid]
        for o in held_back:
            if status.get(o["ref"]) is None:
                _rec(conn, account, o["ref"], day, "vetada", f"congelado sin riesgo nuevo: "
                        f"{fz[1]}", None, o)  # fmt: skip
        orders = [o for o in orders if o not in held_back]
        K.raise_alert(conn, account, "urgente", "congelado_riesgo",
                      f"sin riesgo nuevo ({fz[1]}): retenidas {len(held_back)} compras",
                      now)  # fmt: skip
        if not orders:
            out.blocked = f"congelado sin riesgo nuevo: {fz[1]}"
            return out
    # Órdenes que quedaron a medias (reinicio, timeout, bróker caído): se pregunta al bróker
    # antes de reenviar. Si no responde, no sale nada.
    for o in orders:
        if status.get(o["ref"]) in ("enviando", "no_enviada"):
            rec = _recorded(conn, account, o["ref"]) or {}
            try:
                found = broker.find(str(rec.get("broker_ref", o["ref"])))
            except BrokerDown as err:
                return block(f"bróker caído al consultar {o['ref']}: {err}; reintento en la "
                             "siguiente ventana", "urgente", "broker_caido")  # fmt: skip
            if found is not None:
                _rec(conn, account, o["ref"], day, found.status, "recuperada del bróker tras "
                        "un envío incierto", found.broker_id, rec or o)  # fmt: skip
                status[o["ref"]] = found.status
    durable()
    unknown = [o["ref"] for o in orders if status.get(o["ref"]) in ("enviando", "no_enviada")]
    for r in unknown:  # el bróker dice que no la tiene: se puede (re)enviar
        status.pop(r)
    # Una orden del día enviada en una sesión anterior y sin ejecutar ha caducado: se reenvía hoy
    # con los mismos títulos y el límite sobre el último cierre. Antes se pregunta al bróker: si
    # la sigue teniendo viva (p. ej., la retuvo un día con su bolsa cerrada), reenviarla la
    # duplicaría (revisión independiente 2026-12-16, 1).
    for o in orders:
        if status.get(o["ref"]) == "enviada":
            rec = _recorded(conn, account, o["ref"]) or {}
            if str(rec.get("good_till", day)) < str(day):
                try:
                    found = broker.find(str(rec.get("broker_ref", o["ref"])))
                except BrokerDown as err:
                    return block(f"bróker caído al consultar {o['ref']}: {err}; reintento en la "
                                 "siguiente ventana", "urgente", "broker_caido")  # fmt: skip
                if found is not None and found.live:
                    K.raise_alert(conn, account, "aviso", "orden_viva", f"{o['ref']}: la orden "
                                  f"del {rec.get('good_till')} sigue viva en el bróker; no se "
                                  "reenvía", now)  # fmt: skip
                    continue
                status.pop(o["ref"])
                o["qty"] = min(float(rec.get("qty", o["qty"])), remaining[o["ref"]])
    # Condición 2 de la Fase 2: una orden RECHAZADA por IBKR en una sesión anterior se reintenta
    # dentro de su ventana, como el motor retiene la suya. No se reintenta lo que rechazó el propio
    # adaptador antes de llegar a IBKR (sin identificador del bróker: títulos no enteros, divisa…),
    # que se repetiría igual. Los rechazos siguen contando para el kill switch de rechazos.
    for o in orders:
        if status.get(o["ref"]) == "rechazada":
            rec = _recorded(conn, account, o["ref"]) or {}
            if (str(rec.get("good_till", day)) < str(day)
                    and _last_broker_id(conn, account, o["ref"]) is not None):  # fmt: skip
                status.pop(o["ref"])
                o["qty"] = min(float(rec.get("qty", o["qty"])), remaining[o["ref"]])
    # Bolsa cerrada hoy (Xetra el 24 y el 31 de diciembre, con Madrid abierta): esas órdenes no
    # salen hoy (IBKR podría retenerlas o ejecutarlas en otro mercado) y esperan a la sesión
    # siguiente de su ventana.
    iid_of = {s: ids[c] for c, s in system.instruments.items()}
    shut = [o for o in orders if not exchange_sessions(market.info[iid_of[o["symbol"]]].exchange,
                                                       day, day)]  # fmt: skip
    if shut:
        out.closed = [o["ref"] for o in shut]
        orders = [o for o in orders if o not in shut]
    sent = [r for r, st in status.items() if st in ("enviada", "rechazada")]
    pending = [r for r in sent if status[r] == "enviada" and r not in filled]
    _size_to_limit(orders, status, sent, pending, conn, account, snap.cash, state, events,
                   prev_session, tax_cfg, out, today=day, good_till=window_end)  # fmt: skip
    orders = [o for o in orders if o["qty"] > 0 or o["ref"] in sent]
    if not any(o["ref"] not in sent for o in orders):
        # Nada nuevo que enviar (p. ej., el envío se repite el mismo día con todo ya enviado): no
        # hay lote que verificar. Antes, el verificador comparaba la caja del plan, previa a lo
        # enviado hoy, con la cuenta tras lo enviado, y rechazaba el lote (2.6).
        out.skipped = [o["ref"] for o in orders]
        return out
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
    if system.liquidity_floor > 0:  # liquidez mínima siempre (O4)
        _trim_to_liquidity(payload, out)
        orders[:] = [o for o in orders if o["qty"] > 0 or o["ref"] in sent]
        if not any(o["ref"] not in sent for o in orders):
            out.skipped = [o["ref"] for o in orders]
            return out
    verdict = run_verifier(payload, separate_process)
    out.skipped = verdict.skipped
    if not verdict.ok:
        for o in orders:
            if o["ref"] not in sent:
                _rec(conn, account, o["ref"], day, "vetada", "; ".join(verdict.reasons), None, o)
        out.reasons = verdict.reasons
        return block("el verificador rechaza el lote: " + "; ".join(verdict.reasons), "urgente",
                     "verificador")  # fmt: skip
    by_ref = {o["ref"]: o for o in orders}
    for ref in verdict.send:
        o = by_ref[ref]
        _rec(conn, account, ref, day, "enviando", "", None, o)
        durable()  # antes de llamar al bróker: un fallo a partir de aquí no borra el intento
        try:
            ack = broker.submit(o)
        except Exception as err:  # timeout incluido: la orden pudo llegar; queda en `enviando`
            why = f"{type(err).__name__}: {err}"
            out.blocked = (
                f"fallo al enviar {ref} ({why}); se consultará al bróker antes de reenviar"
            )
            K.raise_alert(conn, account, "urgente", "broker_caido", out.blocked, now)
            durable()
            return out
        _rec(conn, account, ref, day, ack.status, ack.detail, ack.broker_id, o)
        durable()
        if ack.status == "enviada":
            out.sent.append(ref)
        else:
            out.reasons.append(f"{ref}: rechazada por el bróker: {ack.detail}")
    since = sessions_between(day - timedelta(days=3 * cfg.rejection_window), day)[
        -cfg.rejection_window :
    ][0]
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
    late_cash: float = 0.0  # caja llegada después del cierre del extracto (aún no en él)
    # Como IBKR, que no exige referencias únicas: False acepta una referencia repetida (duplica).
    unique_refs: bool = True
    timeout_on_call: int | None = None  # la llamada n.º k a submit acepta la orden y lanza timeout

    def deposit(self, amount: float) -> None:
        """Una transferencia que llega hoy: está en la foto actual, no en el extracto de ayer."""
        self.cash += amount
        self.late_cash += amount

    def statement(self, day: date) -> BrokerSnapshot:
        if self.down:
            raise BrokerDown("sin conexión")
        return BrokerSnapshot(dict(self.positions), self.cash - self.late_cash)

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
        ref = str(order.get("broker_ref", order["ref"]))
        if self.unique_refs and ref in self.orders:
            return Ack("rechazada", None, "referencia duplicada")
        bid = f"B{self.calls}"
        key = ref if ref not in self.orders else f"{ref}#{self.calls}"
        self.orders[key] = {**order, "broker_id": bid}
        if self.timeout_on_call == self.calls:
            raise TimeoutError("sin respuesta del bróker (la orden sí llegó)")
        return Ack("enviada", bid)
