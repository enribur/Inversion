"""Adaptador de IBKR (hito 2.5): la interfaz `Broker` del envío sobre la API de IB Gateway.

- Órdenes limitadas del día en sesión (LMT, DAY), con `orderRef` = referencia de bróker del sistema
  («<order_ref>@<día>»), el límite redondeado al tick de la bolsa hacia el cierre. IBKR no admite
  por la API la subasta de cierre (LOC) ni en XETRA ni en Madrid (comprobado en la cuenta paper el
  2026-12-08); el titular eligió la limitada en sesión con el mismo collar (preregistro 2.7d).
- Contratos identificados por ISIN en la bolsa del sistema (XETRA = `IBIS2` para ETF; Madrid =
  `BM`): IBKR registra algunos ETF con otro símbolo principal (p. ej., EUNL como IWDA).
- Subcuenta virtual (`subcuenta_virtual`): la cuenta paper nace con un saldo ficticio grande; la
  caja del bróker se reduce a la del sistema restándole un desfase conocido por fecha
  (`cash_offset`), con la misma tolerancia de conciliación.
- Solo cuentas paper (`cuentas_permitidas`); cualquier otra, sin conexión o sin sesión iniciada
  (2FA sin confirmar): `BrokerDown` y el envío se abstiene con alerta. Nunca se reintenta en bucle
  ni se intenta saltar la autenticación: la sesión la inicia el titular en IB Gateway.
- Las ejecuciones entran en el libro con `ref` = `orderRef` (contrato con el envío: el envío
  reconoce la orden por `ledger.order_ref_of`); las parciales de una misma subasta se agregan.
- El extracto de cierre es el Flex archivado por la importación de la mañana (`broker.flex`).

`IbClient` es la parte de `ib_async.IB` que se usa: los tests la sustituyen por un IBKR falso.
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import yaml

from inversion.core.config import config_dir
from inversion.portfolio.ledger import Event, Kind
from inversion.runtime.submit import Ack, BrokerDown, BrokerSnapshot

MARKET_TZ = ZoneInfo("Europe/Madrid")  # XETRA y Madrid: la fecha de la sesión
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1", "host.docker.internal")
DEAD = frozenset({"Cancelled", "ApiCancelled", "Inactive"})
LIVE = frozenset({"ApiPending", "PendingSubmit", "PreSubmitted", "Submitted"})  # aún trabajando
# Lo que IBKR dice de una orden por su canal de errores (2026-12-21). Los avisos conocidos no
# impiden la orden (2161 límite cerca del mercado, 399 aviso de la orden, 10311 enrutado directo).
# Los rechazos duros la impiden aunque el estado no llegue a «Cancelled»: el 21-12 las 5 órdenes
# del repaso volvieron con 321 («API en modo solo lectura») y estado vivo, y se apuntaron como
# enviadas. Cualquier otro código sin que IBKR haya aceptado la orden también cuenta como rechazo.
WARNING_CODES = frozenset({399, 2161, 10311})
REJECT_CODES = frozenset({103, 110, 200, 201, 202, 203, 321, 322})
ACCEPTED = frozenset({"PreSubmitted", "Submitted", "Filled"})
EXTRA_WAITS = 3  # esperas adicionales de `wait_s` si IBKR no ha aceptado ni rechazado la orden


class UncertainOrder(RuntimeError):
    """IBKR no aceptó ni rechazó la orden a tiempo: pudo llegar o no. Quien envía la deja «enviando»
    (con alerta) y pregunta al bróker antes de reenviarla; nunca se da por enviada."""


ROUTE = "SMART"  # preregistro 2.7e (titular, 2026-12-09): 3-3,75 € por orden frente a 4 € directa


def smart_route(contract: Any) -> Any:
    """El contrato del sistema (identificado por ISIN en su bolsa) enviado por el enrutador SMART de
    IBKR con esa bolsa como principal. El envío directo a la bolsa cuesta 1 € más por orden y IB
    Gateway lo trata como precaución (error 10311). Solo el conId, la ruta, la bolsa principal y la
    divisa: el símbolo local es el de la bolsa (p. ej. 8PSG en XETRA frente a SGLD) y con SMART IBKR
    lo rechaza (error 478, comprobado con consultas what-if el 2026-12-09). El contrato guardado no
    cambia (posiciones y extractos se identifican por conId)."""
    from ib_async import Contract

    return Contract(conId=contract.conId, exchange=ROUTE, primaryExchange=contract.exchange,
                    currency=contract.currency)  # fmt: skip


_ESCAPED = re.compile(r"\\u([0-9a-fA-F]{4})")


def _readable(text: str) -> str:
    """IB Gateway manda los acentos escapados («enrutar\\u00e1»): se guardan legibles."""
    return _ESCAPED.sub(lambda m: chr(int(m.group(1), 16)), text)


def _why(trade: Any, errors: list[str]) -> str:
    """Por qué IBKR rechazó una orden: sus errores (código y texto), y si no llegaron, todos los
    mensajes con texto del historial de la orden y el rechazo detallado. El último mensaje solo no
    basta: el 2026-12-09 llegó vacío (un cambio de estado tras el error) y se perdió el motivo."""
    log = [_readable(str(e.message).split(", contract:")[0])
           for e in getattr(trade, "log", None) or [] if getattr(e, "message", "")]  # fmt: skip
    extra = [f"detalle: {a}"] if (a := getattr(trade, "advancedError", "")) else []
    parts = list(dict.fromkeys((errors or log) + extra))
    return "; ".join(parts)[:600] if parts else "sin motivo en la respuesta de IBKR"


# Solo cuenta paper hasta la Fase 5 (CLAUDE.md), fijado en el código y no en la configuración
# (auditoría 2026-12-08, O3): editar config/ibkr.yaml no basta para operar en real.
PAPER_PREFIXES = ("DU",)
LIVE_PORTS = frozenset({4001, 7496})  # IB Gateway y TWS de la cuenta real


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
    virtual: bool = False  # subcuenta virtual dentro de la cuenta paper (runtime.ibkr_paper)
    drill: bool = False  # simulacro de órdenes activo (runtime.ibkr_drill; pausa la subcuenta)
    drill_round: int = 1  # 1: simulacro del 2.5 (ibkr_prueba); 2: repaso (ibkr_repaso)
    drill_from: date | None = None  # el simulacro no empieza antes de esta sesión
    scale_eur: float = 0.0  # Fase 4 (D2): aportación virtual única que lleva el paper a su escala
    scale_from: date | None = None  # primera sesión en que se apunta (None: sin escala)


def load_ibkr_config(path: Path | None = None) -> IbkrConfig:
    raw = yaml.safe_load((path or config_dir() / "ibkr.yaml").read_text(encoding="utf-8"))
    # Dentro de Docker, IB Gateway del Mac es `host.docker.internal` (IBKR_HOST en el compose):
    # sigue siendo la propia máquina; cualquier otro anfitrión se rechaza.
    host = os.environ.get("IBKR_HOST") or str(raw["host"])
    if host not in LOCAL_HOSTS:
        raise ValueError("IBKR: solo se admite la API local")
    port = int(raw["port"])
    if port in LIVE_PORTS:
        raise ValueError("IBKR: puerto de la cuenta real; solo cuenta paper hasta la Fase 5")
    prefixes = tuple(str(p) for p in raw["cuentas_permitidas"])
    if not prefixes or any(not p.startswith(PAPER_PREFIXES) for p in prefixes):
        raise ValueError("IBKR: solo cuentas paper (DU…) hasta la Fase 5")
    virtual = raw.get("subcuenta_virtual") or {}
    drill = raw.get("simulacro") or {}
    return IbkrConfig(host, port, int(raw["client_id"]),
                      float(raw["timeout_s"]), float(raw["espera_estado_s"]),
                      prefixes, str(raw["divisa"]),
                      {str(k): str(v) for k, v in raw["bolsas"].items()},
                      bool(virtual.get("activa", False)),
                      bool(drill.get("activo", False)),
                      int(drill.get("ronda", 1)),
                      _as_date(drill.get("desde")),
                      float(virtual.get("escala_eur", 0.0) or 0.0),
                      _as_date(virtual.get("escala_desde")))  # fmt: skip


def _as_date(v: Any) -> date | None:
    if v is None or isinstance(v, date):
        return v
    return date.fromisoformat(str(v))


class IbClient(Protocol):
    def isConnected(self) -> bool: ...
    def managedAccounts(self) -> list[str]: ...
    def positions(self, account: str = "") -> list[Any]: ...
    def accountValues(self, account: str = "") -> list[Any]: ...
    def qualifyContracts(self, *contracts: Any) -> list[Any]: ...
    def reqContractDetails(self, contract: Any) -> list[Any]: ...
    def reqMarketRule(self, marketRuleId: int) -> Any: ...
    def placeOrder(self, contract: Any, order: Any) -> Any: ...
    def cancelOrder(self, order: Any) -> Any: ...
    def whatIfOrder(self, contract: Any, order: Any) -> Any: ...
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


def _stock(symbol: str, exchanges: Mapping[str, str], currency: str, isin: str = "") -> Any:
    from ib_async import Contract, Stock

    ticker, _, suffix = symbol.rpartition(".")
    if suffix not in exchanges:
        raise ValueError(f"{symbol}: bolsa sin correspondencia en IBKR")
    if isin:  # por ISIN en la bolsa del sistema: el símbolo de IBKR puede no ser el de la bolsa
        return Contract(secType="STK", secIdType="ISIN", secId=isin, exchange=exchanges[suffix],
                        currency=currency)  # fmt: skip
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
    archive: Any = None  # FlexArchive; por defecto, el de INVERSION_DATA_DIR
    isins: Mapping[str, str] = field(default_factory=dict)  # símbolo → ISIN (contrato por ISIN)
    cash_offset: Any = None  # (fecha) → desfase de caja de la subcuenta virtual; None: sin desfase
    session: date | None = None  # sesión del envío (desfase de la foto); por defecto, la de hoy

    # --- sesión -------------------------------------------------------------------------------
    def _ready(self) -> str:
        if not self.client.isConnected():
            raise BrokerDown("IB Gateway sin conexión o sin sesión iniciada (2FA pendiente)")
        accts = list(self.client.managedAccounts())
        if not accts:
            raise BrokerDown("IB Gateway sin cuenta: sesión sin confirmar")
        bad = [a for a in accts if not (a.startswith(self.cfg.allowed_prefixes)
                                        and a.startswith(PAPER_PREFIXES))]  # fmt: skip
        if bad or len(accts) != 1:
            raise BrokerDown("cuenta no permitida o ambigua: solo una cuenta paper hasta la Fase 5")
        self._account = accts[0]
        return accts[0]

    def _contract(self, symbol: str) -> Any:
        if symbol not in self._contracts:
            make = self.make_contract or (
                lambda s: _stock(s, self.cfg.exchanges, self.cfg.currency, self.isins.get(s, ""))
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
            if exch in venues and len(ids) == len(venues):
                rule = ids[venues.index(exch)]
            elif len(set(ids)) == 1:  # una sola regla para todas las bolsas
                rule = ids[0]
            else:  # revisión 2026-12-21: antes se tomaba la primera, quizá de otra bolsa
                raise BrokerDown(f"{symbol}: tabla de ticks ambigua para {exch} "
                                 f"({len(ids)} reglas, {len(venues)} bolsas)")  # fmt: skip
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
        values = list(self.client.accountValues(acct))
        # IBKR da la caja por divisa como «CashBalance» o, según la suscripción, «$LEDGER-…».
        tag = next((t for t in ("CashBalance", "$LEDGER-CashBalance")
                    if any(v.tag == t for v in values)), "CashBalance")  # fmt: skip
        cash = {v.currency: float(v.value) for v in values
                if v.tag == tag and v.currency not in ("BASE", "")}  # fmt: skip
        other = {c: x for c, x in cash.items() if c != self.cfg.currency and abs(x) > 0.005}
        if other:
            raise BrokerDown(f"caja en otra divisa ({sorted(other)}): el sistema solo opera en EUR")
        if self.cfg.currency not in cash:
            raise BrokerDown("sin saldo en EUR en la foto de la cuenta")
        today = self.session or datetime.now(MARKET_TZ).date()
        return BrokerSnapshot(pos, round(cash[self.cfg.currency] - self._offset(today), 2))

    def _offset(self, day: date) -> float:
        return float(self.cash_offset(day)) if self.cash_offset is not None else 0.0

    def statement(self, day: date) -> BrokerSnapshot:
        """El extracto Flex de `day`, archivado por la importación de la mañana (no se vuelve a
        pedir): la conciliación compara el libro y el bróker con la misma hora de corte."""
        from inversion.broker.flex import default_archive, snapshot

        acct = self._ready()
        archive = self.archive if self.archive is not None else default_archive()
        st = archive.load(day, self.cfg.allowed_prefixes)
        if st.account != acct:
            raise BrokerDown("el extracto Flex es de otra cuenta que la de IB Gateway")
        by_con = {self._contract(s).conId: s for s in self.symbols}
        snap = snapshot(st, day, lambda c: by_con.get(c, f"IB:{c}"), self.cfg.currency)
        return BrokerSnapshot(snap.positions, round(snap.cash - self._offset(day), 2))

    def find(self, order_ref: str) -> Ack | None:
        self._ready()
        trades = [*self.client.trades(), *self.client.reqCompletedOrders(True)]
        mine = [t for t in trades if t.order.orderRef == order_ref]
        if not mine:
            return None
        t = mine[-1]
        filled = float(getattr(t.orderStatus, "filled", 0) or 0)
        hard = [int(c) for e in getattr(t, "log", None) or []
                if (c := getattr(e, "errorCode", 0)) and int(c) in REJECT_CODES]  # fmt: skip
        if hard and filled <= 0 and t.orderStatus.status not in ACCEPTED:  # revisión 2026-12-21
            return Ack("rechazada", str(t.order.permId or t.order.orderId),
                       f"{t.orderStatus.status}; IBKR: {hard[-1]}")  # fmt: skip
        if t.orderStatus.status in DEAD and filled <= 0:
            return Ack("rechazada", str(t.order.permId or t.order.orderId), t.orderStatus.status)
        # «PendingCancel» sigue viva: reenviarla mientras se anula podría duplicarla (revisión
        # 2026-12-21).
        return Ack("enviada", str(t.order.permId or t.order.orderId), t.orderStatus.status,
                   live=t.orderStatus.status in LIVE | {"PendingCancel"})  # fmt: skip

    def cancel(self, order_ref: str) -> Ack:
        """Anula una orden viva por su referencia (simulacro de repaso). Sin orden viva, nada."""
        self._ready()
        live = [t for t in self.client.trades()
                if t.order.orderRef == order_ref and t.orderStatus.status in LIVE]  # fmt: skip
        if not live:
            return Ack("rechazada", None, f"{order_ref}: no hay orden viva que anular")
        ids = {getattr(t.order, "orderId", 0) for t in live}
        errors: list[str] = []  # revisión 2026-12-21: el motivo de una anulación fallida

        def on_error(req_id: int, code: int, text: str, *_: Any) -> None:
            if req_id > 0 and req_id in ids:
                errors.append(f"{code} {_readable(str(text))}")

        events = getattr(self.client, "errorEvent", None)
        if events is not None:
            events += on_error
        try:  # todas las vivas con esta referencia, no solo la última
            done = [self.client.cancelOrder(t.order) or t for t in live]
            self.client.sleep(self.cfg.wait_s)
        finally:
            if events is not None:
                events -= on_error
        t = done[-1]
        bid = str(t.order.permId or t.order.orderId)
        states = [x.orderStatus.status for x in done]
        filled = sum(float(getattr(x.orderStatus, "filled", 0) or 0) for x in done)
        note = f"; IBKR: {'; '.join(errors)}" if errors else ""
        if all(st in DEAD for st in states):
            part = f"; {filled:g} títulos ejecutados antes" if filled > 0 else ""
            return Ack("anulada", bid, f"anulada en IBKR ({', '.join(states)}){part}{note}")
        return Ack("enviada", bid, f"anulación pedida; estado {', '.join(states)}{note}",
                   live=True)  # fmt: skip

    def _build(self, order: Mapping[str, Any]) -> tuple[Any, Any, float] | Ack:
        """El contrato con su ruta y la orden de IBKR, o el rechazo de lo que el sistema no envía.
        La misma construcción sirve para enviar (`submit`) y para la consulta sin orden
        (`preview`)."""
        from ib_async import Order

        acct = self._ready()
        if order.get("tif") != "DAY":
            return Ack("rechazada", None, "solo órdenes limitadas del día (2.7d)")
        qty = float(order["qty"])
        if qty <= 0 or qty != int(qty):
            return Ack("rechazada", None, f"títulos no enteros: {qty}")
        sym, side = str(order["symbol"]), int(order["side"])
        contract = self._contract(sym)
        if contract.currency != self.cfg.currency:
            return Ack("rechazada", None, f"{sym} cotiza en {contract.currency}, no en EUR")
        limit = round_to_tick(float(order["limit_eur"]), side, self._tick_table(sym))
        ib_order = Order(action="BUY" if side > 0 else "SELL", totalQuantity=int(qty),
                         orderType="LMT", lmtPrice=limit, tif="DAY", account=acct,
                         orderRef=str(order.get("broker_ref", order["ref"])), transmit=True,
                         outsideRth=False)  # fmt: skip
        return smart_route(contract), ib_order, limit

    def preview(self, order: Mapping[str, Any]) -> Ack:
        """Consulta «what-if» de IBKR con la orden tal como se enviaría: IBKR la evalúa (margen y
        comisión) sin crearla. Para comprobar la ruta y la comisión sin operar."""
        built = self._build(order)
        if isinstance(built, Ack):
            return built
        contract, ib_order, limit = built
        ib_order.whatIf = True
        st = self.client.whatIfOrder(contract, ib_order)
        fee = getattr(st, "commission", None)
        if fee is None or fee > 1e300:  # IBKR da un rango cuando la comisión depende del centro
            lo, hi = getattr(st, "minCommission", None), getattr(st, "maxCommission", None)
            fee_txt = f"{lo}-{hi}"
        else:
            fee_txt = f"{fee}"
        state = getattr(st, "status", "?")
        route = f"{contract.exchange}/{contract.primaryExchange}"
        return Ack(
            "consulta", None, f"{route} límite {limit}: estado {state}, comisión {fee_txt} €"
        )

    def submit(self, order: Mapping[str, Any]) -> Ack:
        built = self._build(order)
        if isinstance(built, Ack):
            return built
        contract, ib_order, limit = built
        errors: list[str] = []  # lo que IBKR dice de ESTA orden (código y texto)
        codes: list[int] = []

        def on_error(req_id: int, code: int, text: str, *_: Any) -> None:
            if req_id > 0 and req_id == getattr(ib_order, "orderId", 0):
                errors.append(f"{code} {_readable(str(text))}")
                codes.append(int(code))

        events = getattr(self.client, "errorEvent", None)
        if events is not None:
            events += on_error
        try:
            trade = self.client.placeOrder(contract, ib_order)
            self.client.sleep(self.cfg.wait_s)
            for _ in range(EXTRA_WAITS):  # IBKR aún no ha contestado: se le da algo más de tiempo
                if trade.orderStatus.status in ACCEPTED | DEAD or codes:
                    break
                self.client.sleep(self.cfg.wait_s)
        finally:
            if events is not None:
                events -= on_error
        st = trade.orderStatus.status
        bid = str(trade.order.permId or trade.order.orderId)
        hard = [c for c in codes if c in REJECT_CODES
                or (c not in WARNING_CODES and st not in ACCEPTED)]  # fmt: skip
        if st in DEAD or hard:
            return Ack("rechazada", bid, f"IBKR ({st}): {_why(trade, errors)}")
        if st not in ACCEPTED:  # revisión 2026-12-21: sin confirmar no es «enviada»
            why = f"estado {st or 'vacío'}"
            raise UncertainOrder(f"IBKR no confirmó la orden {ib_order.orderRef} ({why}): se "
                                 "consultará antes de reenviarla")  # fmt: skip
        note = f"; avisos de IBKR: {'; '.join(errors)}" if errors else ""
        return Ack("enviada", bid, f"LMT del día por {contract.exchange}, límite {limit}{note}")


@dataclass(frozen=True)
class Fill:
    """Una ejecución, venga de la API (`reqExecutions`) o del extracto Flex: la misma forma para
    que las dos fuentes entren en el libro igual. `commission` en positivo."""

    exec_id: str
    order_ref: str
    con_id: int
    side: int  # +1 compra, -1 venta
    shares: float
    price: float
    commission: float
    currency: str
    commission_currency: str
    at: datetime
    isin: str = ""
    proceeds: float | None = None  # importe de IBKR (Flex `proceeds`, con signo): se contrasta
    net_cash: float | None = None  # Flex `netCash` (importe + comisión + impuestos, con signo)


CENT = Decimal("0.01")


def cents(x: float) -> Decimal:
    """Al céntimo con el medio hacia arriba, sobre el decimal escrito (no sobre el binario): IBKR
    redondea así el importe de cada ejecución (133,515 € → 133,52 €). `round(137.515, 2)` da
    137.51 porque el binario es 137.51499…: el libro quedó con un céntimo de más en caja frente
    al bróker (simulacro, compra del 2026-12-09)."""
    return Decimal(repr(float(x))).quantize(CENT, rounding=ROUND_HALF_UP)


def fill_money(f: Fill) -> Decimal:
    """Importe de una ejecución (títulos × precio) al céntimo, como lo apunta IBKR."""
    return (Decimal(repr(float(f.shares))) * Decimal(repr(float(f.price)))).quantize(
        CENT, rounding=ROUND_HALF_UP)  # fmt: skip


def aggregate_fills(fills: Iterable[Fill], account: str, iid_of: Mapping[int, int],
                    known_at: datetime, currency: str = "EUR") -> list[Event]:  # fmt: skip
    """Ejecuciones → movimientos del libro: uno por referencia de bróker (subasta de un día), con
    las parciales agregadas, títulos, importe neto y comisión reales. `iid_of`: conId →
    instrument_id. Una ejecución sin referencia del sistema, de un contrato ajeno o en otra divisa
    se rechaza (la conciliación no debe tapar nada)."""
    groups: dict[str, list[Fill]] = defaultdict(list)
    for f in fills:
        if "@" not in f.order_ref:
            raise ValueError(f"ejecución {f.exec_id} sin referencia del sistema")
        groups[f.order_ref].append(f)
    out = []
    for ref, fs in sorted(groups.items()):
        sides = {f.side for f in fs}
        cons = {f.con_id for f in fs}
        if len(sides) != 1 or len(cons) != 1:
            raise ValueError(f"{ref}: ejecuciones incoherentes")
        con = cons.pop()
        if con not in iid_of:
            raise ValueError(f"{ref}: contrato {con} ajeno al sistema")
        if any(f.currency != currency or (f.commission_currency or currency) != currency
               for f in fs):  # fmt: skip
            raise ValueError(f"{ref}: ejecución o comisión fuera de {currency}")
        qty = sum(f.shares for f in fs)
        buy = sides.pop() > 0
        sign = Decimal(-1) if buy else Decimal(1)  # efecto en caja: la compra la resta
        money = [fill_money(f) for f in fs]
        # Comisión al céntimo POR EJECUCIÓN, como el importe (antes se sumaba y se redondeaba
        # después: con parciales podía faltar un céntimo por ejecución); en positivo = cargo.
        fees = [cents(f.commission) for f in fs]
        for f, m, c in zip(fs, money, fees, strict=True):  # el extracto manda: si no cuadra,
            if c < 0:  # no se apunta (revisión independiente 2026-12-16, 6 y 7)
                raise ValueError(f"{ref}: comisión negativa (¿devolución?) en {f.exec_id}")
            if f.proceeds is not None and cents(f.proceeds) != sign * m:
                raise ValueError(f"{ref}: importe de IBKR {f.proceeds:+.2f} € distinto del "
                                 f"calculado {sign * m:+} € (ejecución {f.exec_id})")  # fmt: skip
            if f.net_cash is not None and cents(f.net_cash) != sign * m - c:
                raise ValueError(f"{ref}: neto de IBKR {f.net_cash:+.2f} € distinto del "
                                 f"calculado {sign * m - c:+} € ({f.exec_id})")  # fmt: skip
        gross = sum(money, Decimal(0))
        fee = sum(fees, Decimal(0))
        at = max(f.at for f in fs)
        at = (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(UTC)  # se guarda en UTC
        out.append(
            Event(
                account,
                ref,
                Kind.COMPRA if buy else Kind.VENTA,
                at.astimezone(MARKET_TZ).date(),
                known_at,
                float(-(gross + fee) if buy else gross - fee),
                iid_of[con],
                qty,
                fee_eur=float(fee),
                executed_at=at,
                note="IBKR " + ",".join(sorted(f.exec_id for f in fs)),
            )
        )
    return out


def fills_to_events(fills: Iterable[Any], account: str, iid_of: Mapping[int, int],
                    known_at: datetime, currency: str = "EUR") -> list[Event]:  # fmt: skip
    """Ejecuciones de la API de IBKR (`ib_async` Fill) → movimientos del libro. Sin comisión
    (aún no ha llegado) o con un lado desconocido no se apunta nada (revisión 2026-12-21)."""
    fills = list(fills)
    for f in fills:
        if f.execution.side not in ("BOT", "SLD"):
            raise ValueError(f"{f.execution.execId}: lado desconocido {f.execution.side!r}")
        if getattr(f.commissionReport, "commission", None) is None:
            raise ValueError(f"{f.execution.execId}: sin la comisión de IBKR todavía")
    return aggregate_fills(
        [Fill(str(f.execution.execId), str(f.execution.orderRef or ""), int(f.contract.conId),
              1 if f.execution.side == "BOT" else -1, float(f.execution.shares),
              float(f.execution.price), abs(float(f.commissionReport.commission)),
              str(f.contract.currency), str(f.commissionReport.currency or ""),
              f.execution.time) for f in fills],
        account, iid_of, known_at, currency)  # fmt: skip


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
