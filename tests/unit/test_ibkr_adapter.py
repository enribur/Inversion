"""Adaptador de IBKR (hito 2.5) contra un IBKR falso que imita las respuestas de la API.

Datos sintéticos: contratos, tabla de ticks y cuentas son inventados para el test (no son los de
IBKR); los reales los muestra `scripts/ibkr_comprobar.py` con la cuenta paper.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from types import SimpleNamespace as NS
from typing import Any

import pytest

from inversion.broker.ibkr import IbkrBroker, fills_to_events, load_ibkr_config, round_to_tick
from inversion.portfolio.ledger import Kind, order_ref_of
from inversion.runtime.submit import BrokerDown

CFG = load_ibkr_config()
SYMS = ["EUNL.XETRA", "LYXIB.MC", "SXRP.XETRA", "8PSG.XETRA", "XEON.XETRA"]
CON = {s: 1000 + i for i, s in enumerate(SYMS)}
TICKS = [NS(lowEdge=0.0, increment=0.001), NS(lowEdge=10.0, increment=0.005)]  # sintéticos


@dataclass
class FakeIB:
    connected: bool = True
    accounts: list[str] = field(default_factory=lambda: ["DU1234567"])
    pos: dict[str, float] = field(default_factory=dict)
    cash: dict[str, float] = field(default_factory=lambda: {"EUR": 1000.0, "BASE": 1000.0})
    status_after_place: str = "PreSubmitted"
    placed: list[tuple[Any, Any]] = field(default_factory=list)
    completed: list[Any] = field(default_factory=list)
    ambiguous: bool = False
    usd: set[str] = field(default_factory=set)
    cash_tag: str = "CashBalance"
    # Errores que IBKR manda por su canal tras recibir la orden (código, texto) y el historial
    # de la orden: por defecto, el motivo en el último mensaje.
    errors_after_place: list[tuple[int, str]] = field(default_factory=list)
    log_messages: list[str] = field(default_factory=lambda: ["Order rejected - reason: sintético"])
    errorEvent: Any = field(default_factory=lambda: FakeEvent())
    previewed: list[tuple[Any, Any]] = field(default_factory=list)
    cancelled: list[Any] = field(default_factory=list)
    status_after_cancel: str = "Cancelled"

    def isConnected(self) -> bool:
        return self.connected

    def managedAccounts(self) -> list[str]:
        return list(self.accounts)

    def _c(self, s: str) -> Any:
        return NS(conId=CON[s], exchange="IBIS", currency="USD" if s in self.usd else "EUR",
                  symbol=s)  # fmt: skip

    def positions(self, account: str = "") -> list[Any]:
        other = [NS(contract=NS(conId=999), position=3.0)] if "ajena" in self.pos else []
        return [NS(contract=self._c(s), position=q) for s, q in self.pos.items()
                if s != "ajena"] + other  # fmt: skip

    def accountValues(self, account: str = "") -> list[Any]:
        return [NS(tag=self.cash_tag, value=str(v), currency=c) for c, v in self.cash.items()]

    def qualifyContracts(self, *contracts: Any) -> list[Any]:
        c = self._c(contracts[0].symbol)
        return [c, c] if self.ambiguous else [c]

    def reqContractDetails(self, contract: Any) -> list[Any]:
        return [NS(marketRuleIds="7,8", validExchanges="SMART,IBIS", orderTypes="LMT,ALLOC,DAY")]

    def reqMarketRule(self, marketRuleId: int) -> Any:
        return TICKS if marketRuleId == 8 else []

    def placeOrder(self, contract: Any, order: Any) -> Any:
        self.placed.append((contract, order))
        order.permId = 500 + len(self.placed)
        order.orderId = 40 + len(self.placed)
        log = [NS(message=m) for m in self.log_messages]
        return NS(order=order, orderStatus=NS(status=self.status_after_place, filled=0), log=log)

    def trades(self) -> list[Any]:
        return [NS(order=o, orderStatus=NS(status="Submitted", filled=0)) for _, o in self.placed
                if o not in self.cancelled]  # fmt: skip

    def cancelOrder(self, order: Any) -> Any:
        self.cancelled.append(order)
        return NS(order=order, orderStatus=NS(status=self.status_after_cancel, filled=0))

    def whatIfOrder(self, contract: Any, order: Any) -> Any:
        self.previewed.append((contract, order))
        big = 1.7976931348623157e308  # lo que da IBKR cuando la comisión es un rango
        return NS(status="PreSubmitted", commission=big, minCommission=3.0, maxCommission=3.75)

    def reqCompletedOrders(self, apiOnly: bool) -> list[Any]:
        return list(self.completed)

    def reqExecutions(self, execFilter: Any = None) -> list[Any]:
        return []

    def sleep(self, secs: float) -> None:
        if self.placed:
            oid = self.placed[-1][1].orderId
            for code, text in self.errors_after_place:
                self.errorEvent.emit(-1, 2104, "granja de datos correcta")  # de sistema: no cuenta
                self.errorEvent.emit(oid + 1000, 999, "de otra orden")  # no es esta orden
                self.errorEvent.emit(oid, code, text)


class FakeEvent:
    """Como el `Event` de ib_async: se suscribe con += y se da de baja con -=."""

    def __init__(self) -> None:
        self.handlers: list[Any] = []

    def __iadd__(self, h: Any) -> FakeEvent:
        self.handlers.append(h)
        return self

    def __isub__(self, h: Any) -> FakeEvent:
        self.handlers.remove(h)
        return self

    def emit(self, *args: Any) -> None:
        for h in list(self.handlers):
            h(*args)


def broker(ib: FakeIB) -> IbkrBroker:
    return IbkrBroker(ib, CFG, SYMS, make_contract=lambda s: NS(symbol=s))


ORDER = {"ref": "abc", "symbol": "EUNL.XETRA", "side": 1, "qty": 3.0, "limit_eur": 101.2377,
         "tif": "DAY", "good_till": "2027-06-08", "broker_ref": "abc@2027-06-08"}  # fmt: skip


def test_config_is_paper_and_local_only() -> None:
    assert CFG.port == 4002 and CFG.host == "127.0.0.1" and CFG.allowed_prefixes == ("DU",)


LIVE_CHANGES = [
    ("port: 4002", "port: 4001"),
    ("port: 4002", "port: 7496"),
    ("cuentas_permitidas: [DU]", "cuentas_permitidas: [DU, U]"),
    ("cuentas_permitidas: [DU]", "cuentas_permitidas: []"),
]


@pytest.mark.parametrize("change", LIVE_CHANGES)
def test_the_live_account_cannot_be_enabled_from_the_config(change: tuple[str, str],
                                                            tmp_path: Any) -> None:  # fmt: skip
    """Auditoría 2026-12-08, O3: la prohibición de operar en real hasta la Fase 5 está en el
    código; editar config/ibkr.yaml no la levanta."""
    from inversion.broker.ibkr import load_ibkr_config
    from inversion.core.config import config_dir

    text = (config_dir() / "ibkr.yaml").read_text(encoding="utf-8")
    assert change[0] in text
    path = tmp_path / "ibkr.yaml"
    path.write_text(text.replace(change[0], change[1]), encoding="utf-8")
    with pytest.raises(ValueError, match=r"real|paper"):
        load_ibkr_config(path)


def test_limits_round_to_the_tick_towards_the_close() -> None:
    inc = [(0.0, 0.001), (10.0, 0.005)]
    assert round_to_tick(101.2377, +1, inc) == pytest.approx(101.235)  # compra: abajo
    assert round_to_tick(101.2377, -1, inc) == pytest.approx(101.240)  # venta: arriba
    assert round_to_tick(9.99951, +1, inc) == pytest.approx(9.999)
    assert round_to_tick(101.235, -1, inc) == pytest.approx(101.235)  # ya en tick: sin cambio
    with pytest.raises(ValueError):
        round_to_tick(1.0, 1, [])


@pytest.mark.parametrize(
    "ib",
    [
        FakeIB(connected=False),
        FakeIB(accounts=[]),
        FakeIB(accounts=["U7654321"]),
        FakeIB(accounts=["DU1", "DU2"]),
    ],
    ids=["sin_conexion", "sin_sesion_2fa", "cuenta_real", "dos_cuentas"],
)
def test_anything_but_one_logged_in_paper_account_abstains(ib: FakeIB) -> None:
    b = broker(ib)
    for call in (b.snapshot, lambda: b.submit(ORDER), lambda: b.find("abc@2027-06-08")):
        with pytest.raises(BrokerDown):
            call()
    assert not ib.placed


def test_snapshot_maps_positions_and_eur_cash_and_flags_foreign_ones() -> None:
    ib = FakeIB(pos={"EUNL.XETRA": 5.0, "XEON.XETRA": 2.0, "ajena": 3.0})
    snap = broker(ib).snapshot()
    assert snap.positions == {"EUNL.XETRA": 5.0, "XEON.XETRA": 2.0, "IB:999": 3.0}
    assert snap.cash == 1000.0
    with pytest.raises(BrokerDown, match="otra divisa"):
        broker(FakeIB(cash={"EUR": 10.0, "USD": 5.0})).snapshot()
    with pytest.raises(BrokerDown, match="EUR"):
        broker(FakeIB(cash={"BASE": 10.0})).snapshot()


def test_submit_sends_a_day_limit_order_with_the_system_reference() -> None:
    ib = FakeIB()
    ack = broker(ib).submit(ORDER)
    assert ack.status == "enviada" and ack.broker_id == "501"
    _, o = ib.placed[0]
    assert (o.action, o.totalQuantity, o.orderType, o.tif) == ("BUY", 3, "LMT", "DAY")
    assert o.orderRef == "abc@2027-06-08" and o.account == "DU1234567"
    assert o.lmtPrice == pytest.approx(101.235)  # regla 8 (IBIS), hacia el cierre
    sell = broker(ib).submit({**ORDER, "side": -1, "broker_ref": "s@x"})
    assert sell.status == "enviada" and ib.placed[1][1].lmtPrice == pytest.approx(101.24)


def test_orders_go_through_smart_with_the_system_exchange_as_primary() -> None:
    """Preregistro 2.7e: SMART con la bolsa del sistema como principal (directo: 4 €/orden y
    error 10311 en IB Gateway). El contrato guardado no cambia: posiciones y extractos van por
    conId, y los ticks son los de la bolsa principal."""
    ib = FakeIB()
    b = broker(ib)
    ack = b.submit(ORDER)
    c, o = ib.placed[0]
    assert (c.exchange, c.primaryExchange, c.conId) == ("SMART", "IBIS", CON["EUNL.XETRA"])
    assert c.currency == "EUR" and not c.localSymbol and not c.symbol  # sin símbolo local (478)
    assert "por SMART" in ack.detail
    assert b._contract("EUNL.XETRA").exchange == "IBIS"  # el guardado sigue en su bolsa
    assert o.lmtPrice == pytest.approx(101.235)  # ticks de la bolsa principal


def test_preview_asks_ibkr_without_creating_an_order() -> None:
    ib = FakeIB()
    ack = broker(ib).preview(ORDER)
    assert ack.status == "consulta" and not ib.placed
    c, o = ib.previewed[0]
    assert o.whatIf is True and c.exchange == "SMART" and c.primaryExchange == "IBIS"
    assert "3.0-3.75" in ack.detail and "SMART/IBIS" in ack.detail
    assert broker(ib).preview({**ORDER, "tif": "GTD"}).status == "rechazada"  # mismas reglas


def test_cash_is_read_with_the_ledger_tag_too_and_the_virtual_offset_applies() -> None:
    """En la cuenta paper real la caja llega como «$LEDGER-CashBalance» (2026-12-08); con
    subcuenta virtual, la foto y el extracto restan el desfase de la fecha."""
    ib = FakeIB(cash={"EUR": 1_000_150.25, "BASE": 1_000_150.25}, cash_tag="$LEDGER-CashBalance")
    assert broker(ib).snapshot().cash == pytest.approx(1_000_150.25)
    b = IbkrBroker(ib, CFG, SYMS, make_contract=lambda s: NS(symbol=s),
                   cash_offset=lambda d: 1_000_000.0 - 100.0)  # fmt: skip
    assert b.snapshot().cash == pytest.approx(250.25)


def test_contracts_are_identified_by_isin_on_the_system_exchange() -> None:
    """IBKR registra EUNL con el símbolo principal IWDA: el contrato se pide por ISIN en IBIS2."""
    from inversion.broker.ibkr import _stock

    c = _stock("EUNL.XETRA", {"XETRA": "IBIS2", "MC": "BM"}, "EUR", "IE00B4L5Y983")
    assert (c.secIdType, c.secId, c.exchange, c.currency, c.secType) == (
        "ISIN", "IE00B4L5Y983", "IBIS2", "EUR", "STK")  # fmt: skip
    plain = _stock("LYXIB.MC", {"XETRA": "IBIS2", "MC": "BM"}, "EUR")
    assert (plain.symbol, plain.exchange) == ("LYXIB", "BM")
    assert CFG.exchanges["XETRA"] == "IBIS2"  # ETF de XETRA en IBKR (cuenta paper, 2026-12-08)


def test_submit_rejects_what_the_system_must_not_send() -> None:
    ib = FakeIB(usd={"EUNL.XETRA"})
    b = broker(ib)
    assert b.submit({**ORDER, "tif": "GTD"}).status == "rechazada"
    assert b.submit({**ORDER, "qty": 2.5}).status == "rechazada"
    assert "USD" in b.submit(ORDER).detail
    assert not ib.placed
    with pytest.raises(BrokerDown, match="contrato"):
        broker(FakeIB(ambiguous=True)).submit(ORDER)


def test_a_rejection_by_ibkr_is_reported_as_such() -> None:
    ack = broker(FakeIB(status_after_place="Inactive")).submit(ORDER)
    assert ack.status == "rechazada" and "sintético" in ack.detail


def test_the_rejection_reason_survives_an_empty_last_message() -> None:
    """2026-12-09: las 5 órdenes del simulacro volvieron con «IBKR: » (el último mensaje del
    historial llegó vacío). Ahora se guardan el código y el texto del error de esa orden, y nada de
    los mensajes de sistema o de otras órdenes."""
    ib = FakeIB(status_after_place="Inactive", log_messages=["", ""],
                errors_after_place=[(201, "Order rejected - reason: sintético 201")])  # fmt: skip
    ack = broker(ib).submit(ORDER)
    assert ack.status == "rechazada"
    assert "201 Order rejected - reason: sintético 201" in ack.detail and "Inactive" in ack.detail
    assert "granja" not in ack.detail and "otra orden" not in ack.detail
    assert not ib.errorEvent.handlers  # se da de baja: no acumula suscripciones
    # Sin errores por el canal, los mensajes con texto del historial (no solo el último).
    ib2 = FakeIB(
        status_after_place="Cancelled",
        log_messages=[
            "Error 202, reqId 41: Order Canceled - reason: sintético, contract: Stock(conId=1)",
            "",
        ],
    )
    detail = broker(ib2).submit(ORDER).detail
    assert "202" in detail and "sintético" in detail and "contract" not in detail
    # Y si IBKR no da ningún motivo, se dice así en vez de dejarlo en blanco.
    assert "sin motivo" in broker(FakeIB(status_after_place="Inactive",
                                         log_messages=[""])).submit(ORDER).detail  # fmt: skip


def test_ibkr_escaped_accents_are_stored_readable() -> None:
    """IB Gateway manda «enrutar\\u00e1» (2026-12-09): se guarda «enrutará»."""
    err = (10311, "Esta orden se enrutar\\u00e1 directamente")
    ib = FakeIB(status_after_place="Cancelled", errors_after_place=[err])
    detail = broker(ib).submit(ORDER).detail
    assert "enrutará directamente" in detail and "\\u00e1" not in detail
    ib2 = FakeIB(status_after_place="Cancelled", log_messages=["Error 202: negociaci\\u00f3n"])
    assert "negociación" in broker(ib2).submit(ORDER).detail


def test_warnings_on_an_accepted_order_are_kept() -> None:
    ib = FakeIB(errors_after_place=[(399, "Aviso sintético")])
    ack = broker(ib).submit(ORDER)
    assert ack.status == "enviada" and "399 Aviso sintético" in ack.detail


def test_find_by_reference_among_live_and_completed_orders() -> None:
    ib = FakeIB()
    b = broker(ib)
    b.submit(ORDER)
    assert b.find("abc@2027-06-08") == b.find("abc@2027-06-08") and b.find("abc@2027-06-08")
    assert b.find("otra@2027-06-08") is None
    ib.completed = [NS(order=NS(orderRef="dead@1", permId=7, orderId=1),
                       orderStatus=NS(status="Cancelled", filled=0))]  # fmt: skip
    dead = b.find("dead@1")
    assert dead is not None and dead.status == "rechazada"


def test_cancel_a_live_order_by_its_reference() -> None:
    """Repaso (ronda 2): anular una orden viva por su referencia; sin orden viva, nada que
    anular; si IBKR no confirma la anulación, no se da por anulada."""
    ib = FakeIB()
    b = broker(ib)
    assert b.cancel("abc@2027-06-08").status == "rechazada"  # aún no hay orden
    b.submit(ORDER)
    gone = b.cancel("abc@2027-06-08")
    assert gone.status == "anulada" and ib.cancelled
    assert b.cancel("abc@2027-06-08").status == "rechazada"  # ya no está viva
    ib2 = FakeIB(status_after_cancel="PendingCancel")
    b2 = broker(ib2)
    b2.submit(ORDER)
    slow = b2.cancel("abc@2027-06-08")
    assert slow.status == "enviada" and slow.live


def test_statement_abstains_until_flex_exists() -> None:
    with pytest.raises(BrokerDown, match="Flex"):
        broker(FakeIB()).statement(date(2027, 6, 8))


def _fill(ref: str, shares: float, price: float, fee: float, eid: str, side: str = "BOT",
          con: int = 1000, ccy: str = "EUR") -> Any:  # fmt: skip
    t = datetime(2027, 6, 8, 15, 35, 2, tzinfo=UTC)  # 17:35 en Madrid: subasta de cierre
    return NS(contract=NS(conId=con, currency="EUR"),
              execution=NS(orderRef=ref, execId=eid, shares=shares, price=price, side=side, time=t),
              commissionReport=NS(commission=fee, currency=ccy))  # fmt: skip


def test_fills_enter_the_ledger_once_per_auction_with_the_order_reference() -> None:
    known = datetime(2027, 6, 8, 20, 0, tzinfo=UTC)
    a = "abc@2027-06-08"
    fills = [_fill(a, 2, 100.0, 1.0, "e1"), _fill(a, 1, 100.5, 0.5, "e2"),
             _fill("s@2027-06-08", 4, 50.0, 1.25, "e3", side="SLD", con=1004)]  # fmt: skip
    evs = fills_to_events(fills, "paper", {1000: 1, 1004: 5}, known)
    buy, sell = evs
    assert (buy.ref, buy.kind, buy.qty, buy.instrument_id) == ("abc@2027-06-08", Kind.COMPRA, 3, 1)
    assert buy.cash_eur == pytest.approx(-(200.0 + 100.5 + 1.5)) and buy.fee_eur == 1.5
    assert buy.valid_from == date(2027, 6, 8) and buy.known_at == known
    assert (sell.kind, sell.cash_eur, sell.fee_eur) == (Kind.VENTA, pytest.approx(198.75), 1.25)
    assert order_ref_of(buy.ref) == "abc"  # el envío reconoce la orden ejecutada


@pytest.mark.parametrize(
    "bad",
    [
        _fill("", 1, 1.0, 0.1, "x"),
        _fill("abc@1", 1, 1.0, 0.1, "x", con=42),
        _fill("abc@1", 1, 1.0, 0.1, "x", ccy="USD"),
        _fill("abc@1", 1, 1.0, None, "x"),  # type: ignore[arg-type]
        _fill("abc@1", 1, 1.0, 0.1, "x", side="???"),
    ],
    ids=["sin_referencia", "contrato_ajeno", "comision_en_usd", "sin_comision", "lado_raro"],
)
def test_foreign_or_unexplained_fills_are_refused(bad: Any) -> None:
    with pytest.raises(ValueError):
        fills_to_events([bad], "paper", {1000: 1}, datetime.now(UTC))


@pytest.mark.parametrize(("price", "money"), [(133.515, "133.52"), (127.675, "127.68"),
                                             (151.047, "151.05"), (1.005, "1.01"),
                                             (0.125, "0.13"), (331.5, "331.50")])  # fmt: skip
def test_fill_money_rounds_half_up_on_the_written_decimal(price: float, money: str) -> None:
    from decimal import Decimal

    from inversion.broker.ibkr import Fill, fill_money

    f = Fill("e", "r@1", 1, 1, 1.0, price, 0.0, "EUR", "EUR", datetime.now(UTC))
    assert fill_money(f) == Decimal(money)
    assert round(137.515, 2) == 137.51  # el fallo de antes: el binario de 137,515 es 137,51499…


@pytest.mark.parametrize("status", ["PendingSubmit", "ApiPending", "PreSubmitted", "Submitted"])
def test_a_read_only_api_rejection_is_a_rejection_whatever_the_status(status: str) -> None:
    """2026-12-21: con «API solo lectura» marcada en IB Gateway, las 5 órdenes del repaso
    volvieron con el error 321 y un estado vivo; se apuntaron como enviadas sin alerta."""
    text = "Error al validar la solicitud: la interfaz API está en modo 'solo lectura'"
    ib = FakeIB(status_after_place=status, errors_after_place=[(321, text)], log_messages=[""])
    ack = broker(ib).submit(ORDER)
    assert ack.status == "rechazada" and "321" in ack.detail and "solo lectura" in ack.detail


@pytest.mark.parametrize(("code", "status", "expected"), [
    (2161, "PreSubmitted", "enviada"),     # límite cerca del mercado: aviso conocido
    (399, "Submitted", "enviada"),         # aviso de la orden
    (12345, "PreSubmitted", "enviada"),    # código desconocido, pero IBKR aceptó la orden
    (12345, "PendingSubmit", "rechazada"),  # código desconocido y sin aceptar: no se da por buena
    (201, "PreSubmitted", "rechazada"),    # rechazo duro, diga lo que diga el estado
])  # fmt: skip
def test_ibkr_messages_decide_with_the_status(code: int, status: str, expected: str) -> None:
    ib = FakeIB(status_after_place=status, errors_after_place=[(code, "mensaje sintético")])
    ack = broker(ib).submit(ORDER)
    assert ack.status == expected and f"{code} mensaje sintético" in ack.detail


def test_an_order_ibkr_never_confirmed_is_uncertain_not_sent() -> None:
    """Revisión 2026-12-21: sin código de error y sin que IBKR la acepte (el 321 llegó tarde, o la
    conexión se cortó durante la espera), la orden se daba por enviada. Ahora se espera algo más
    y, si sigue sin confirmar, el envío queda incierto: quien envía pregunta antes de reenviar."""
    from inversion.broker.ibkr import EXTRA_WAITS, UncertainOrder

    class Slow(FakeIB):
        naps = 0

        def sleep(self, secs: float) -> None:
            self.naps += 1

    ib = Slow(status_after_place="PendingSubmit")
    with pytest.raises(UncertainOrder, match="no confirmó"):
        broker(ib).submit(ORDER)
    assert ib.naps == 1 + EXTRA_WAITS and not ib.errorEvent.handlers

    class Late(FakeIB):  # IBKR la acepta en la segunda espera: enviada, sin más esperas
        naps = 0

        def placeOrder(self, contract: Any, order: Any) -> Any:
            self.trade = super().placeOrder(contract, order)
            return self.trade

        def sleep(self, secs: float) -> None:
            self.naps += 1
            if self.naps == 2:
                self.trade.orderStatus.status = "Submitted"

    late = Late(status_after_place="ApiPending")
    assert broker(late).submit(ORDER).status == "enviada" and late.naps == 2


def test_an_order_being_cancelled_is_still_live() -> None:
    """Revisión 2026-12-21: «PendingCancel» se tomaba por muerta y la orden podía reenviarse."""
    ib = FakeIB()
    ib.completed = [NS(order=NS(orderRef="x@1", permId=9, orderId=9),
                       orderStatus=NS(status="PendingCancel", filled=0))]  # fmt: skip
    found = broker(ib).find("x@1")
    assert found is not None and found.live


def test_find_reads_a_hard_rejection_in_the_order_log() -> None:
    """Revisión 2026-12-21: en la misma conexión, una orden con 321 sigue en `trades()` con estado
    local «PendingSubmit»; `find` la daba por enviada."""
    ib = FakeIB()
    ib.completed = [NS(order=NS(orderRef="ro@1", permId=0, orderId=5),
                       orderStatus=NS(status="PendingSubmit", filled=0),
                       log=[NS(errorCode=321, message="solo lectura")])]  # fmt: skip
    found = broker(ib).find("ro@1")
    assert found is not None and found.status == "rechazada" and "321" in found.detail


def test_cancel_cancels_every_live_copy_and_keeps_ibkr_s_reason() -> None:
    """Revisión 2026-12-21: se anulaba solo la última viva con la referencia, sin el motivo de
    IBKR si no se confirmaba, y una ejecución previa no se decía."""
    ib = FakeIB()
    b = broker(ib)
    b.submit(ORDER)
    b.submit(ORDER)  # dos vivas con la misma referencia
    gone = b.cancel("abc@2027-06-08")
    assert gone.status == "anulada" and len(ib.cancelled) == 2

    class Refused(FakeIB):
        def cancelOrder(self, order: Any) -> Any:
            self.errorEvent.emit(order.orderId, 10147, "orden no encontrada para anular")
            return super().cancelOrder(order)

    ib2 = Refused(status_after_cancel="PendingCancel")
    b2 = broker(ib2)
    b2.submit(ORDER)
    slow = b2.cancel("abc@2027-06-08")
    assert slow.status == "enviada" and "10147" in slow.detail

    class Partly(FakeIB):
        def cancelOrder(self, order: Any) -> Any:
            return NS(order=order, orderStatus=NS(status="Cancelled", filled=1.0))

    ib3 = Partly()
    b3 = broker(ib3)
    b3.submit(ORDER)
    assert "1 títulos ejecutados" in b3.cancel("abc@2027-06-08").detail


def test_an_ambiguous_tick_table_is_not_guessed() -> None:
    """Revisión 2026-12-21: con reglas y bolsas desparejadas se tomaba la primera regla, quizá de
    otra bolsa. Ahora solo vale si todas las reglas son la misma."""
    from inversion.runtime.submit import BrokerDown

    class Odd(FakeIB):
        rules = "7,8,9"

        def reqContractDetails(self, contract: Any) -> list[Any]:
            return [NS(marketRuleIds=self.rules, validExchanges="SMART,IBIS",
                       orderTypes="LMT")]  # fmt: skip

    with pytest.raises(BrokerDown, match="ambigua"):
        broker(Odd())._tick_table("EUNL.XETRA")
    same = Odd()
    same.rules = "8,8,8"
    assert broker(same)._tick_table("EUNL.XETRA")[0] == (0.0, 0.001)
