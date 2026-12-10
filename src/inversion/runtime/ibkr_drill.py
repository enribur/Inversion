"""Simulacro de órdenes en la cuenta paper de IBKR (puerta del 2.5; plan aprobado por el titular el
2026-12-08).

Con 100 € y el umbral de 500 €, el sistema no envía órdenes en meses, así que el circuito con IBKR
se prueba con un guion de 5 sesiones en una cuenta del libro aparte (`ibkr_prueba`), con dinero
ficticio, por el adaptador real, la ejecución en paper, la importación del Flex y la conciliación:

| paso | 11:00 | se comprueba |
|---|---|---|
| 1 | compra de 1 título de cada ETF (límite: cierre + 3 %) | envío, ejecución, comisiones |
| 2 | venta de 1 título de uno de ellos (límite: cierre − 3 %) | Flex → libro, conciliación, venta |
| 3 | compra con el límite fuera de mercado (cierre − 3 %) | una orden que no se ejecuta |
| 4 | reenvío de esa orden y consulta por su referencia | reenvío, idempotencia (`find`) |
| 5 | venta de todas las posiciones (cierre − 3 %) | cierre completo |

Cada mañana importa el extracto de la sesión anterior al libro de `ibkr_prueba`; cada paso empieza
conciliando (posiciones exactas; caja con el colchón medido, como la subcuenta). La mañana tras el
paso 5, si todo cuadra y no quedan posiciones, termina con la alerta «simulacro_fin» y un resumen
(ejecuciones, comisiones, precio de ejecución frente al cierre: la salvedad de la limitada en
sesión). Una conciliación que no cuadra congela el simulacro y avisa: decide el titular.

No pasa por el Risk Engine ni por el verificador: el guion no es una decisión de la política (ese
circuito ya tiene sus simulacros). No cuenta para el Deflated Sharpe: prueba la implementación.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import sqlalchemy as sa

from inversion.broker import flex as F
from inversion.broker.ibkr import IbkrBroker, connect, load_ibkr_config
from inversion.calendar.exchanges import is_session, previous_session
from inversion.db.schema import alert, order_submission
from inversion.guard import killswitch as K
from inversion.portfolio.ledger import Event, Kind, append, load, order_ref_of, replay
from inversion.runtime.context import build_context
from inversion.runtime.submit import BrokerDown

ACCOUNT = "ibkr_prueba"
DEPOSIT = 2000.0  # aportación virtual del simulacro (los 5 ETF a 1 título: ~950 € en dic. 2026)
DONE = "simulacro_fin"
STEPS = 5
BAND = 0.03  # el collar del verificador: límites a ± 3 % del último cierre


def completed(conn: sa.Connection) -> bool:
    q = sa.select(sa.func.count()).select_from(alert).where(
        alert.c.account == ACCOUNT, alert.c.kind == DONE)  # fmt: skip
    return bool(conn.execute(q).scalar())


def active(engine: sa.Engine, cfg: Any) -> bool:
    if not cfg.drill:
        return False
    with engine.connect() as conn:
        return not completed(conn)


def _sent_days(conn: sa.Connection) -> list[date]:
    """Sesiones con algún paso enviado (al menos una orden aceptada por IBKR)."""
    q = sa.select(order_submission.c.day).where(
        order_submission.c.account == ACCOUNT, order_submission.c.status == "enviada"
    ).distinct()  # fmt: skip
    return sorted(conn.execute(q).scalars().all())


def _uncertain(conn: sa.Connection) -> list[str]:
    """Órdenes cuyo último estado es «enviando»: el envío se cortó sin saber si llegó a IBKR."""
    rows = conn.execute(sa.select(order_submission.c.order_ref, order_submission.c.day,
                                  order_submission.c.status).where(
        order_submission.c.account == ACCOUNT).order_by(order_submission.c.id)).all()  # fmt: skip
    last = {(ref, day): st for ref, day, st in rows}
    return [f"{ref}@{day}" for (ref, day), st in last.items() if st == "enviando"]


def _record(conn: sa.Connection, ref: str, day: date, status: str, detail: str = "",
            broker_id: str | None = None, order: dict[str, Any] | None = None) -> None:  # fmt: skip
    conn.execute(order_submission.insert().values(
        account=ACCOUNT, order_ref=ref, day=day, status=status, detail=detail,
        broker_id=broker_id, order=order))  # fmt: skip


def _say(engine: sa.Engine, now: datetime, level: str, msg: str, kind: str = "simulacro") -> str:
    with engine.begin() as conn:
        K.raise_alert(conn, ACCOUNT, level, kind, msg, now)
    return msg


def _offset(events: list[Event], archive: F.FlexArchive, cfg: Any) -> Any:
    """Colchón medido: la caja del extracto del día de la aportación virtual del simulacro."""
    deposits = [e for e in events if e.kind == Kind.APORTACION]
    if not deposits:
        return None
    first = min(e.valid_from for e in deposits)
    cushion = float(F.cash_in(archive.load(first, cfg.allowed_prefixes), cfg.currency))

    def offset(day: date) -> float:
        return cushion - sum(e.cash_eur for e in deposits if e.valid_from <= day)

    return offset


def _reconcile(conn: sa.Connection, now: datetime, day: date, ctx: Any, archive: F.FlexArchive,
               cfg: Any) -> tuple[list[str], dict[int, float], float]:  # fmt: skip
    """Libro de `ibkr_prueba` (fecha valor hasta `day`) frente al extracto archivado de `day`:
    diferencias, posiciones del libro y diferencia de caja (bróker − libro, en euros)."""
    assert ctx.guard is not None
    events = load(conn, ACCOUNT, now)
    st = archive.load(day, cfg.allowed_prefixes)
    state = replay([e for e in events if e.valid_from <= day], ctx.tax_cfg)
    isin_of = {iid: ctx.market.info[iid].isin_on(day) for iid in ctx.ids.values()}
    iid_of = F.instrument_map(st, isin_of)
    broker = {str(iid_of.get(p.con_id, f"IB:{p.con_id}")): p.qty for p in st.positions if p.qty}
    mine = {str(i): q for i, q in state.positions().items() if q}
    offset = _offset(events, archive, cfg)
    cash = float(F.cash_in(st, cfg.currency)) - (offset(day) if offset else 0.0)
    diffs = K.reconcile(mine, state.cash, broker, round(cash, 2), ctx.guard)
    return diffs, state.positions(), round(cash - state.cash, 2)


def morning(engine: sa.Engine, now: datetime, fetch: Callable[[], bytes] = F.fetch,
            archive: F.FlexArchive | None = None, last_try: bool = False) -> str:  # fmt: skip
    """Importa el extracto de la sesión anterior al libro del simulacro; tras el paso 5, la
    conciliación final y el cierre."""
    from inversion.runtime.ibkr_paper import Waiting, flex_events, statement_of

    today = now.astimezone(UTC).date()
    if not is_session(today):
        return f"simulacro: {today} sin sesión"
    day = previous_session(today)
    cfg = load_ibkr_config()
    archive = archive or F.default_archive()
    try:  # el extracto se archiva siempre: el paso 1 mide el colchón con el de la víspera
        archive.load(day, cfg.allowed_prefixes)
    except F.FlexError:
        got = statement_of(engine, now, ACCOUNT, day, cfg, fetch, archive, last_try)
        if isinstance(got, Waiting):
            return f"simulacro: {got.reason}"
    with engine.connect() as conn:
        started = bool(load(conn, ACCOUNT, now))
        sent = _sent_days(conn)
    if not started:
        return f"simulacro: extracto del {day} archivado; el paso 1 es a las 11:00"
    st = archive.load(day, cfg.allowed_prefixes)
    _system, ctx = build_context(engine, today, now)
    events = flex_events(engine, now, ACCOUNT, day, st, ctx, cfg, drill=True)
    if isinstance(events, Waiting):
        return f"simulacro: {events.reason}"
    with engine.begin() as conn:
        try:
            n = append(conn, events, ctx.tax_cfg)
        except ValueError as err:
            K.freeze(conn, ACCOUNT, f"simulacro: importación Flex del {day} rechazada: {err}", now)
            return f"simulacro: importación rechazada: {err}"
    if len(sent) < STEPS or day < sent[-1]:
        return f"simulacro: extracto del {day} importado ({n} movimientos)"
    try:
        with engine.connect() as conn:
            diffs, pos, _gap = _reconcile(conn, now, day, ctx, archive, cfg)
            events_all = load(conn, ACCOUNT, now)
            # «al céntimo» (puerta del 2.5): la mayor diferencia de caja de todos los días del
            # simulacro, aunque la tolerancia sea de 1 € (auditoría 2026-12-08, G4)
            start = min(e.valid_from for e in events_all)
            gaps = [_reconcile(conn, now, d, ctx, archive, cfg)[2]
                    for d in [*sent, day] if d >= start]  # fmt: skip
    except F.FlexError as err:
        return _say(engine, now, "urgente", f"simulacro: conciliación final imposible ({err})")
    if diffs:
        with engine.begin() as conn:
            K.freeze(conn, ACCOUNT, "simulacro: conciliación final fallida: " + "; ".join(diffs),
                     now)  # fmt: skip
        return _say(engine, now, "urgente", "simulacro: la conciliación final no cuadra: "
                    + "; ".join(diffs))  # fmt: skip
    if any(abs(q) > 1e-9 for q in pos.values()):
        return _say(engine, now, "urgente", f"simulacro: quedan posiciones tras el paso 5 ({pos});"
                    " revisión manual")  # fmt: skip
    worst = (max(gaps, key=abs) if gaps else 0.0) + 0.0  # sin «-0.00»
    return _say(engine, now, "aviso", summary(events_all, ctx) + f"; mayor diferencia de caja "
                f"{worst:+.2f} € en {len(gaps)} conciliaciones", kind=DONE)  # fmt: skip


def summary(events: list[Event], ctx: Any) -> str:
    """Resumen del simulacro: ejecuciones, comisiones y precio de ejecución frente al cierre."""
    trades = [e for e in events if e.kind in (Kind.COMPRA, Kind.VENTA) and e.qty]
    fees = sum(e.fee_eur for e in trades)
    gaps = []
    for e in trades:
        gross = (-e.cash_eur - e.fee_eur) if e.kind == Kind.COMPRA else (e.cash_eur + e.fee_eur)
        price = gross / e.qty
        bar = ctx.market.bars.get(e.instrument_id, {}).get(e.valid_from)
        if bar is not None and bar.close:
            side = 1 if e.kind == Kind.COMPRA else -1
            gaps.append(side * (price / bar.close - 1) * 1e4)  # > 0: peor que el cierre
    gap = (f"{sum(gaps) / len(gaps):+.1f} pb de media ({len(gaps)} con cierre)" if gaps
           else "sin cierre")  # fmt: skip
    return (f"simulacro de órdenes completado: {len(trades)} ejecuciones, comisiones "
            f"{fees:.2f} €, precio de ejecución frente al cierre {gap}; la conciliación cuadró "
            "cada día y no quedan posiciones")  # fmt: skip


def _orders(step: int, held: dict[str, float], closes: dict[str, float], symbols: list[str],
            events: list[Event], day: date) -> list[dict[str, Any]]:  # fmt: skip
    def order(ref: str, sym: str, side: int, qty: float, band: float) -> dict[str, Any]:
        raw = closes[sym] * (1 + band) * 100  # al céntimo, hacia el cierre (dentro del collar)
        limit = (math.floor(raw + 1e-9) if side > 0 else math.ceil(raw - 1e-9)) / 100
        return {"ref": ref, "symbol": sym, "side": side, "qty": float(qty), "limit_eur": limit,
                "tif": "DAY", "good_till": str(day), "broker_ref": f"{ref}@{day}"}  # fmt: skip

    priced = [s for s in symbols if closes.get(s)]
    if step == 1:
        return [order(f"sim-1-{s}", s, +1, 1, BAND) for s in priced]
    if step == 2:
        first = next((s for s in priced if held.get(s, 0) >= 1), None)
        return [order(f"sim-2-{first}", first, -1, 1, -BAND)] if first else []
    if step in (3, 4):
        sym = priced[0]
        ref = f"sim-3-{sym}"
        if step == 4 and any(order_ref_of(e.ref) == ref for e in events):
            ref = f"sim-4-{sym}"  # la del paso 3 se ejecutó: otra fuera de mercado para el reenvío
        return [order(ref, sym, +1, 1, -BAND)]
    return [order(f"sim-5-{s}", s, -1, q, -BAND) for s, q in sorted(held.items()) if q >= 1]


def grouped(rejected: list[tuple[str | None, str]]) -> str:
    """Los motivos de rechazo, cada uno una vez con sus órdenes: IBKR repite el mismo texto largo
    por cada orden (paso 1 del 2026-12-09: cinco veces el aviso de enrutado directo)."""
    by: dict[str, list[str]] = {}
    for ref, why in rejected:
        by.setdefault(why, [])
        if ref is not None:
            by[why].append(ref)
    out = []
    for why, refs in by.items():
        if not refs:
            out.append(why)
        elif len(refs) == 1:
            out.append(f"{refs[0]}: {why}")
        else:
            out.append(f"{len(refs)} órdenes ({', '.join(refs)}): {why}")
    return "; ".join(out)


def submit_window(engine: sa.Engine, now: datetime, client: Any = None,
                  archive: F.FlexArchive | None = None) -> str:  # fmt: skip
    today = now.astimezone(UTC).date()
    if not is_session(today):
        return f"simulacro: {today} sin sesión"
    prev = previous_session(today)
    cfg = load_ibkr_config()
    archive = archive or F.default_archive()
    system, ctx = build_context(engine, today, now)
    symbols = list(system.instruments.values())
    sym_of = {ctx.ids[c]: s for c, s in system.instruments.items()}
    with engine.connect() as conn:
        sent = _sent_days(conn)
        frozen = K.freeze_state(conn, ACCOUNT)
        events = load(conn, ACCOUNT, now)
    if today in sent:
        return "simulacro: el paso de hoy ya está enviado"
    if frozen is not None:
        return f"simulacro congelado: {frozen[1]}"
    with engine.connect() as conn:
        unsure = _uncertain(conn)
    if unsure:  # nunca se reenvía a ciegas (auditoría 2026-12-08): lo revisa el titular
        with engine.begin() as conn:
            K.freeze(conn, ACCOUNT, "simulacro: órdenes de estado incierto: " + ", ".join(unsure),
                     now)  # fmt: skip
        return _say(engine, now, "urgente", "simulacro congelado: órdenes de estado incierto ("
                    + ", ".join(unsure) + "); revisar en IBKR antes de seguir")  # fmt: skip
    step = len(sent) + 1
    if step > STEPS:
        return "simulacro: pasos terminados; falta la conciliación final de mañana"
    if not any(e.kind == Kind.APORTACION for e in events):
        try:  # el colchón se mide con el extracto de la víspera: tiene que estar archivado
            archive.load(prev, cfg.allowed_prefixes)
        except F.FlexError:
            return "simulacro: sin el extracto de la víspera todavía; se empieza otro día"
        with engine.begin() as conn:
            append(conn, [Event(ACCOUNT, "aportacion-simulacro", Kind.APORTACION, prev, now,
                                DEPOSIT)], ctx.tax_cfg)  # fmt: skip
        with engine.connect() as conn:
            events = load(conn, ACCOUNT, now)
    with engine.connect() as conn:
        try:
            diffs, pos, _gap = _reconcile(conn, now, prev, ctx, archive, cfg)
        except F.FlexError as err:  # con aviso: la mañana pudo importar el extracto sin caja
            return _say(engine, now, "urgente", f"simulacro: el paso {step} espera: extracto del "
                        f"{prev} inservible ({err})")  # fmt: skip
    if diffs:
        with engine.begin() as conn:
            K.freeze(conn, ACCOUNT, f"simulacro: conciliación del {prev} fallida: "
                     + "; ".join(diffs), now)  # fmt: skip
        return _say(engine, now, "urgente", f"simulacro congelado antes del paso {step}: la "
                    "conciliación no cuadra: " + "; ".join(diffs))  # fmt: skip
    closes: dict[str, float] = {}
    for iid, s in sym_of.items():
        bars = [(d, b) for d, b in ctx.market.bars.get(iid, {}).items() if d <= prev]
        if bars:
            closes[s] = float(max(bars, key=lambda x: x[0])[1].close)
    held = {sym_of[i]: q for i, q in pos.items() if q}
    orders = _orders(step, held, closes, symbols, events, today)
    if not orders:
        return _say(engine, now, "urgente", f"simulacro: el paso {step} no tiene órdenes "
                    f"(posiciones {held}); revisión manual")  # fmt: skip
    own = client is None
    try:
        client = client if client is not None else connect(cfg)
    except BrokerDown as err:
        return _say(engine, now, "urgente", f"simulacro, paso {step}: {err}", "broker_caido")
    try:
        isins = {s: isin for c, s in system.instruments.items()
                 if (isin := ctx.market.info[ctx.ids[c]].isin_on(today))}  # fmt: skip
        broker = IbkrBroker(client, cfg, symbols, archive=archive, isins=isins, session=today)
        rejected: list[tuple[str | None, str]] = []
        with engine.connect() as conn:
            for o in orders:
                _record(conn, o["ref"], today, "enviando", "", None, o)
                conn.commit()
                try:
                    ack = broker.submit(o)
                except BrokerDown as err:
                    _record(conn, o["ref"], today, "no_enviada", str(err), None, o)
                    conn.commit()
                    rejected.append((o["ref"], str(err)))
                    continue
                except Exception as err:  # queda «enviando»: el siguiente intento congela
                    rejected.append((o["ref"], f"fallo de estado incierto ({type(err).__name__})"))
                    break
                _record(conn, o["ref"], today, ack.status, ack.detail, ack.broker_id, o)
                conn.commit()
                if ack.status != "enviada":
                    rejected.append((o["ref"], ack.detail))
            if step == 4 and not rejected:  # idempotencia: la orden de hoy se encuentra por su ref
                found = broker.find(orders[0]["broker_ref"])
                if (
                    found is not None and found.status == "enviada"
                ):  # el estado no cambia (sigue enviada); el detalle deja la comprobación
                    _record(conn, orders[0]["ref"], today, "enviada", "comprobada: encontrada por "
                            "su referencia tras el envío", found.broker_id, orders[0])  # fmt: skip
                    conn.commit()
                else:
                    rejected.append((None, "la orden reenviada no se encuentra por su referencia"))
    finally:
        if own:
            client.disconnect()
    if rejected:
        return _say(engine, now, "urgente", f"simulacro, paso {step}: " + grouped(rejected)
                    + (" (¿sigue activada la API de solo lectura en IB Gateway?)"
                       if step == 1 else ""))  # fmt: skip
    return f"simulacro: paso {step} enviado ({len(orders)} órdenes)"
