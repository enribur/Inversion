"""Extracto Flex de IBKR (hito 2.5): descarga, lectura estricta, conciliación y libro.

Extractos SINTÉTICOS con la estructura de la documentación pública de IBKR (Activity Flex Query,
XML): cuentas, conId, ISIN, importes y referencias son inventados. El primer extracto real de la
cuenta paper valida el lector antes de dar por bueno el 2.5.
"""

from __future__ import annotations

import stat
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import sqlalchemy as sa

from inversion.backtest.config import load_tax
from inversion.broker import flex as F
from inversion.broker.ibkr import load_ibkr_config
from inversion.db.schema import portfolio_event
from inversion.portfolio.ledger import Kind, append, order_ref_of
from inversion.runtime.submit import BrokerDown

ACCT = "DU0000001"
NOW = datetime(2027, 3, 3, 7, 30, tzinfo=UTC)


def trade(ref: str, con: int, side: str, qty: float, price: float, fee: float, when: str,
          exec_id: str, isin: str = "", ccy: str = "EUR", level: str = "EXECUTION",
          cat: str = "STK", proceeds: float | str | None = "ibkr",
          net_cash: float | str | None = "ibkr", taxes: float = 0.0) -> str:  # fmt: skip
    """Una ejecución como la escribe IBKR: por defecto con `proceeds` y `netCash` calculados
    como él (cada ejecución al céntimo, el medio hacia arriba; comisión en negativo); None los
    omite y un número los fuerza (para probar un extracto que no cuadra)."""
    q = qty if side == "BUY" else -qty
    sgn = Decimal(-1) if side == "BUY" else Decimal(1)
    gross = sgn * (Decimal(repr(float(qty))) * Decimal(repr(float(price)))).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP)  # fmt: skip
    if proceeds == "ibkr":
        proceeds = float(gross)
    if net_cash == "ibkr":
        net_cash = float(gross - Decimal(repr(float(fee))) + Decimal(repr(float(taxes))))
    money = "" if proceeds is None else f'proceeds="{proceeds}" '
    money += "" if net_cash is None else f'netCash="{net_cash}" '
    money += f'taxes="{taxes}" '
    return (
        f'<Trade accountId="{ACCT}" currency="{ccy}" assetCategory="{cat}" symbol="S{con}" '
        f'conid="{con}" isin="{isin or f"IE{con:010d}"}" tradeDate="{when[:8]}" '
        f'dateTime="{when}" quantity="{q}" tradePrice="{price}" ibCommission="{-fee}" '
        f'ibCommissionCurrency="{ccy}" buySell="{side}" orderReference="{ref}" '
        f'ibExecID="{exec_id}" levelOfDetail="{level}" {money}transactionType="ExchTrade"/>'
    )


def cash_tx(tx_id: str, kind: str, amount: float, day: str, con: int | None = None,
            isin: str = "", action: str = "", ccy: str = "EUR") -> str:  # fmt: skip
    extra = f'conid="{con}" isin="{isin or f"IE{con:010d}"}" ' if con is not None else ""
    return (
        f'<CashTransaction accountId="{ACCT}" currency="{ccy}" {extra}type="{kind}" '
        f'amount="{amount}" reportDate="{day}" dateTime="{day};120000" '
        f'transactionID="{tx_id}" actionID="{action}" levelOfDetail="DETAIL"/>'
    )


def statement_xml(day: date, positions: Mapping[int, float] | None = None,
                  cash: Mapping[str, float] | None = None, trades: Sequence[str] = (),
                  txs: Sequence[str] = (), account: str = ACCT,
                  generated: str | None = None, extra: str = "",
                  omit: Iterable[str] = ()) -> bytes:  # fmt: skip
    d = day.strftime("%Y%m%d")
    pos = "".join(
        f'<OpenPosition accountId="{account}" currency="EUR" assetCategory="STK" symbol="S{c}" '
        f'conid="{c}" isin="IE{c:010d}" position="{q}" markPrice="10" reportDate="{d}" '
        f'levelOfDetail="SUMMARY"/>'
        for c, q in (positions or {}).items()
    )
    cr = "".join(
        f'<CashReportCurrency accountId="{account}" currency="{c}" levelOfDetail="Currency" '
        f'endingCash="{x}" endingSettledCash="{x}" fromDate="{d}" toDate="{d}"/>'
        for c, x in {"BASE_SUMMARY": 0.0, **(cash if cash is not None else {"EUR": 0.0})}.items()
    )
    sections = {
        "OpenPositions": pos,
        "CashReport": cr,
        "Trades": "".join(trades),
        "CashTransactions": "".join(txs),
    }
    body = "".join(f"<{k}>{v}</{k}>" for k, v in sections.items() if k not in set(omit))
    return (
        f'<FlexQueryResponse queryName="sistema" type="AF"><FlexStatements count="1">'
        f'<FlexStatement accountId="{account}" fromDate="{d}" toDate="{d}" '
        f'period="LastBusinessDay" whenGenerated="{generated or d + ";230000"}">'
        f"{body}</FlexStatement>{extra}</FlexStatements></FlexQueryResponse>"
    ).encode()


DAY = date(2027, 3, 2)
IID = {101: 1, 102: 2}  # conId → instrument_id (sintéticos)


# --- Descarga -----------------------------------------------------------------------------------


IBKR_URL = (
    "https://gdcdyn.interactivebrokers.com/Universal/servlet/FlexStatementService.GetStatement"
)


class FakeFlex:
    def __init__(self, statement: bytes, pending: int = 1, send_error: str | None = None,
                 url: str = IBKR_URL) -> None:  # fmt: skip
        self.statement, self.pending, self.send_error, self.url = (
            statement,
            pending,
            send_error,
            url,
        )
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        if "SendRequest" in url:
            if self.send_error:
                return (f"<FlexStatementResponse><Status>Fail</Status><ErrorCode>{self.send_error}"
                        "</ErrorCode><ErrorMessage>Token has expired.</ErrorMessage>"
                        "</FlexStatementResponse>").encode()  # fmt: skip
            return (
                f"<FlexStatementResponse><Status>Success</Status><ReferenceCode>REF42"
                f"</ReferenceCode><Url>{self.url}</Url></FlexStatementResponse>"
            ).encode()
        if self.pending > 0:
            self.pending -= 1
            return (
                b"<FlexStatementResponse><Status>Warn</Status><ErrorCode>1019</ErrorCode>"
                b"<ErrorMessage>Statement generation in progress.</ErrorMessage>"
                b"</FlexStatementResponse>"
            )
        return self.statement


def test_fetch_waits_while_ibkr_generates_the_statement() -> None:
    xml = statement_xml(DAY)
    http, slept = FakeFlex(xml, pending=2), list[float]()
    assert F.fetch("SECRETO", "123", http=http, sleep=slept.append, poll_s=5) == xml
    assert slept == [5, 5]
    first, last = parse_qs(urlparse(http.calls[0]).query), parse_qs(urlparse(http.calls[-1]).query)
    assert first == {"t": ["SECRETO"], "q": ["123"], "v": ["3"]}
    assert last["q"] == ["REF42"] and http.calls[-1].startswith(
        "https://gdcdyn.interactivebrokers.com/"
    )


def test_fetch_errors_never_show_the_token() -> None:
    with pytest.raises(F.FlexError) as e1:
        F.fetch("SECRETO", "123", http=FakeFlex(b"", send_error="1012"), sleep=lambda s: None)
    with pytest.raises(F.FlexError) as e2:
        F.fetch("SECRETO", "123", http=FakeFlex(b"", pending=99), sleep=lambda s: None,
                wait_s=20, poll_s=10)  # fmt: skip

    def down(url: str) -> bytes:
        raise OSError(f"fallo al pedir {url}")  # la URL lleva el token

    with pytest.raises(F.FlexError) as e3:
        F.fetch("SECRETO", "123", http=down, sleep=lambda s: None)
    for e in (e1, e2, e3):
        assert "SECRETO" not in str(e.value) and "SECRETO" not in repr(e.value.__cause__)
    assert "1012" in str(e1.value) and "1019" in str(e2.value)
    assert isinstance(e1.value, BrokerDown)  # el envío lo trata como bróker caído: se abstiene


def test_fetch_needs_configuration_and_https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("IBKR_FLEX_TOKEN", raising=False)
    with pytest.raises(F.FlexError, match="sin configurar"):
        F.fetch(http=FakeFlex(b""))
    with pytest.raises(F.FlexError, match="https"):
        F.fetch("T", "1", http=FakeFlex(b"", url="http://flex.example/x"), sleep=lambda s: None)


@pytest.mark.parametrize("url", ["https://flex.example/GetStatement",
                                 "https://interactivebrokers.com.evil.example/x",
                                 "https://evilinteractivebrokers.com/x"])  # fmt: skip
def test_the_token_only_goes_to_ibkr(url: str) -> None:
    """Auditoría 2026-12-08, O5: el token viaja en la URL que devuelve la respuesta; si no es de
    IBKR, no se pide nada más."""
    http = FakeFlex(statement_xml(DAY), url=url)
    with pytest.raises(F.FlexError, match="fuera de IBKR"):
        F.fetch("SECRETO", "1", http=http, sleep=lambda s: None)
    assert len(http.calls) == 1  # solo la primera petición, a la dirección fija de IBKR


def test_a_live_account_statement_is_refused_even_if_configured() -> None:
    xml = statement_xml(DAY, account="U1234567")
    with pytest.raises(F.FlexUnsupported, match="paper"):
        F.parse(xml, allowed_prefixes=("DU", "U"))


# --- Lectura ------------------------------------------------------------------------------------


def test_parse_reads_positions_cash_executions_and_cash_movements() -> None:
    xml = statement_xml(
        DAY, {101: 10, 102: 0}, {"EUR": 812.5},
        [trade("o1@2027-03-02", 101, "BUY", 6, 10.0, 1.25, "20270302;113500", "E1"),
         trade("o1@2027-03-02", 101, "BUY", 4, 10.5, 0.0, "20270302;113501", "E2")],
        [cash_tx("T1", "Deposits/Withdrawals", 250.0, "20270302")])  # fmt: skip
    st = F.parse(xml)
    assert (st.account, st.from_date, st.to_date) == (ACCT, DAY, DAY)
    assert [(p.con_id, p.qty) for p in st.positions] == [(101, 10.0), (102, 0.0)]
    assert st.cash == {"EUR": 812.5}
    f = st.fills[0]
    assert (f.side, f.shares, f.price, f.commission, f.order_ref) == (
        1,
        6,
        10.0,
        1.25,
        "o1@2027-03-02",
    )
    assert f.at.utcoffset() is not None  # hora del Este, con zona
    assert st.cash_txs[0].amount == 250.0 and st.cash_txs[0].day == DAY


@pytest.mark.parametrize("bad, why", [
    (statement_xml(DAY, account="U1234567"), "paper"),
    (statement_xml(DAY, extra='<FlexStatement accountId="DU2"/>'), "extractos"),
    (b'<!DOCTYPE x [<!ENTITY a "b">]><FlexQueryResponse/>', "DTD"),
    (statement_xml(DAY, generated="2027-03-02 23:00"), "formato"),
    (statement_xml(DAY, omit=["Trades"]), "Trades"),
    (statement_xml(DAY, trades=[trade("o@d", 101, "BUY", 1, 1, 0, "20270302;113500", "E",
                                      level="ORDER")]), "Execution"),
    (statement_xml(DAY, trades=[trade("o@d", 101, "BUY", 1, 1, 0, "20270302;113500", "E",
                                      cat="OPT")]), "no admitida"),
])  # fmt: skip
def test_parse_rejects_what_it_does_not_understand(bad: bytes, why: str) -> None:
    with pytest.raises(F.FlexUnsupported, match=why):
        F.parse(bad)


# --- Conciliación -------------------------------------------------------------------------------


def test_snapshot_is_the_statement_at_its_own_close() -> None:
    st = F.parse(statement_xml(DAY, {101: 10, 999: 3}, {"EUR": 50.0}))
    snap = F.snapshot(st, DAY, lambda c: {101: "EUNL.XETRA"}.get(c, f"IB:{c}"))
    assert snap.positions == {"EUNL.XETRA": 10.0, "IB:999": 3.0} and snap.cash == 50.0
    with pytest.raises(F.FlexError, match="no del 2027-03-03"):
        F.snapshot(st, date(2027, 3, 3), str)  # un extracto viejo nunca concilia el día
    usd = F.parse(statement_xml(DAY, cash={"EUR": 1.0, "USD": 3.0}))
    with pytest.raises(F.FlexError, match="otra divisa"):
        F.snapshot(usd, DAY, str)


# --- Libro --------------------------------------------------------------------------------------


def _ledger() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    portfolio_event.create(eng)
    return eng


def test_events_aggregate_partials_and_net_dividends_of_their_withholding() -> None:
    xml = statement_xml(
        DAY, {101: 10}, {"EUR": 0.0},
        [trade("o1@2027-03-02", 101, "BUY", 6, 10.0, 1.25, "20270302;113500", "E1"),
         trade("o1@2027-03-02", 101, "BUY", 4, 10.5, 0.0, "20270302;113501", "E2")],
        [cash_tx("T1", "Deposits/Withdrawals", 300.0, "20270302"),
         cash_tx("T2", "Dividends", 5.0, "20270302", con=101, action="A9"),
         cash_tx("T3", "Withholding Tax", -0.75, "20270302", con=101, action="A9"),
         cash_tx("T4", "Other Fees", -3.0, "20270302")])  # fmt: skip
    evs = {e.kind: e for e in F.to_events(F.parse(xml), "ibkr", IID, NOW)}
    buy = evs[Kind.COMPRA]
    assert (buy.qty, buy.cash_eur, buy.fee_eur, order_ref_of(buy.ref)) == (10, -103.25, 1.25, "o1")
    assert buy.valid_from == DAY and buy.known_at == NOW  # hora real de llegada
    assert evs[Kind.APORTACION].cash_eur == 300.0
    div = evs[Kind.DIVIDENDO]
    assert (div.cash_eur, div.withheld_eur, div.domestic) == (4.25, 0.75, False)
    assert evs[Kind.COMISION].cash_eur == -3.0
    # Reimportar el mismo extracto no duplica nada.
    db = _ledger()
    with db.begin() as conn:
        assert append(conn, list(evs.values()), load_tax()) == 4
        assert append(conn, F.to_events(F.parse(xml), "ibkr", IID, NOW), load_tax()) == 0


@pytest.mark.parametrize("tx, why", [
    (cash_tx("T", "Deposits/Withdrawals", -50.0, "20270302"), "retirada"),
    (cash_tx("T", "Broker Interest Received", 0.1, "20270302"), "no admitido"),
    (cash_tx("T", "Deposits/Withdrawals", 50.0, "20270302", ccy="USD"), "USD"),
    (cash_tx("T", "Dividends", 5.0, "20270302", con=999), "ajeno"),
    (cash_tx("T", "Dividends", -5.0, "20270302", con=101), "incoherentes"),
])  # fmt: skip
def test_events_refuse_what_the_system_does_not_handle(tx: str, why: str) -> None:
    with pytest.raises(F.FlexUnsupported, match=why):
        F.to_events(F.parse(statement_xml(DAY, txs=[tx])), "ibkr", IID, NOW)


def test_executions_without_system_reference_or_foreign_are_refused() -> None:
    for t in (
        trade("manual", 101, "BUY", 1, 1.0, 0, "20270302;113500", "E"),
        trade("o@2027-03-02", 999, "BUY", 1, 1.0, 0, "20270302;113500", "E"),
    ):
        with pytest.raises(ValueError):
            F.to_events(F.parse(statement_xml(DAY, trades=[t])), "ibkr", IID, NOW)


def test_instrument_map_by_isin_skips_ambiguity() -> None:
    st = F.parse(statement_xml(DAY, {101: 1, 102: 1}))
    assert F.instrument_map(st, {1: "IE0000000101", 2: "IE0000000102"}) == {101: 1, 102: 2}
    assert F.instrument_map(st, {1: "IE0000000101", 3: "IE0000000101"}) == {}  # ISIN repetido


# --- Archivo ------------------------------------------------------------------------------------


def test_archive_keeps_every_version_private_and_loads_by_session(tmp_path: Path) -> None:
    arch = F.FlexArchive(tmp_path / "flex")
    first = statement_xml(DAY, cash={"EUR": 1.0}, generated="20270302;230000")
    path = arch.save(first)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    second = statement_xml(DAY, cash={"EUR": 2.0}, generated="20270303;013000")
    arch.save(second)
    assert arch.load(DAY).cash == {"EUR": 2.0}
    assert (tmp_path / "flex" / "2027-03-02_20270302T230000.xml").read_bytes() == first
    with pytest.raises(F.FlexError, match="sin extracto"):
        arch.load(date(2027, 3, 3))


def test_ibkr_config_accepts_only_this_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IBKR_HOST", "host.docker.internal")  # IB Gateway del Mac desde Docker
    assert load_ibkr_config().host == "host.docker.internal"
    monkeypatch.setenv("IBKR_HOST", "192.168.1.20")
    with pytest.raises(ValueError, match="local"):
        load_ibkr_config()


def test_each_fill_is_rounded_to_the_cent_half_up_like_ibkr() -> None:
    """Caso real del simulacro (2026-12-09): 1 título a 133,515 € con 4 € de comisión. IBKR apunta
    133,52 € (redondeo de cada ejecución, el medio hacia arriba); con `round()` en binario salía
    133,51 € y la caja del libro quedó un céntimo por encima de la del bróker."""
    xml = statement_xml(
        DAY, {101: 2}, {"EUR": 0.0},
        [trade("o1@2027-03-02", 101, "BUY", 1, 133.515, 4.0, "20270302;113500", "E1",
               proceeds=-133.52),
         trade("o1@2027-03-02", 101, "BUY", 1, 127.675, 0.0, "20270302;113501", "E2",
               proceeds=-127.68)])  # fmt: skip
    [buy] = F.to_events(F.parse(xml), "ibkr", IID, NOW)
    assert (buy.cash_eur, buy.fee_eur) == (-265.2, 4.0)  # 133,52 + 127,68 + 4: exacto


def test_a_fill_whose_amount_differs_from_ibkr_is_not_recorded() -> None:
    xml = statement_xml(
        DAY, {101: 1}, {"EUR": 0.0},
        [trade("o1@2027-03-02", 101, "BUY", 1, 133.515, 4.0, "20270302;113500", "E1",
               proceeds=-133.51)])  # fmt: skip
    with pytest.raises(ValueError, match="distinto del calculado"):
        F.to_events(F.parse(xml), "ibkr", IID, NOW)


def test_the_fee_is_rounded_per_fill_like_the_amount() -> None:
    """Dos parciales con 1,235 y 1,765 € de comisión: IBKR carga cada una al céntimo (1,24 +
    1,77 = 3,01); sumarlas antes de redondear daba 3,00 (revisión independiente 2026-12-16, 6)."""
    xml = statement_xml(
        DAY, {101: 2}, {"EUR": 0.0},
        [trade("o1@2027-03-02", 101, "BUY", 1, 100.0, 1.235, "20270302;113500", "E1",
               net_cash=-101.24),
         trade("o1@2027-03-02", 101, "BUY", 1, 100.0, 1.765, "20270302;113501", "E2",
               net_cash=-101.77)])  # fmt: skip
    [buy] = F.to_events(F.parse(xml), "ibkr", IID, NOW)
    assert (buy.cash_eur, buy.fee_eur) == (-203.01, 3.01)


@pytest.mark.parametrize(
    ("kw", "match"),
    [({"fee": -1.0}, "comisión positiva"),  # ibCommission="1": devolución, no un gasto
     ({"taxes": -0.2}, "impuesto por operación"),
     ({"proceeds": 133.52}, "distinto del calculado"),  # compra con importe positivo: signo
     ({"net_cash": -137.51}, "neto de IBKR")],
)  # fmt: skip
def test_a_fill_that_does_not_add_up_with_ibkr_is_never_recorded(kw: dict, match: str) -> None:
    """El extracto manda: comisión devuelta, impuesto por operación, signo del importe o neto que
    no cuadran → no se apunta nada de ese extracto y se revisa a mano (antes la comisión se
    apuntaba en valor absoluto y el signo del importe no se miraba)."""
    args = {"fee": 4.0, **kw}
    xml = statement_xml(
        DAY, {101: 1}, {"EUR": 0.0},
        [trade("o1@2027-03-02", 101, "BUY", 1, 133.515, exec_id="E1", when="20270302;113500",
               **args)])  # fmt: skip
    with pytest.raises(ValueError, match=match):
        F.to_events(F.parse(xml), "ibkr", IID, NOW)


def test_an_unknown_cash_row_is_set_aside_and_the_fills_still_count() -> None:
    """Un movimiento de caja no admitido (intereses fuera de la subcuenta virtual, una retirada)
    se aparta con su motivo; las ejecuciones del día sí se apuntan. `to_events` (todo o nada)
    sigue negándose (revisión independiente 2026-12-16, 3)."""
    xml = statement_xml(
        DAY, {101: 1}, {"EUR": 0.0},
        [trade("o1@2027-03-02", 101, "BUY", 1, 50.0, 3.0, "20270302;113500", "E1")],
        [cash_tx("T1", "Broker Interest Received", 12.5, "20270302"),
         cash_tx("T2", "Deposits/Withdrawals", -100.0, "20270302")])  # fmt: skip
    st = F.parse(xml)
    events, pending = F.split_events(st, "ibkr", IID, NOW)
    assert [e.kind for e in events] == [Kind.COMPRA] and events[0].cash_eur == -53.0
    assert len(pending) == 2 and "Broker Interest" in pending[0] and "retirada" in pending[1]
    quiet, rest = F.split_events(st, "ibkr", IID, NOW, set_aside=F.INTEREST)
    assert quiet == events and len(rest) == 1
    with pytest.raises(F.FlexUnsupported):
        F.to_events(st, "ibkr", IID, NOW)


def test_the_archive_never_overwrites_an_earlier_version(tmp_path: Path) -> None:
    """Tres versiones del mismo día, dos generadas a la misma hora: las tres se conservan
    (antes la tercera pisaba a la segunda: revisión independiente 2026-12-16, 10)."""
    arch = F.FlexArchive(tmp_path)
    v = [statement_xml(DAY, cash={"EUR": float(c)}, generated="20270303;010000") for c in (1, 2)]
    v.append(statement_xml(DAY, cash={"EUR": 3.0}, generated="20270303;020000"))
    for x in v:
        arch.save(x)
    kept = sorted(p.read_bytes() for p in tmp_path.glob("*.xml"))
    assert kept == sorted(v)
