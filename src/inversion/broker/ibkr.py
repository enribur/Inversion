"""Adaptador de IBKR (hito 2.5): la interfaz `Broker` del envío sobre la API de IB Gateway.

- Órdenes a la subasta de cierre con límite (LOC, del día), con `orderRef` = referencia de bróker
  del sistema («<order_ref>@<día>»), el límite redondeado al tick de la bolsa hacia el cierre.
- Solo cuentas paper (`cuentas_permitidas`); cualquier otra, sin conexión o sin sesión iniciada
  (2FA sin confirmar): `BrokerDown` y el envío se abstiene con alerta. Nunca se reintenta en bucle
  ni se intenta saltar la autenticación: la sesión la inicia el titular en IB Gateway.
- Las ejecuciones entran en el libro con `ref` = `orderRef` (contrato con el envío: el envío
  reconoce la orden por `ledger.order_ref_of`); las parciales de una misma subasta se agregan.
- El extracto de cierre (Flex) está pendiente: `statement` se abstiene hasta implementarlo.

`IbClient` es la parte de `ib_async.IB` que se usa: los tests la sustituyen por un IBKR falso.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import yaml

from inversion.core.config import config_dir
from inversion.portfolio.ledger import Event, Kind
from inversion.runtime.submit import Ack, BrokerDown, BrokerSnapshot

MARKET_TZ = ZoneInfo("Europe/Madrid")  # XETRA y Madrid: la fecha de la sesión
DEAD = frozenset({"Cancelled", "ApiCancelled", "Inactive"})


@dataclass(frozen=True)
class IbkrConfig:
    host: str
    port: int
    client_id: int
    timeout_s: float
    wait_s: float
    allowed_prefixes: tuple[str, ...]
    currency: str
    exchanges: dict[str, str]


def load_ibkr_config(path: Path | None = None) -> IbkrConfig:
    raw = yaml.safe_load((path or config_dir() / "ibkr.yaml").read_text(encoding="utf-8"))
    if raw["host"] not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("IBKR: solo se admite la API local")
    return IbkrConfig(str(raw["host"]), int(raw["port"]), int(raw["client_id"]),
                      float(raw["timeout_s"]), float(raw["espera_estado_s"]),
                      tuple(str(p) for p in raw["cuentas_permitidas"]), str(raw["divisa"]),
                      {str(k): str(v) for k, v in raw["bolsas"].items()})  # fmt: skip


class IbClient(Protocol):
    def isConnected(self) -> bool: ...
    def managedAccounts(self) -> list[str]: ...
    def positions(self, account: str = "") -> list[Any]: ...
    def accountValues(self, account: str = "") -> list[Any]: ...
    def qualifyContracts(self, *contracts: Any) -> list[Any]: ...
    def reqContractDetails(self, contract: Any) -> list[Any]: ...
    def reqMarketRule(self, marketRuleId: int) -> Any: ...
    def placeOrder(self, contract: Any, order: Any) -> Any: ...
    def trades(self) -> list[Any]: ...
    def reqCompletedOrders(self, apiOnly: bool) -> list[Any]: ...
    def reqExecutions(self, execFilter: Any = None) -> list[Any]: ...
    def sleep(self, secs: float) -> None: ...


def round_to_tick(price: float, side: int, increments: Sequence[tuple[float, float]]) -> float:
    """Redondea al tick de la bolsa HACIA EL CIERRE (compra: abajo; venta: arriba), para no salir
    del collar del verificador. `increments`: [(desde, incremento)] de la regla de mercado."""
    if not increments:
        raise ValueError("sin tabla de ticks")
    inc = Decimal(str(sorted((lo, i) for lo, i in increments if lo <= price)[-1][1]))
    q = (Decimal(str(price)) / inc).quantize(Decimal(1), ROUND_FLOOR if side > 0 else ROUND_CEILING)
    return float(q * inc)


def _stock(symbol: str, exchanges: Mapping[str, str], currency: str) -> Any:
    from ib_async import Stock

    ticker, _, suffix = symbol.rpartition(".")
    if suffix not in exchanges:
        raise ValueError(f"{symbol}: bolsa sin correspondencia en IBKR")
    return Stock(ticker, exchanges[suffix], currency)


@dataclass
class IbkrBroker:
    client: IbClient
    cfg: IbkrConfig
    symbols: Sequence[str]  # los del sistema (config/sistema_fase1.yaml)
    make_contract: Any = None  # (símbolo) → contrato sin cualificar; por defecto, ib_async.Stock
    _contracts: dict[str, Any] = field(default_factory=dict)
    _ticks: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    _account: str | None = None

    # --- sesión -------------------------------------------------------------------------------
    def _ready(self) -> str:
        if not self.client.isConnected():
            raise BrokerDown("IB Gateway sin conexión o sin sesión iniciada (2FA pendiente)")
        accts = list(self.client.managedAccounts())
        if not accts:
            raise BrokerDown("IB Gateway sin cuenta: sesión sin confirmar")
        bad = [a for a in accts if not a.startswith(self.cfg.allowed_prefixes)]
        if bad or len(accts) != 1:
            raise BrokerDown("cuenta no permitida o ambigua: solo una cuenta paper hasta la Fase 5")
        self._account = accts[0]
        return accts[0]

    def _contract(self, symbol: str) -> Any:
        if symbol not in self._contracts:
            make = self.make_contract or (
                lambda s: _stock(s, self.cfg.exchanges, self.cfg.currency)
            )
            got = [c for c in self.client.qualifyContracts(make(symbol)) if getattr(c, "conId", 0)]
            if len(got) != 1:
                raise BrokerDown(f"{symbol}: contrato no identificado en IBKR ({len(got)})")
            self._contracts[symbol] = got[0]
        return self._contracts[symbol]

    def _tick_table(self, symbol: str) -> list[tuple[float, float]]:
        if symbol not in self._ticks:
            det = self.client.reqContractDetails(self._contract(symbol))
            if len(det) != 1:
                raise BrokerDown(f"{symbol}: sin detalle del contrato")
            exch = self._contract(symbol).exchange
            ids = str(det[0].marketRuleIds).split(",")
            venues = str(det[0].validExchanges).split(",")
            rule = ids[venues.index(exch)] if exch in venues and len(ids) == len(venues) else ids[0]
            incs = self.client.reqMarketRule(int(rule)) or []
            self._ticks[symbol] = [(float(p.lowEdge), float(p.increment)) for p in incs]
            if not self._ticks[symbol]:
                raise BrokerDown(f"{symbol}: sin tabla de ticks")
        return self._ticks[symbol]

    def _symbol_of(self, contract: Any) -> str:
        for s in self.symbols:
            if self._contract(s).conId == contract.conId:
                return s
        return f"IB:{contract.conId}"  # posición ajena al sistema: la conciliación la señala

    # --- interfaz Broker ----------------------------------------------------------------------
    def snapshot(self) -> BrokerSnapshot:
        acct = self._ready()
        pos: dict[str, float] = {}
        for p in self.client.positions(acct):
            if float(p.position) != 0:
                pos[self._symbol_of(p.contract)] = float(p.position)
        cash = {v.currency: float(v.value) for v in self.client.accountValues(acct)
                if v.tag == "CashBalance" and v.currency not in ("BASE", "")}  # fmt: skip
        other = {c: x for c, x in cash.items() if c != self.cfg.currency and abs(x) > 0.005}
        if other:
            raise BrokerDown(f"caja en otra divisa ({sorted(other)}): el sistema solo opera en EUR")
        if self.cfg.currency not in cash:
            raise BrokerDown("sin saldo en EUR en la foto de la cuenta")
        return BrokerSnapshot(pos, cash[self.cfg.currency])

    def statement(self, day: date) -> BrokerSnapshot:
        raise BrokerDown("extracto Flex de IBKR pendiente (2.5, con la cuenta): sin conciliación "
                         "no se envía")  # fmt: skip

    def find(self, order_ref: str) -> Ack | None:
        self._ready()
        trades = [*self.client.trades(), *self.client.reqCompletedOrders(True)]
        mine = [t for t in trades if t.order.orderRef == order_ref]
        if not mine:
            return None
        t = mine[-1]
        filled = float(getattr(t.orderStatus, "filled", 0) or 0)
        if t.orderStatus.status in DEAD and filled <= 0:
            return Ack("rechazada", str(t.order.permId or t.order.orderId), t.orderStatus.status)
        return Ack("enviada", str(t.order.permId or t.order.orderId))

    def submit(self, order: Mapping[str, Any]) -> Ack:
        from ib_async import Order

        acct = self._ready()
        if order.get("tif") != "LOC":
            return Ack("rechazada", None, "solo órdenes a la subasta de cierre con límite (2.7d)")
        qty = float(order["qty"])
        if qty <= 0 or qty != int(qty):
            return Ack("rechazada", None, f"títulos no enteros: {qty}")
        sym, side = str(order["symbol"]), int(order["side"])
        contract = self._contract(sym)
        if contract.currency != self.cfg.currency:
            return Ack("rechazada", None, f"{sym} cotiza en {contract.currency}, no en EUR")
        limit = round_to_tick(float(order["limit_eur"]), side, self._tick_table(sym))
        ib_order = Order(action="BUY" if side > 0 else "SELL", totalQuantity=int(qty),
                         orderType="LOC", lmtPrice=limit, tif="DAY", account=acct,
                         orderRef=str(order.get("broker_ref", order["ref"])), transmit=True,
                         outsideRth=False)  # fmt: skip
        trade = self.client.placeOrder(contract, ib_order)
        self.client.sleep(self.cfg.wait_s)
        st = trade.orderStatus.status
        bid = str(trade.order.permId or trade.order.orderId)
        if st in DEAD:
            msg = trade.log[-1].message if getattr(trade, "log", None) else st
            return Ack("rechazada", bid, f"IBKR: {msg}")
        return Ack("enviada", bid, f"LOC límite {limit}")


def fills_to_events(fills: Iterable[Any], account: str, iid_of: Mapping[int, int],
                    known_at: datetime, currency: str = "EUR") -> list[Event]:  # fmt: skip
    """Ejecuciones de IBKR → movimientos del libro: una por `orderRef` (subasta de un día), con las
    parciales agregadas, títulos, importe neto y comisión reales. `iid_of`: conId → instrument_id.
    Una ejecución sin `orderRef` del sistema, de un contrato ajeno o en otra divisa se rechaza (la
    conciliación no debe tapar nada)."""
    groups: dict[str, list[Any]] = defaultdict(list)
    for f in fills:
        ref = str(f.execution.orderRef or "")
        if "@" not in ref:
            raise ValueError(f"ejecución {f.execution.execId} sin referencia del sistema")
        groups[ref].append(f)
    out = []
    for ref, fs in sorted(groups.items()):
        sides = {f.execution.side for f in fs}
        cons = {f.contract.conId for f in fs}
        if len(sides) != 1 or len(cons) != 1:
            raise ValueError(f"{ref}: ejecuciones incoherentes")
        con = cons.pop()
        if con not in iid_of:
            raise ValueError(f"{ref}: contrato {con} ajeno al sistema")
        if any(f.contract.currency != currency or
               (f.commissionReport.currency or currency) != currency for f in fs):  # fmt: skip
            raise ValueError(f"{ref}: ejecución o comisión fuera de {currency}")
        qty = sum(float(f.execution.shares) for f in fs)
        gross = sum(float(f.execution.shares) * float(f.execution.price) for f in fs)
        fee = sum(float(f.commissionReport.commission or 0.0) for f in fs)
        at = max(f.execution.time for f in fs)
        at = at if at.tzinfo else at.replace(tzinfo=UTC)
        buy = sides.pop() == "BOT"
        out.append(
            Event(
                account,
                ref,
                Kind.COMPRA if buy else Kind.VENTA,
                at.astimezone(MARKET_TZ).date(),
                known_at,
                round(-(gross + fee) if buy else gross - fee, 2),
                iid_of[con],
                qty,
                fee_eur=round(fee, 2),
                executed_at=at,
                note="IBKR " + ",".join(sorted(str(f.execution.execId) for f in fs)),
            )
        )
    return out


def connect(cfg: IbkrConfig, readonly: bool = False) -> Any:
    """Una conexión a IB Gateway (sin reintentos: si falla, abstención y se reintenta en la
    siguiente ventana del envío)."""
    from ib_async import IB

    ib = IB()
    try:
        ib.connect(cfg.host, cfg.port, clientId=cfg.client_id, timeout=cfg.timeout_s,
                   readonly=readonly)  # fmt: skip
    except Exception as err:
        raise BrokerDown(f"sin conexión con IB Gateway en {cfg.host}:{cfg.port}: "
                         f"{type(err).__name__}") from err  # fmt: skip
    return ib
