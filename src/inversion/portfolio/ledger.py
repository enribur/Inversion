"""Libro de movimientos de la cartera y su estado a una fecha (hito 2.1).

El libro solo admite altas (tabla `portfolio_event`, disparador en PostgreSQL). El estado (caja,
posiciones, lotes FIFO e IRPF con la regla de los dos meses) se RECONSTRUYE reproduciendo los
movimientos conocidos hasta `as_of` (`known_at ≤ as_of`): nunca usa lo que el sistema aún no sabía.
Reutiliza el `TaxBook` del backtester, así que la fiscalidad es la misma que la de los backtests.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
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
    ANULACION = "anulacion"  # anula el movimiento `reverses` (el libro solo admite altas)


# Hora sintética para los movimientos sin hora de ejecución: la operación corporativa a la apertura,
# después el dinero que entra (aportaciones y dividendos cobrados, que pueden pagar compras de ese
# día), las ventas antes que las compras (como el motor y la regla de los dos meses) y los cargos al
# final. Una ejecución real del bróker lleva su hora (`executed_at`) y se ordena por ella.
_SYNTHETIC = {Kind.SPLIT: time(0, 0), Kind.APORTACION: time(0, 1), Kind.DIVIDENDO: time(0, 2),
              Kind.VENTA: time(0, 3), Kind.COMPRA: time(0, 4), Kind.COMISION: time(23, 58),
              Kind.IMPUESTO: time(23, 59), Kind.ANULACION: time(0, 0)}  # fmt: skip
EPS = 1e-9


def order_ref_of(ref: str) -> str:
    """La orden del sistema de un movimiento: una ejecución del bróker lleva la referencia de bróker
    «<order_ref>@<día>» (una por subasta, hito 2.5); el gemelo, la `order_ref` sin más."""
    return ref.split("@", 1)[0]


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
    executed_at: datetime | None = None  # hora de ejecución (con zona); ordena el día
    reverses: str | None = None  # ANULACION: `ref` del movimiento anulado

    def sort_key(self) -> tuple[date, datetime, str]:
        at = self.executed_at or datetime.combine(self.valid_from, _SYNTHETIC[self.kind], UTC)
        return (self.valid_from, at.astimezone(UTC), self.ref)

    def economic(self) -> tuple[object, ...]:
        """Lo que define el movimiento (sin `known_at` ni la nota): recargar la misma ejecución
        más tarde no es un cambio."""
        return (self.account, self.ref, self.kind, self.valid_from, self.instrument_id, self.qty,
                self.cash_eur, self.fee_eur, self.withheld_eur, self.domestic, self.executed_at,
                self.reverses)  # fmt: skip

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
        # En una venta manda el importe bruto (neto + gastos): una venta pequeña con comisión
        # mayor que el importe deja el neto en negativo y es real (IBKR la apunta así; hallado
        # con extractos aleatorios, 2026-12-16).
        signed = self.cash_eur + self.fee_eur if self.kind == Kind.VENTA else self.cash_eur
        if sign is not None and signed * sign < 0:
            raise ValueError(f"{self.ref}: {self.kind} con efecto en caja de signo erróneo")
        if self.kind == Kind.DIVIDENDO and self.domestic is None:
            raise ValueError(f"{self.ref}: dividendo sin indicar si es nacional")
        if self.fee_eur < 0 or self.withheld_eur < 0:
            raise ValueError(f"{self.ref}: gastos y retenciones van en positivo")
        for name in ("known_at", "executed_at"):
            v = getattr(self, name)
            if v is not None and v.tzinfo is None:
                raise ValueError(f"{self.ref}: {name} sin zona horaria")
        if (self.kind == Kind.ANULACION) != (self.reverses is not None):
            raise ValueError(f"{self.ref}: una anulación (y solo ella) indica qué anula")
        if self.kind == Kind.ANULACION and self.cash_eur != 0:
            raise ValueError(f"{self.ref}: la anulación no mueve caja; deshace el original")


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
    """Orden de aplicación determinista (fecha valor, hora, `ref`), sin los anulados ni las
    anulaciones: el FIFO y el IRPF no dependen del orden en que la base devuelve las filas."""
    evs = list(events)
    gone = {e.reverses for e in evs if e.kind == Kind.ANULACION}
    return sorted((e for e in evs if e.kind != Kind.ANULACION and e.ref not in gone),
                  key=Event.sort_key)  # fmt: skip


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
        treaty = 1.0 if e.domestic else state.tax.cfg.limite_convenio
        state.tax.add_income(e.valid_from, e.cash_eur + e.withheld_eur, e.withheld_eur, e.domestic,
                             treaty)  # fmt: skip
    state.cash += e.cash_eur
    # Una comisión suelta es todo gasto (su caja); en compras y ventas el gasto es `fee_eur`.
    state.fees += -e.cash_eur if e.kind == Kind.COMISION else e.fee_eur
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


def append(conn: sa.Connection, events: Sequence[Event], tax_cfg: TaxConfig) -> int:
    """Da de alta los movimientos nuevos, en la misma transacción que `conn`.

    - Los que ya existen (misma cuenta y `ref`) se ignoran si son económicamente idénticos, aunque
      se conozcan en otro momento, y fallan si difieren.
    - Antes de insertar se REPRODUCE el libro completo con los nuevos: si quedara irreproducible
      (venta sin títulos, descubierto, anulación de algo que no existe), no se inserta nada. Un
      libro solo de altas no se puede reparar después, así que se impide antes.
    - Para corregir, se da de alta una ANULACION del movimiento erróneo y, si hace falta, el bueno.

    Devuelve el número de altas."""
    if not events:
        return 0
    accounts = {e.account for e in events}
    if len(accounts) != 1:
        raise ValueError("un alta por cuenta")
    account = next(iter(accounts))
    rows = conn.execute(sa.select(portfolio_event).where(
        portfolio_event.c.account == account)).mappings().all()  # fmt: skip
    book = {r["ref"]: _from_row(r) for r in rows}
    new = []
    for e in events:
        old = book.get(e.ref)
        if old is None:
            new.append(e)
            book[e.ref] = e
        elif old.economic() != e.economic():
            raise ValueError(f"{e.ref}: ya existe con otros datos; anúlelo y dé de alta el bueno")
    for e in new:
        if e.kind == Kind.ANULACION and (
            e.reverses not in book
            or e.reverses == e.ref
            or book[str(e.reverses)].kind == Kind.ANULACION
        ):
            raise ValueError(f"{e.ref}: anula {e.reverses}, que no existe o no se puede anular")
    if not new:
        return 0
    replay(book.values(), tax_cfg)  # falla (y no inserta) si el libro quedara irreproducible
    conn.execute(portfolio_event.insert(), [_to_row(e) for e in new])
    return len(new)


def load(conn: sa.Connection, account: str, as_of: datetime) -> list[Event]:
    """El libro vigente de la cuenta conocido hasta `as_of`, en orden determinista: SIN los
    movimientos anulados ni las anulaciones (si la anulación se conoció después de `as_of`, el
    original sigue: punto en el tiempo). Todo lector del libro (caja, impuestos, órdenes
    ejecutadas, colchón, resúmenes) ve así lo mismo que `replay`; antes cada uno tenía que
    acordarse de filtrar y varios no lo hacían (2026-12-16). Con las anulaciones: `load_all`."""
    return ordered(load_all(conn, account, as_of))


def load_all(conn: sa.Connection, account: str, as_of: datetime) -> list[Event]:
    """Todas las filas conocidas hasta `as_of`, anulaciones y anulados incluidos (auditoría)."""
    rows = conn.execute(sa.select(portfolio_event).where(
        portfolio_event.c.account == account,
        portfolio_event.c.known_at <= as_of)).mappings().all()  # fmt: skip
    return sorted((_from_row(r) for r in rows), key=Event.sort_key)


def _to_row(e: Event) -> dict[str, object]:
    return {"account": e.account, "ref": e.ref, "kind": e.kind.value, "valid_from": e.valid_from,
            "known_at": e.known_at, "instrument_id": e.instrument_id, "qty": e.qty,
            "cash_eur": e.cash_eur, "fee_eur": e.fee_eur, "withheld_eur": e.withheld_eur,
            "domestic": e.domestic, "note": e.note, "executed_at": e.executed_at,
            "reverses": e.reverses}  # fmt: skip


def _utc(v: datetime | None) -> datetime | None:
    """SQLite pierde la zona: se guardó en UTC."""
    return v.replace(tzinfo=UTC) if v is not None and v.tzinfo is None else v


def _from_row(r: sa.RowMapping) -> Event:
    known = _utc(r["known_at"])
    assert known is not None
    return Event(account=r["account"], ref=r["ref"], kind=Kind(r["kind"]),
                 valid_from=r["valid_from"], known_at=known, cash_eur=float(r["cash_eur"]),
                 instrument_id=r["instrument_id"], qty=float(r["qty"]),
                 fee_eur=float(r["fee_eur"]), withheld_eur=float(r["withheld_eur"]),
                 domestic=r["domestic"], note=r["note"], executed_at=_utc(r["executed_at"]),
                 reverses=r["reverses"])  # fmt: skip
