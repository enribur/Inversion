"""Extracto diario de IBKR por Flex Web Service (hito 2.5): conciliación e importación al libro.

El extracto Flex es el registro oficial de IBKR al cierre de una sesión: posiciones, caja y toda
la actividad (ejecuciones, aportaciones, dividendos, retenciones, comisiones). Cada mañana:

1. **Descarga** (`fetch`): `SendRequest` con el token y la consulta del titular → código de
   referencia → `GetStatement`, esperando mientras IBKR lo genera (código 1019) con un plazo
   máximo; cualquier otro error → `FlexError` (un `BrokerDown`: el envío se abstiene y alerta).
   El token va en `.env` (`IBKR_FLEX_TOKEN`) y nunca aparece en errores ni registros.
2. **Archivo** (`FlexArchive`): el XML tal cual, uno por sesión (`<toDate>.xml`, permisos 600),
   fuera del repositorio. Es lo que el sistema supo y cuándo (point-in-time) y lo que lee la
   conciliación del envío sin volver a pedirlo.
3. **Lectura estricta** (`parse`): un solo extracto, una cuenta paper, fechas en el formato
   acordado, cada sección con el nivel de detalle esperado. Lo que no se entiende se rechaza
   (`FlexUnsupported`): el sistema se abstiene antes que apuntar algo dudoso.
4. **Al libro** (`to_events`): ejecuciones agregadas por referencia de bróker (como las de la
   API), aportaciones, dividendos netos de su retención y comisiones sueltas; referencias
   deterministas, así que reimportar el mismo extracto no duplica nada.

Formato de la consulta (lo configura el titular; docs/ibkr_paper.md): Activity Flex Query, periodo
«Last Business Day», formato XML, fecha `yyyyMMdd`, hora `HHmmss` con separador `;`, con las
secciones Open Positions (Summary), Trades (Execution), Cash Report y Cash Transactions.
**Salvedad:** construido con la documentación pública de IBKR y extractos sintéticos; el primer
extracto real de la cuenta paper lo valida (o lo corrige) antes de dar por bueno el 2.5.
"""

from __future__ import annotations

import os
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from inversion.broker.ibkr import Fill, aggregate_fills
from inversion.core.config import data_dir
from inversion.portfolio.ledger import Event, Kind
from inversion.runtime.submit import BrokerDown, BrokerSnapshot

BASE_URL = "https://ndcdyn.interactivebrokers.com/AccountManagement/FlexWebService"
IBKR_DOMAIN = "interactivebrokers.com"
PAPER_PREFIXES = ("DU",)  # como broker.ibkr: solo extractos de cuenta paper hasta la Fase 5
USER_AGENT = "inversion-data-client/0.1"
IN_PROGRESS = "1019"  # «Statement generation in progress. Please try again shortly.»
IB_TZ = ZoneInfo("America/New_York")  # horas de los extractos Flex: hora del Este
MARKET_TZ = ZoneInfo("Europe/Madrid")

Http = Callable[[str], bytes]


class FlexError(BrokerDown):
    """Sin extracto (red, token, consulta, plazo): sin conciliación no se envía."""


class FlexUnsupported(ValueError):
    """El extracto trae algo que el sistema no sabe apuntar: abstención, nunca una suposición."""


# --- Descarga -----------------------------------------------------------------------------------


def _http_get(url: str, timeout: float = 30.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return bytes(resp.read())


def _secure_xml(data: bytes) -> ET.Element:
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise FlexUnsupported("XML con DTD o entidades: rechazado")
    try:
        return ET.fromstring(data)
    except ET.ParseError as err:
        raise FlexError(f"respuesta de Flex ilegible: {err}") from err


def fetch(token: str | None = None, query_id: str | None = None, http: Http = _http_get,
          sleep: Callable[[float], None] = time.sleep, wait_s: float = 300.0,
          poll_s: float = 10.0, base_url: str = BASE_URL,
          day: date | None = None) -> bytes:  # fmt: skip
    """Descarga el extracto de la consulta `query_id`. Los errores nunca incluyen el token.

    Con `day`, el de esa sesión exactamente (`fd` = `td`, que sustituyen al periodo de la
    consulta): el «último día hábil» de IBKR puede no ser la sesión que espera el sistema (p. ej.,
    un festivo de EE. UU. con Madrid abierta) y ese día no se recuperaría nunca (revisión
    independiente 2026-12-16, 2)."""
    token = token if token is not None else os.environ.get("IBKR_FLEX_TOKEN", "")
    query_id = query_id if query_id is not None else os.environ.get("IBKR_FLEX_QUERY", "")
    if not token or not query_id:
        raise FlexError("Flex sin configurar: faltan IBKR_FLEX_TOKEN o IBKR_FLEX_QUERY en .env")

    def get(url: str) -> bytes:
        try:
            return http(url)
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            raise FlexError(f"Flex sin respuesta: {type(err).__name__}") from None

    params = {"t": token, "q": query_id, "v": "3"}
    if day is not None:
        params |= {"fd": f"{day:%Y%m%d}", "td": f"{day:%Y%m%d}"}
    q = urllib.parse.urlencode(params)
    root = _secure_xml(get(f"{base_url}/SendRequest?{q}"))
    if root.findtext("Status") != "Success":
        raise FlexError(f"Flex rechazó la petición: código {root.findtext('ErrorCode')} "
                        f"({root.findtext('ErrorMessage')})")  # fmt: skip
    ref = root.findtext("ReferenceCode") or ""
    url = (root.findtext("Url") or f"{base_url}/GetStatement").strip()
    host = urllib.parse.urlsplit(url).hostname or ""
    if not ref or not url.startswith("https://") or not (
            host == IBKR_DOMAIN or host.endswith("." + IBKR_DOMAIN)):  # fmt: skip
        # El token va en la URL que devuelve la respuesta: solo a IBKR (auditoría 2026-12-08, O5)
        raise FlexError("Flex: respuesta sin código de referencia o con una URL no https o "
                        "fuera de IBKR")  # fmt: skip
    q2 = urllib.parse.urlencode({"t": token, "q": ref, "v": "3"})
    waited = 0.0
    while True:
        data = get(f"{url}?{q2}")
        root = _secure_xml(data)
        if root.tag == "FlexQueryResponse":
            return data
        code = root.findtext("ErrorCode")
        if code != IN_PROGRESS or waited >= wait_s:
            raise FlexError(f"Flex no entregó el extracto: código {code} "
                            f"({root.findtext('ErrorMessage')})")  # fmt: skip
        sleep(poll_s)
        waited += poll_s


# --- Lectura ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Position:
    con_id: int
    symbol: str
    isin: str
    qty: float
    currency: str


@dataclass(frozen=True)
class CashTx:
    tx_id: str
    kind: str  # el `type` de IBKR
    con_id: int | None
    isin: str
    currency: str
    amount: float
    day: date  # fecha valor (reportDate o fecha de dateTime)
    action_id: str  # agrupa un dividendo con su retención


@dataclass(frozen=True)
class Statement:
    account: str
    from_date: date
    to_date: date
    generated_at: datetime
    positions: tuple[Position, ...]
    cash: Mapping[str, float]  # divisa → caja al cierre (endingCash, por fecha de operación)
    fills: tuple[Fill, ...]
    cash_txs: tuple[CashTx, ...]


def _date(v: str | None, what: str) -> date:
    try:
        return datetime.strptime(str(v), "%Y%m%d").replace(tzinfo=IB_TZ).date()
    except ValueError:
        raise FlexUnsupported(f"{what}: fecha «{v}» fuera del formato yyyyMMdd") from None


def _datetime(v: str | None, what: str) -> datetime:
    try:
        return datetime.strptime(str(v), "%Y%m%d;%H%M%S").replace(tzinfo=IB_TZ)
    except ValueError:
        raise FlexUnsupported(f"{what}: hora «{v}» fuera del formato yyyyMMdd;HHmmss") from None


def _num(v: str | None, what: str) -> float:
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        raise FlexUnsupported(f"{what}: número «{v}» ilegible") from None


def _section(st: ET.Element, name: str) -> list[ET.Element]:
    sec = st.find(name)
    if sec is None:
        raise FlexUnsupported(f"la consulta Flex no incluye la sección {name}")
    return list(sec)


def parse(data: bytes, allowed_prefixes: Iterable[str] = ("DU",)) -> Statement:
    root = _secure_xml(data)
    if root.tag != "FlexQueryResponse":
        raise FlexUnsupported(f"no es un extracto Flex: <{root.tag}>")
    sts = root.findall("FlexStatements/FlexStatement")
    if len(sts) != 1:
        raise FlexUnsupported(f"{len(sts)} extractos: se espera uno (una cuenta)")
    st = sts[0]
    acct = st.get("accountId", "")
    if not (acct.startswith(tuple(allowed_prefixes)) and acct.startswith(PAPER_PREFIXES)):
        raise FlexUnsupported("cuenta no permitida: solo una cuenta paper hasta la Fase 5")
    gen = _datetime(st.get("whenGenerated"), "whenGenerated")

    positions = []
    for p in _section(st, "OpenPositions"):
        if p.get("levelOfDetail", "SUMMARY") != "SUMMARY":
            continue  # lotes: la posición ya está en el resumen
        if p.get("assetCategory") != "STK":
            raise FlexUnsupported(f"posición {p.get('symbol')}: categoría {p.get('assetCategory')}")
        positions.append(
            Position(
                int(p.get("conid", 0)),
                p.get("symbol", ""),
                p.get("isin", ""),
                _num(p.get("position"), "position"),
                p.get("currency", ""),
            )
        )

    cash: dict[str, float] = {}
    for c in _section(st, "CashReport"):
        ccy = c.get("currency", "")
        if ccy in ("BASE_SUMMARY", ""):
            continue
        cash[ccy] = _num(c.get("endingCash"), f"endingCash {ccy}")

    fills = []
    for t in _section(st, "Trades"):
        if t.tag != "Trade":
            continue  # resúmenes por orden o por símbolo: se usan las ejecuciones
        if t.get("levelOfDetail") != "EXECUTION":
            raise FlexUnsupported(
                "Trades sin nivel de ejecución: configure Execution en la consulta"
            )
        if t.get("assetCategory") != "STK" or t.get("buySell") not in ("BUY", "SELL"):
            raise FlexUnsupported(f"operación {t.get('ibExecID')}: {t.get('assetCategory')} "
                                  f"{t.get('buySell')} no admitida")  # fmt: skip
        exec_id = t.get("ibExecID", "")
        fee = _num(t.get("ibCommission") or "0", "ibCommission")
        if fee > 0:  # IBKR da el cargo en negativo: en positivo es una devolución, no un gasto
            raise FlexUnsupported(f"operación {exec_id}: comisión positiva ({fee}), ¿devolución?")
        if t.get("taxes") not in (None, "") and _num(t.get("taxes"), "taxes") != 0:
            # El 0,2 % de las compras de españolas: el libro aún no lo separa (bloque español)
            raise FlexUnsupported(f"operación {exec_id}: impuesto por operación no contemplado")
        fills.append(Fill(exec_id=exec_id, order_ref=t.get("orderReference", ""),
                          con_id=int(t.get("conid", 0)),
                          side=1 if t.get("buySell") == "BUY" else -1,
                          shares=abs(_num(t.get("quantity"), "quantity")),
                          price=_num(t.get("tradePrice"), "tradePrice"),
                          commission=-fee + 0.0,
                          currency=t.get("currency", ""),
                          commission_currency=t.get("ibCommissionCurrency", ""),
                          at=_datetime(t.get("dateTime"), "dateTime"),
                          isin=t.get("isin", ""),
                          proceeds=(_num(t.get("proceeds"), "proceeds")
                                    if t.get("proceeds") not in (None, "") else None),
                          net_cash=(_num(t.get("netCash"), "netCash")
                                    if t.get("netCash") not in (None, "") else None)))  # fmt: skip

    txs = []
    for x in _section(st, "CashTransactions"):
        if x.get("levelOfDetail", "DETAIL") != "DETAIL":
            continue
        rd = x.get("reportDate") or (x.get("dateTime") or "")[:8]
        con = x.get("conid")
        txs.append(CashTx(x.get("transactionID", ""), x.get("type", ""),
                          int(con) if con else None, x.get("isin", ""), x.get("currency", ""),
                          _num(x.get("amount"), "amount"), _date(rd, "reportDate"),
                          x.get("actionID", "") or ""))  # fmt: skip

    return Statement(acct, _date(st.get("fromDate"), "fromDate"), _date(st.get("toDate"), "toDate"),
                     gen, tuple(positions), cash, tuple(fills), tuple(txs))  # fmt: skip


# --- Conciliación y libro -----------------------------------------------------------------------


def cash_in(st: Statement, currency: str = "EUR") -> float:
    """La caja del extracto en `currency`. Sin ella, error (nunca 0): la consulta Flex tiene que
    traer el desglose por divisa del Cash Report («Punto de ruptura de divisa»); con solo el
    resumen en la divisa base el colchón y la conciliación se calcularían con 0 € sin avisar
    (primer extracto real, 2026-12-09). Caja en otra divisa: error (solo se opera en EUR)."""
    other = {c: x for c, x in st.cash.items() if c != currency and abs(x) > 0.005}
    if other:
        raise FlexError(f"caja en otra divisa ({sorted(other)}): el sistema solo opera en EUR")
    if currency not in st.cash:
        raise FlexError(f"el extracto Flex del {st.to_date} no trae la caja en {currency}: la "
                        "consulta necesita el desglose por divisa del Cash Report")  # fmt: skip
    return st.cash[currency]


def snapshot(st: Statement, day: date, symbol_of: Callable[[int], str],
             currency: str = "EUR") -> BrokerSnapshot:  # fmt: skip
    """La foto del extracto al cierre de `day` (posiciones por símbolo del sistema; una ajena
    queda como «IB:<conid>» y la conciliación la señala)."""
    if st.to_date != day:
        raise FlexError(f"el extracto Flex es del {st.to_date}, no del {day}")
    cash = cash_in(st, currency)
    pos: dict[str, float] = defaultdict(float)
    for p in st.positions:
        if p.qty != 0:
            pos[symbol_of(p.con_id)] += p.qty
    return BrokerSnapshot(dict(pos), cash)


def instrument_map(st: Statement, isin_of: Mapping[int, str | None]) -> dict[int, int]:
    """conId de IBKR → instrument_id del sistema, por el ISIN que trae el propio extracto
    (`isin_of`: instrument_id → ISIN en la fecha). Un conId con dos ISIN, o un ISIN de dos
    instrumentos, no se resuelve (se queda fuera y su movimiento se rechaza como ajeno)."""
    by_isin: dict[str, set[int]] = defaultdict(set)
    for iid, isin in isin_of.items():
        if isin:
            by_isin[isin].add(iid)
    seen: dict[int, set[str]] = defaultdict(set)
    for con, isin in [
        *((p.con_id, p.isin) for p in st.positions),
        *((f.con_id, f.isin) for f in st.fills),
        *((x.con_id, x.isin) for x in st.cash_txs if x.con_id is not None),
    ]:
        if con and isin:
            seen[con].add(isin)
    out = {}
    for con, isins in seen.items():
        if len(isins) == 1 and len(iids := by_isin.get(next(iter(isins)), set())) == 1:
            out[con] = next(iter(iids))
    return out


DEPOSIT, DIVIDEND, WITHHOLDING, FEES = (
    "Deposits/Withdrawals", "Dividends", "Withholding Tax", "Other Fees")  # fmt: skip
INTEREST = ("Broker Interest Received", "Broker Interest Paid")  # intereses de la caja


def to_events(st: Statement, account: str, iid_of: Mapping[int, int], known_at: datetime,
              currency: str = "EUR") -> list[Event]:  # fmt: skip
    """Movimientos del libro del extracto; cualquier movimiento no admitido → `FlexUnsupported`
    (todo o nada). La importación diaria usa `split_events`, que aparta solo lo no admitido."""
    events, pending = split_events(st, account, iid_of, known_at, currency)
    if pending:
        raise FlexUnsupported("; ".join(pending))
    return events


def split_events(st: Statement, account: str, iid_of: Mapping[int, int], known_at: datetime,
                 currency: str = "EUR",
                 set_aside: Iterable[str] = ()) -> tuple[list[Event], list[str]]:  # fmt: skip
    """(movimientos del libro, movimientos de caja apartados con su motivo).

    Las ejecuciones son todo o nada (una que no cuadra con IBKR → error, no se apunta nada). Un
    movimiento de caja no admitido (retirada, intereses, otra divisa, tipo desconocido, dividendo
    incoherente) se APARTA: no entra en el libro y se revisa a mano, pero ya no impide apuntar
    el resto del día (antes bloqueaba el extracto entero y ese día no se recuperaba: revisión
    independiente 2026-12-16, 3). `set_aside`: tipos que se apartan sin aviso porque no son del
    sistema (los intereses del colchón de la subcuenta virtual)."""
    events = aggregate_fills(st.fills, account, iid_of, known_at, currency)
    pending: list[str] = []
    quiet = set(set_aside)
    divs: dict[tuple[int, date, str], list[CashTx]] = defaultdict(list)
    for x in st.cash_txs:
        if x.kind in quiet:
            continue
        if x.currency != currency:
            pending.append(f"movimiento {x.tx_id} en {x.currency}")
        elif x.kind == DEPOSIT:
            if x.amount <= 0:
                pending.append(f"retirada {x.tx_id}: el sistema no la contempla")
            else:
                events.append(Event(account, f"ibkr-tx-{x.tx_id}", Kind.APORTACION, x.day,
                                    known_at, x.amount, note="IBKR aportación"))  # fmt: skip
        elif x.kind in (DIVIDEND, WITHHOLDING):
            if x.con_id is None or x.con_id not in iid_of:
                pending.append(f"{x.kind} {x.tx_id} de un contrato ajeno al sistema")
            else:
                divs[(x.con_id, x.day, x.action_id)].append(x)
        elif x.kind == FEES:
            if x.amount >= 0:
                pending.append(f"comisión {x.tx_id} con importe positivo")
            else:
                events.append(Event(account, f"ibkr-tx-{x.tx_id}", Kind.COMISION, x.day,
                                    known_at, x.amount, note="IBKR comisión"))  # fmt: skip
        else:
            pending.append(f"movimiento de caja «{x.kind}» ({x.tx_id}, {x.amount:+.2f} "
                           f"{x.currency}) no admitido")  # fmt: skip
    for (con, day, action), xs in sorted(divs.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        gross = sum(x.amount for x in xs if x.kind == DIVIDEND)
        withheld = -sum(x.amount for x in xs if x.kind == WITHHOLDING)
        if gross <= 0 or withheld < 0:
            pending.append(f"dividendo de {con} del {day}: importes incoherentes "
                           "(¿una corrección?)")  # fmt: skip
            continue
        isin = next((x.isin for x in xs if x.isin), "")
        events.append(Event(account, f"ibkr-div-{con}-{day}-{action or 'na'}", Kind.DIVIDENDO,
                            day, known_at, gross - withheld, iid_of[con],
                            withheld_eur=withheld, domestic=isin[:2] == "ES",
                            note="IBKR dividendo"))  # fmt: skip
    return events, pending


# --- Archivo ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FlexArchive:
    root: Path

    def save(self, data: bytes, allowed_prefixes: Iterable[str] = ("DU",)) -> Path:
        """Guarda el XML por la sesión que cubre (lo valida antes). Un extracto del mismo día ya
        guardado se conserva con su hora de generación (point-in-time)."""
        st = parse(data, allowed_prefixes)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self.root / f"{st.to_date.isoformat()}.xml"
        if path.exists() and path.read_bytes() != data:
            older = parse(path.read_bytes(), allowed_prefixes)
            keep = path.with_name(f"{st.to_date}_{older.generated_at:%Y%m%dT%H%M%S}.xml")
            n = 1
            while keep.exists() and keep.read_bytes() != path.read_bytes():  # nunca se pisa una
                keep = path.with_name(f"{keep.stem.split('~')[0]}~{n}.xml")  # versión guardada
                n += 1
            path.rename(keep)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.chmod(0o600)
        tmp.rename(path)
        return path

    def load(self, day: date, allowed_prefixes: Iterable[str] = ("DU",)) -> Statement:
        path = self.root / f"{day.isoformat()}.xml"
        if not path.is_file():
            raise FlexError(f"sin extracto Flex del {day}: la importación de la mañana no lo trajo")
        return parse(path.read_bytes(), allowed_prefixes)


def fetch_day(day: date) -> bytes:
    """El extracto Flex de la sesión `day` (con el token y la consulta de `.env`)."""
    return fetch(day=day)


def default_archive() -> FlexArchive:
    return FlexArchive(data_dir() / "raw" / "ibkr_flex")
