"""Cuenta paper de IBKR (hito 2.5-2.6): el ciclo diario de la cuenta sombra con el bróker real.

Dos momentos por sesión (hora de Madrid), idempotentes:
- `morning` (antes de la apertura; se reintenta cada media hora hasta las 10:30 porque IBKR
  genera el extracto de madrugada): descarga el extracto Flex de la sesión anterior, lo archiva,
  apunta en el libro su actividad (ejecuciones, aportaciones, dividendos, comisiones) con la HORA
  REAL de llegada y decide (`run_day`) con lo sabido hasta ahora y fecha valor hasta ayer. Si el
  extracto aún no es de ayer, no decide y espera al siguiente intento; en el último, alerta.
- `submit_window` (11:00): se conecta a IB Gateway (sesión iniciada por el titular, solo paper),
  concilia el libro con el extracto archivado y envía el plan por el circuito real.

Subcuenta virtual (`subcuenta_virtual` en config/ibkr.yaml): la cuenta paper nace con un saldo
ficticio grande (1.000.000 EUR). Mientras dura el simulacro de órdenes (`runtime.ibkr_drill`), la
subcuenta espera y los dos momentos los atiende el simulacro. El sistema opera dentro una
subcuenta con las aportaciones del titular de la sombra (100 € al inicio, 250 €/mes) y el IRPF
desde la cuenta, como el motor validado: son flujos VIRTUALES (en el libro, no en el bróker). La
caja del bróker se concilia restándole el colchón (la caja del extracto del primer día de la
subcuenta, medida) y sumándole esos flujos (`measured_offset`); las posiciones, tal cual (el
sistema es el único que opera la cuenta). Sin subcuenta, las aportaciones son las que IBKR registra.

Diferencias con la sombra, declaradas:
- Las operaciones corporativas (splits) no se apuntan solas: si ocurre una, el extracto no cuadra
  con el libro, la conciliación congela y el titular la revisa. Con ETFs de acumulación es raro.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time
from typing import Any

import sqlalchemy as sa

from inversion.backtest.engine import decision_as_of
from inversion.broker import flex as F
from inversion.broker.ibkr import IbkrBroker, connect, load_ibkr_config
from inversion.calendar.exchanges import is_session, previous_session, sessions_between
from inversion.db.schema import risk_decision
from inversion.guard import killswitch as K
from inversion.portfolio.ledger import Event, Kind, append, load, replay
from inversion.runtime.context import build_context
from inversion.runtime.daily import DayOutcome, run_day
from inversion.runtime.shadow import INITIAL, MONTHLY
from inversion.runtime.submit import BrokerDown, submit_plan
from inversion.runtime.twin import owner_flows

ACCOUNT = "ibkr_paper"
VIRTUAL_REFS = (
    "aportacion-",
    "irpf-",
)  # flujos del titular de la subcuenta virtual (twin.owner_flows)


def is_virtual(e: Event) -> bool:
    return e.kind in (Kind.APORTACION, Kind.IMPUESTO) and e.ref.startswith(VIRTUAL_REFS)


def virtual_offset(events: list[Event], cushion: float,
                   income: Callable[[Any], float] | None = None) -> Any:  # fmt: skip
    """(fecha) → lo que la caja del bróker tiene de más sobre la del libro: el colchón ficticio,
    más lo que ha ganado (intereses, `income`), menos los flujos virtuales con fecha valor hasta
    esa fecha."""

    def offset(day: Any) -> float:
        extra = income(day) if income is not None else 0.0
        return cushion + extra - sum(e.cash_eur for e in events
                                     if is_virtual(e) and e.valid_from <= day)  # fmt: skip

    return offset


def measured_offset(events: list[Event], archive: F.FlexArchive, cfg: Any,
                    drill_cash: Callable[[Any], float] | None = None) -> Any:  # fmt: skip
    """El desfase de la subcuenta con el colchón MEDIDO: la caja del extracto Flex del primer día
    de la subcuenta (el de su primer flujo virtual), cuando aún no había operado. Así lo que dejó
    antes otra prueba en la cuenta paper (p. ej., el simulacro de órdenes) no descuadra. Sin flujos
    virtuales todavía, sin desfase (nada que conciliar).

    `drill_cash(día)`: lo que un simulacro POSTERIOR al arranque de la subcuenta (el repaso) ha
    movido en la caja de la cuenta paper hasta ese día (comisiones y diferencias de precio): el
    colchón medido no lo incluye y sin él la subcuenta descuadraría al terminar el repaso."""
    days = [e.valid_from for e in events if is_virtual(e)]
    if not days:
        return None
    start = min(days)
    first = archive.load(start, cfg.allowed_prefixes)

    def income(day: Any) -> float:
        drill = drill_cash(day) if drill_cash is not None else 0.0
        return cushion_income(archive, cfg, start, day) + drill

    return virtual_offset(events, float(F.cash_in(first, cfg.currency)), income)


def reconcile_statement(conn: sa.Connection, account: str, day: date, st: F.Statement, ctx: Any,
                        cfg: Any, archive: F.FlexArchive, now: datetime) -> list[str]:  # fmt: skip
    """Libro con fecha valor hasta `day` frente al extracto Flex de `day` (posiciones por ISIN y
    caja menos el colchón). La conciliación del envío de las 11:00 solo corre si hay órdenes, y
    con 100 € y el umbral de 500 € no las habrá en meses: sin esto, un descuadre (un ingreso por
    error, unos intereses mal atribuidos) no se veía hasta la primera orden (2026-12-17). Si no
    cuadra, congela la cuenta (una vez: un descuadre que sigue no repite la alerta cada mañana)."""
    events = [e for e in load(conn, account, now) if e.valid_from <= day]
    if cfg.virtual:
        try:
            offset = measured_offset(events, archive, cfg, _repaso_cash(conn, now, ctx))
        except F.FlexError as err:
            K.raise_alert_once(conn, account, "urgente", "envio_bloqueado",
                               f"conciliación diaria imposible: sin el extracto del primer día de "
                               f"la subcuenta ({err})", now)  # fmt: skip
            return [f"sin colchón medido: {err}"]
        if offset is None:  # la subcuenta aún no ha empezado: nada que conciliar
            return []
        cushion = float(offset(day))
    else:
        cushion = 0.0
    isin_of = {iid: ctx.market.info[iid].isin_on(day) for iid in ctx.ids.values()}
    con_to_iid = F.instrument_map(st, isin_of)
    snap = F.snapshot(st, day, lambda c: str(con_to_iid[c]) if c in con_to_iid else f"IB:{c}",
                      cfg.currency)  # fmt: skip
    state = replay(events, ctx.tax_cfg)
    ledger_pos = {str(i): q for i, q in state.positions().items()}
    diffs = K.reconcile(ledger_pos, state.cash, snap.positions, round(snap.cash - cushion, 2),
                        ctx.guard)  # fmt: skip
    if diffs and K.frozen(conn, account) is None:
        K.freeze(conn, account, f"reconciliación fallida (extracto del {day}): "
                 + "; ".join(diffs), now)  # fmt: skip
    return diffs


@dataclass(frozen=True)
class Waiting:
    """Sin trabajo todavía (o hoy): no es un fallo."""

    reason: str


@dataclass(frozen=True)
class Imported:
    day: Any
    events: int
    outcome: DayOutcome


def statement_of(engine: sa.Engine, now: datetime, account: str, day: Any, cfg: Any,
                 fetch: Callable[[date], bytes], archive: F.FlexArchive,
                 last_try: bool) -> F.Statement | Waiting:  # fmt: skip
    """El extracto Flex de `day`, descargado y archivado; si aún no está, espera (y en el último
    intento de la mañana, alerta)."""

    def alert(msg: str) -> Waiting:
        with engine.begin() as conn:
            K.raise_alert(conn, account, "urgente", "flex", msg, now)
        return Waiting(msg)

    try:
        data = fetch(day)
        st = F.parse(data, cfg.allowed_prefixes)
    except (BrokerDown, F.FlexUnsupported) as err:
        return alert(f"extracto Flex del {day}: {err}") if last_try else Waiting(str(err))
    if st.to_date != day:
        why = f"el extracto Flex disponible es del {st.to_date}, no del {day}"
        return alert(why + ": sin decisión hoy") if last_try else Waiting(why)
    archive.save(data, cfg.allowed_prefixes)
    return st


def _repaso_cash(conn: sa.Connection, now: datetime, ctx: Any) -> Callable[[Any], float]:
    from inversion.runtime import ibkr_drill as D

    return D.cash_effect(conn, now, ctx.tax_cfg)


DRILL_PREFIX = "sim-"  # referencias de las órdenes del simulacro (runtime.ibkr_drill)


def flex_events(engine: sa.Engine, now: datetime, account: str, day: Any, st: F.Statement,
                ctx: Any, cfg: Any, drill: bool = False) -> list[Event] | Waiting:  # fmt: skip
    """Los movimientos del extracto para el libro de `account`.

    - Las ejecuciones del simulacro (referencia «sim-…») van a su libro y el resto a la
      subcuenta; los movimientos de caja, solo a la subcuenta.
    - Una ejecución que no cuadra con IBKR: no se apunta nada del extracto y alerta urgente.
    - Un movimiento de caja no admitido se aparta (alerta urgente con el detalle) y el resto
      del día sí se apunta; si la caja no cuadra por él, la conciliación de las 11:00 congela.
    - Subcuenta virtual: un ingreso real (el saldo ficticio inicial) es del colchón y se aparta
      con aviso; los intereses de la caja, también del colchón, se apartan sin aviso y se suman
      al desfase (`cushion_income`).
    - La misma alerta no se repite en cada reintento de la mañana."""
    mine = [f for f in st.fills if f.order_ref.startswith(DRILL_PREFIX) == drill]
    st = replace(st, fills=tuple(mine), cash_txs=() if drill else st.cash_txs)

    def alert(msg: str) -> None:
        with engine.begin() as conn:
            K.raise_alert_once(conn, account, "urgente", "flex", msg, now)

    isin_of = {iid: ctx.market.info[iid].isin_on(day) for iid in ctx.ids.values()}
    try:
        quiet = F.INTEREST if cfg.virtual else ()
        events, pending = F.split_events(st, account, F.instrument_map(st, isin_of), now,
                                         cfg.currency, quiet)  # fmt: skip
    except (ValueError, F.FlexUnsupported) as err:
        msg = f"extracto Flex del {day} sin apuntar: {err}; revisión manual"
        alert(msg)
        return Waiting(msg)
    if cfg.virtual:
        # Con subcuenta virtual, un ingreso real (p. ej., el saldo ficticio inicial de la cuenta
        # paper) es del colchón, no del sistema: apuntarlo le haría invertirlo.
        real_in = [e for e in events if e.kind == Kind.APORTACION]
        events = [e for e in events if e.kind != Kind.APORTACION]
        pending += [f"ingreso real de {e.cash_eur:.2f} € en la cuenta paper de subcuenta virtual "
                    f"({e.ref}): es del colchón" for e in real_in]  # fmt: skip
    if pending:
        alert(f"extracto Flex del {day}: apartado sin apuntar (revisión manual): "
              + "; ".join(pending))  # fmt: skip
    return events


def cushion_income(archive: F.FlexArchive, cfg: Any, first: date, day: date) -> float:
    """Intereses de la caja de la cuenta paper desde el primer día de la subcuenta hasta `day`:
    son del colchón ficticio (no del sistema) y se suman a su desfase; sin ellos, la caja del
    bróker se separaría del libro cada mes (revisión independiente 2026-12-16, 3)."""
    total = 0.0
    for d in sessions_between(first, day):
        try:
            st = archive.load(d, cfg.allowed_prefixes)
        except F.FlexError:
            continue
        total += sum(x.amount for x in st.cash_txs if x.kind in F.INTEREST and x.day > first)
    return round(total, 2)


def _virtual_flows(conn: sa.Connection, account: str, ctx: Any, day: date, now: datetime) -> int:
    """Flujos del titular de la subcuenta virtual del día `day` (aportación de la primera sesión
    del mes, IRPF), como en la sombra."""
    known = load(conn, account, now)
    first = min((e.valid_from for e in known), default=day)
    prev = previous_session(day) if known and previous_session(day) >= first else None
    n = len(owner_flows(conn, account, ctx, day, prev, first.year, INITIAL, MONTHLY))
    return n + _scale_flow(conn, account, ctx, day, now, load_ibkr_config())


SCALE_REF = "aportacion-escala-"  # prefijo de aportación virtual: entra en el desfase (is_virtual)


def _scale_flow(conn: sa.Connection, account: str, ctx: Any, day: date, now: datetime,
                cfg: Any) -> int:  # fmt: skip
    """Fase 4 (D2): una sola aportación virtual que lleva la subcuenta paper a la escala fijada
    por el titular, el primer día de sesión desde `escala_desde`. Nunca se repite (se busca por
    su prefijo en todo el libro) y no se apunta con fecha anterior a `escala_desde`."""
    amount, start = float(getattr(cfg, "scale_eur", 0.0)), getattr(cfg, "scale_from", None)
    if amount <= 0 or start is None or day < start:
        return 0
    if any(e.ref.startswith(SCALE_REF) for e in load(conn, account, now)):
        return 0
    append(conn, [Event(account, f"{SCALE_REF}{day}", Kind.APORTACION, day, decision_as_of(day),
                        amount, executed_at=datetime.combine(day, time(7, 0), UTC))],
           ctx.tax_cfg)  # fmt: skip
    return 1


CATCH_UP_PER_RUN = 3  # IBKR admite 10 peticiones Flex por minuto y cada extracto lleva 2 o más


def catch_up(engine: sa.Engine, now: datetime, account: str, day: date, cfg: Any,
             fetch: Callable[[date], bytes], archive: F.FlexArchive,
             last_try: bool) -> Waiting | None:  # fmt: skip
    """Sesiones entre la última decidida y `day` sin decidir (una mañana que no corrió, un
    extracto que llegó tarde): su extracto se descarga por fecha (o se toma del archivo) y su
    actividad entra en el libro antes de decidir `day`, en orden. Sin ellas, sus ejecuciones no
    entraban nunca y la conciliación congelaba (revisión independiente 2026-12-16, 2). La
    decisión de esos días no se rehace: lo pasado no se decide con lo sabido después."""
    with engine.connect() as conn:
        last = conn.execute(sa.select(sa.func.max(risk_decision.c.day)).where(
            risk_decision.c.account == account)).scalar()  # fmt: skip
    if last is None or previous_session(day) <= last:
        return None
    missing = [d for d in sessions_between(last, previous_session(day)) if d > last]
    # El tope es de DESCARGAS (límite de IBKR), no de días: los días ya archivados se reimportan
    # en local (la importación es idempotente). Antes el tope era de días y, como los recuperados
    # no se deciden, la última sesión decidida no avanzaba: con más de 3 días pendientes se
    # recuperaban siempre los mismos 3 y la subcuenta no volvía nunca (hallado 2026-12-17).
    downloads = 0
    for i, d in enumerate(missing):
        try:
            st: F.Statement | Waiting = archive.load(d, cfg.allowed_prefixes)
        except F.FlexError:
            if downloads >= CATCH_UP_PER_RUN:
                return Waiting(f"recuperados {i} de {len(missing)} días sin importar; sigue en "
                               "el próximo intento")  # fmt: skip
            downloads += 1
            st = statement_of(engine, now, account, d, cfg, fetch, archive, last_try)
        if isinstance(st, Waiting):
            return Waiting(f"recuperando el {d}: {st.reason}")
        _system, ctx = build_context(engine, now.astimezone(UTC).date(), now)
        events = flex_events(engine, now, account, d, st, ctx, cfg)
        if isinstance(events, Waiting):
            return events
        with engine.begin() as conn:
            try:
                append(conn, events, ctx.tax_cfg)
            except ValueError as err:
                K.freeze(conn, account, f"importación Flex del {d} (recuperada) rechazada: {err}",
                         now)  # fmt: skip
                return Waiting(f"importación del {d} rechazada: {err}")
            if cfg.virtual:  # la aportación del mes no se pierde si ese día era el primero
                _virtual_flows(conn, account, ctx, d, now)
    return None


LOCK_KEY = 25_000_001  # bloqueo consultivo de PostgreSQL de la cuenta paper de IBKR


@contextmanager
def exclusive(engine: sa.Engine) -> Iterator[bool]:
    """Un solo proceso a la vez con la cuenta paper (mañana, envío, simulacro), aunque Dagster
    lance dos (un relanzamiento manual, una mañana lenta que llega a las 11:00): auditoría
    2026-12-08, O2. En PostgreSQL, bloqueo consultivo de sesión; sin él (SQLite de los tests),
    sin bloqueo."""
    if engine.dialect.name != "postgresql":
        yield True
        return
    with engine.connect() as conn:
        got = bool(conn.execute(sa.text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})
                   .scalar())  # fmt: skip
        try:
            yield got
        finally:
            if got:
                conn.execute(sa.text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})


def morning(engine: sa.Engine, now: datetime, account: str = ACCOUNT,
            fetch: Callable[[date], bytes] = F.fetch_day,
            archive: F.FlexArchive | None = None,
            last_try: bool = False) -> Any:  # fmt: skip
    with exclusive(engine) as mine:
        if not mine:
            return Waiting("otro proceso con la cuenta paper en curso; se reintenta después")
        return _morning(engine, now, account, fetch, archive, last_try)


def _morning(engine: sa.Engine, now: datetime, account: str, fetch: Callable[[date], bytes],
             archive: F.FlexArchive | None, last_try: bool) -> Any:  # fmt: skip
    today = now.astimezone(UTC).date()
    if not is_session(today):
        return Waiting(f"{today}: sin sesión")
    cfg = load_ibkr_config()
    archive = archive or F.default_archive()
    from inversion.runtime import ibkr_drill as D

    if D.active(engine, cfg, now):  # el simulacro usa la cuenta paper: la subcuenta espera
        drill = D.morning(engine, now, fetch=fetch, archive=archive, last_try=last_try)
        if D.active(engine, cfg, now):
            return Waiting(drill)
        # el simulacro acaba de terminar: la subcuenta arranca hoy mismo
    day = previous_session(today)
    with engine.connect() as conn:
        done = conn.execute(sa.select(sa.func.count()).where(
            risk_decision.c.account == account, risk_decision.c.day == day)).scalar()  # fmt: skip
    if done:
        return Waiting(f"{day}: extracto ya importado y día decidido")
    behind = catch_up(engine, now, account, day, cfg, fetch, archive, last_try)
    if behind is not None:
        return behind
    st = statement_of(engine, now, account, day, cfg, fetch, archive, last_try)
    if isinstance(st, Waiting):
        return st
    system, ctx = build_context(engine, today, now)
    events = flex_events(engine, now, account, day, st, ctx, cfg)
    if isinstance(events, Waiting):
        return events
    with engine.begin() as conn:
        try:
            n = append(conn, events, ctx.tax_cfg)
        except ValueError as err:  # libro irreproducible o un movimiento ya apuntado distinto
            K.freeze(conn, account, f"importación Flex del {day} rechazada: {err}", now)
            return Waiting(f"importación rechazada: {err}")
        if cfg.virtual:  # flujos del titular de la subcuenta, como en la sombra
            n += _virtual_flows(conn, account, ctx, day, now)
        if ctx.guard is not None:  # cada mañana, haya plan o no (el envío concilia si hay órdenes)
            reconcile_statement(conn, account, day, st, ctx, cfg, archive, now)
        out = run_day(conn, account, system, ctx, day, clock=now, known_by=now)
    return Imported(day, n, out)


def submit_window(engine: sa.Engine, now: datetime, account: str = ACCOUNT,
                  client: Any = None, archive: F.FlexArchive | None = None) -> Any:  # fmt: skip
    with exclusive(engine) as mine:
        if not mine:
            with engine.begin() as conn:
                K.raise_alert(conn, account, "urgente", "envio_simultaneo",
                              "otro proceso con la cuenta paper en curso a las 11:00: este "
                              "envío no sale", now)  # fmt: skip
            return Waiting("otro proceso con la cuenta paper en curso")
        return _submit_window(engine, now, account, client, archive)


def _submit_window(engine: sa.Engine, now: datetime, account: str, client: Any,
                   archive: F.FlexArchive | None) -> Any:  # fmt: skip
    today = now.astimezone(UTC).date()
    if not is_session(today):
        return Waiting(f"{today}: sin sesión")
    cfg = load_ibkr_config()
    archive = archive or F.default_archive()
    from inversion.runtime import ibkr_drill as D

    if D.active(engine, cfg, now):
        return Waiting(D.submit_window(engine, now, client=client, archive=archive))
    prev = previous_session(today)
    system, ctx = build_context(engine, today, now)
    assert ctx.guard is not None
    own = client is None
    try:
        client = client if client is not None else connect(cfg)
    except BrokerDown as err:
        with engine.begin() as conn:
            K.raise_alert(conn, account, "urgente", "broker_caido",
                          f"{err}; reintento en la siguiente ventana", now)  # fmt: skip
        return Waiting(str(err))
    try:
        isins = {system.instruments[c]: isin for c, iid in ctx.ids.items()
                 if (isin := ctx.market.info[iid].isin_on(today))}  # fmt: skip
        with engine.connect() as conn:
            try:
                offset = (measured_offset(load(conn, account, now), archive, cfg,
                                          _repaso_cash(conn, now, ctx))
                          if cfg.virtual else None)  # fmt: skip
            except F.FlexError as err:  # sin colchón no hay conciliación: no sale nada, y se
                msg = f"envío sin salir: sin el extracto del primer día de la subcuenta ({err})"
                with engine.begin() as c2:  # avisa (antes solo quedaba en el registro de Dagster)
                    K.raise_alert_once(c2, account, "urgente", "envio_bloqueado", msg, now)
                return Waiting(msg)
            broker = IbkrBroker(client, cfg, list(system.instruments.values()), archive=archive,
                                isins=isins, cash_offset=offset, session=today)  # fmt: skip
            out = submit_plan(conn, account, system, broker, ctx.market, ctx.ids, today, prev, now,
                              ctx.guard, ctx.tax_cfg, durable=conn.commit,
                              known_by=now)  # fmt: skip
            conn.commit()
        return out
    finally:
        if own:
            client.disconnect()
