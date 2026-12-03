"""Libro de movimientos de la cartera y su estado a una fecha (hito 2.1).

El libro solo admite altas (tabla `portfolio_event`, disparador en PostgreSQL). El estado (caja,
posiciones, lotes FIFO e IRPF con la regla de los dos meses) se RECONSTRUYE reproduciendo los
movimientos conocidos hasta `as_of` (`known_at ≤ as_of`): nunca usa lo que el sistema aún no sabía.
Reutiliza el `TaxBook` del backtester, así que la fiscalidad es la misma que la de los backtests.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum

import sqlalchemy as sa

from inversion.backtest.config import TaxConfig
from inversion.backtest.tax import TaxBook
from inversion.db.schema import portfolio_event


class Kind(StrEnum):
    APORTACION = "aportacion"  # cash_eur > 0: dinero del titular (flujo externo)
    COMPRA = "compra"  # qty > 0 títulos; cash_eur < 0, con gastos
    VENTA = "venta"  # qty > 0 títulos vendidos; cash_eur > 0, neto de gastos
    DIVIDENDO = "dividendo"  # cash_eur neto de retención; withheld_eur, la retención
    COMISION = "comision"  # gasto sin posición (p. ej., mínimo mensual); cash_eur < 0
    IMPUESTO = "impuesto"  # IRPF pagado desde la cuenta; cash_eur < 0
    SPLIT = "split"  # qty = factor (2 = cada título pasa a ser dos)


# Orden dentro de un mismo día: la operación corporativa a la apertura, después el dinero que
# entra, las ventas antes que las compras (como el motor y la regla de los dos meses) y los cargos
# al final.
_ORDER = {k: i for i, k in enumerate(
    [Kind.SPLIT, Kind.APORTACION, Kind.VENTA, Kind.COMPRA, Kind.DIVIDENDO, Kind.COMISION,
     Kind.IMPUESTO])}  # fmt: skip
EPS = 1e-9


@dataclass(frozen=True)
class Event:
    account: str
    ref: str  # único por cuenta (id de ejecución del bróker): recargar no duplica
    kind: Kind
    valid_from: date
    known_at: datetime
    cash_eur: float
    instrument_id: int | None = None
    qty: float = 0.0
    fee_eur: float = 0.0
    withheld_eur: float = 0.0
    domestic: bool | None = None
    note: str | None = None

    def economic(self) -> tuple[object, ...]:
        """Lo que define el movimiento (sin `known_at` ni la nota): recargar la misma ejecución
        más tarde no es un cambio."""
        return (self.account, self.ref, self.kind, self.valid_from, self.instrument_id, self.qty,
                self.cash_eur, self.fee_eur, self.withheld_eur, self.domestic)  # fmt: skip

    def __post_init__(self) -> None:
        # Importes al céntimo y títulos a 8 decimales (lo que guarda la base de datos, Numeric):
        # lo que se compara y se reconcilia es exactamente lo almacenado.
        for name in ("cash_eur", "fee_eur", "withheld_eur"):
            object.__setattr__(self, name, round(float(getattr(self, name)), 2) + 0.0)
        object.__setattr__(self, "qty", round(float(self.qty), 8) + 0.0)
        needs_instrument = self.kind in (Kind.COMPRA, Kind.VENTA, Kind.DIVIDENDO, Kind.SPLIT)
        if needs_instrument and self.instrument_id is None:
            raise ValueError(f"{self.ref}: {self.kind} sin instrumento")
        if self.kind in (Kind.COMPRA, Kind.VENTA, Kind.SPLIT) and self.qty <= 0:
            raise ValueError(f"{self.ref}: {self.kind} con cantidad {self.qty}")
        signs = {Kind.APORTACION: 1, Kind.COMPRA: -1, Kind.VENTA: 1, Kind.COMISION: -1,
                 Kind.IMPUESTO: -1}  # fmt: skip
        sign = signs.get(self.kind)
        if sign is not None and self.cash_eur * sign < 0:
            raise ValueError(f"{self.ref}: {self.kind} con efecto en caja de signo erróneo")
        if self.kind == Kind.DIVIDENDO and self.domestic is None:
            raise ValueError(f"{self.ref}: dividendo sin indicar si es nacional")


@dataclass
class State:
    """Estado de la cartera tras reproducir los movimientos."""

    tax: TaxBook
    cash: float = 0.0
    contributed: float = 0.0
    fees: float = 0.0
    taxes_paid: float = 0.0
    applied: list[str] = field(default_factory=list)

    def positions(self) -> dict[int, float]:
        return {iid: q for iid in self.tax.lots if (q := self.tax.qty(iid)) > EPS}


def ordered(events: Iterable[Event]) -> list[Event]:
    return sorted(events, key=lambda e: (e.valid_from, _ORDER[e.kind]))


def apply(state: State, e: Event) -> None:
    """Aplica un movimiento. Un descubierto o una venta sin títulos es un error de datos: falla."""
    if e.kind == Kind.SPLIT:
        assert e.instrument_id is not None
        state.tax.apply_split(e.instrument_id, e.qty)
    elif e.kind == Kind.COMPRA:
        assert e.instrument_id is not None
        state.tax.buy(e.instrument_id, e.valid_from, e.qty, -e.cash_eur)
    elif e.kind == Kind.VENTA:
        assert e.instrument_id is not None
        state.tax.sell(e.instrument_id, e.valid_from, e.qty, e.cash_eur)
    elif e.kind == Kind.DIVIDENDO:
        assert e.domestic is not None
        state.tax.add_income(e.valid_from, e.cash_eur + e.withheld_eur, e.withheld_eur, e.domestic)
    state.cash += e.cash_eur
    state.fees += e.fee_eur + (-e.cash_eur if e.kind == Kind.COMISION else 0.0)
    if e.kind == Kind.APORTACION:
        state.contributed += e.cash_eur
    elif e.kind == Kind.IMPUESTO:
        state.taxes_paid += -e.cash_eur
    if state.cash < -0.005:
        raise ValueError(f"{e.ref}: descubierto de {state.cash:.2f} € tras {e.kind} del "
                         f"{e.valid_from}")  # fmt: skip
    state.applied.append(e.ref)


def replay(events: Iterable[Event], tax_cfg: TaxConfig, until: date | None = None) -> State:
    """Estado tras los movimientos con fecha valor ≤ `until` (todos si None), en orden."""
    state = State(TaxBook(tax_cfg))
    for e in ordered(events):
        if until is not None and e.valid_from > until:
            break
        apply(state, e)
    return state


# --- Base de datos ------------------------------------------------------------------------------


def append(conn: sa.Connection, events: Sequence[Event]) -> int:
    """Da de alta los movimientos nuevos. Los que ya existen (misma cuenta y `ref`) se ignoran si
    son económicamente idénticos, aunque se conozcan en otro momento, y fallan si difieren (una
    corrección es un movimiento nuevo). Devuelve el número de altas."""
    if not events:
        return 0
    accounts = {e.account for e in events}
    rows = conn.execute(sa.select(portfolio_event).where(
        portfolio_event.c.account.in_(accounts),
        portfolio_event.c.ref.in_([e.ref for e in events]))).mappings().all()  # fmt: skip
    existing = {(r["account"], r["ref"]): _from_row(r) for r in rows}
    new = []
    for e in events:
        old = existing.get((e.account, e.ref))
        if old is None:
            new.append(e)
            existing[(e.account, e.ref)] = e
        elif old.economic() != e.economic():
            raise ValueError(f"{e.ref}: ya existe con otros datos; corrija con un movimiento nuevo")
    if new:
        conn.execute(portfolio_event.insert(), [_to_row(e) for e in new])
    return len(new)


def load(conn: sa.Connection, account: str, as_of: datetime) -> list[Event]:
    """Movimientos de la cuenta conocidos hasta `as_of`, en orden de aplicación."""
    rows = conn.execute(sa.select(portfolio_event).where(
        portfolio_event.c.account == account,
        portfolio_event.c.known_at <= as_of)).mappings().all()  # fmt: skip
    return ordered(_from_row(r) for r in rows)


def _to_row(e: Event) -> dict[str, object]:
    return {"account": e.account, "ref": e.ref, "kind": e.kind.value, "valid_from": e.valid_from,
            "known_at": e.known_at, "instrument_id": e.instrument_id, "qty": e.qty,
            "cash_eur": e.cash_eur, "fee_eur": e.fee_eur, "withheld_eur": e.withheld_eur,
            "domestic": e.domestic, "note": e.note}  # fmt: skip


def _from_row(r: sa.RowMapping) -> Event:
    known = r["known_at"]
    if known.tzinfo is None:  # SQLite pierde la zona: se guardó en UTC
        from datetime import UTC

        known = known.replace(tzinfo=UTC)
    return Event(account=r["account"], ref=r["ref"], kind=Kind(r["kind"]),
                 valid_from=r["valid_from"], known_at=known, cash_eur=float(r["cash_eur"]),
                 instrument_id=r["instrument_id"], qty=float(r["qty"]),
                 fee_eur=float(r["fee_eur"]), withheld_eur=float(r["withheld_eur"]),
                 domestic=r["domestic"], note=r["note"])  # fmt: skip
