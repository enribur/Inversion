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
ficticio grande (1.000.000 EUR). El sistema opera dentro una subcuenta con las aportaciones del
titular de la sombra (100 € al inicio, 250 €/mes) y el IRPF desde la cuenta, como el motor
validado: son flujos VIRTUALES (en el libro, no en el bróker). La caja del bróker se concilia
restándole el colchón y sumándole esos flujos (`virtual_offset`); las posiciones, tal cual (el
sistema es el único que opera la cuenta). Sin subcuenta, las aportaciones son las que IBKR registra.

Diferencias con la sombra, declaradas:
- Las operaciones corporativas (splits) no se apuntan solas: si ocurre una, el extracto no cuadra
  con el libro, la conciliación congela y el titular la revisa. Con ETFs de acumulación es raro.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa

from inversion.broker import flex as F
from inversion.broker.ibkr import IbkrBroker, connect, load_ibkr_config
from inversion.calendar.exchanges import is_session, previous_session
from inversion.db.schema import risk_decision
from inversion.guard import killswitch as K
from inversion.portfolio.ledger import Event, Kind, append, load
from inversion.runtime.context import build_context
from inversion.runtime.daily import DayOutcome, run_day
from inversion.runtime.shadow import INITIAL, MONTHLY
from inversion.runtime.submit import BrokerDown, SubmitOutcome, submit_plan
from inversion.runtime.twin import owner_flows

ACCOUNT = "ibkr_paper"
VIRTUAL_REFS = (
    "aportacion-",
    "irpf-",
)  # flujos del titular de la subcuenta virtual (twin.owner_flows)


def is_virtual(e: Event) -> bool:
    return e.kind in (Kind.APORTACION, Kind.IMPUESTO) and e.ref.startswith(VIRTUAL_REFS)


def virtual_offset(events: list[Event], cushion: float) -> Any:
    """(fecha) → lo que la caja del bróker tiene de más sobre la del libro: el colchón ficticio
    menos los flujos virtuales con fecha valor hasta esa fecha."""

    def offset(day: Any) -> float:
        return cushion - sum(e.cash_eur for e in events if is_virtual(e) and e.valid_from <= day)

    return offset


@dataclass(frozen=True)
class Waiting:
    """Sin trabajo todavía (o hoy): no es un fallo."""

    reason: str


@dataclass(frozen=True)
class Imported:
    day: Any
    events: int
    outcome: DayOutcome


def morning(engine: sa.Engine, now: datetime, account: str = ACCOUNT,
            fetch: Callable[[], bytes] = F.fetch, archive: F.FlexArchive | None = None,
            last_try: bool = False) -> Imported | Waiting:  # fmt: skip
    today = now.astimezone(UTC).date()
    if not is_session(today):
        return Waiting(f"{today}: sin sesión")
    day = previous_session(today)
    with engine.connect() as conn:
        done = conn.execute(sa.select(sa.func.count()).where(
            risk_decision.c.account == account, risk_decision.c.day == day)).scalar()  # fmt: skip
    if done:
        return Waiting(f"{day}: extracto ya importado y día decidido")
    cfg = load_ibkr_config()
    archive = archive or F.default_archive()

    def alert(msg: str) -> Waiting:
        with engine.begin() as conn:
            K.raise_alert(conn, account, "urgente", "flex", msg, now)
        return Waiting(msg)

    try:
        data = fetch()
        st = F.parse(data, cfg.allowed_prefixes)
    except (BrokerDown, F.FlexUnsupported) as err:
        return alert(f"extracto Flex del {day}: {err}") if last_try else Waiting(str(err))
    if st.to_date != day:
        why = f"el extracto Flex disponible es del {st.to_date}, no del {day}"
        return alert(why + ": sin decisión hoy") if last_try else Waiting(why)
    archive.save(data, cfg.allowed_prefixes)
    system, ctx = build_context(engine, today, now)
    isin_of = {iid: ctx.market.info[iid].isin_on(day) for iid in ctx.ids.values()}
    try:
        events = F.to_events(st, account, F.instrument_map(st, isin_of), now, cfg.currency)
    except (ValueError, F.FlexUnsupported) as err:
        return alert(f"extracto Flex del {day} sin apuntar: {err}; revisión manual")
    if cfg.virtual_cushion > 0 and any(e.kind == Kind.APORTACION for e in events):
        # Con subcuenta virtual, un ingreso real (p. ej., el saldo ficticio inicial de la cuenta
        # paper) es del colchón, no del sistema: apuntarlo le haría invertirlo.
        return alert(f"extracto Flex del {day} con un ingreso en la cuenta paper de subcuenta "
                     "virtual; revisión manual")  # fmt: skip
    with engine.begin() as conn:
        try:
            n = append(conn, events, ctx.tax_cfg)
        except ValueError as err:  # libro irreproducible o un movimiento ya apuntado distinto
            K.freeze(conn, account, f"importación Flex del {day} rechazada: {err}", now)
            return Waiting(f"importación rechazada: {err}")
        if cfg.virtual_cushion > 0:  # flujos del titular de la subcuenta, como en la sombra
            known = load(conn, account, now)
            first = min((e.valid_from for e in known), default=day)
            prev = previous_session(day) if known and previous_session(day) >= first else None
            n += len(owner_flows(conn, account, ctx, day, prev, first.year, INITIAL, MONTHLY))
        out = run_day(conn, account, system, ctx, day, clock=now, known_by=now)
    return Imported(day, n, out)


def submit_window(engine: sa.Engine, now: datetime, account: str = ACCOUNT,
                  client: Any = None, archive: F.FlexArchive | None = None,
                  ) -> SubmitOutcome | Waiting:  # fmt: skip
    today = now.astimezone(UTC).date()
    if not is_session(today):
        return Waiting(f"{today}: sin sesión")
    prev = previous_session(today)
    cfg = load_ibkr_config()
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
            offset = (virtual_offset(load(conn, account, now), cfg.virtual_cushion)
                      if cfg.virtual_cushion > 0 else None)  # fmt: skip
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
