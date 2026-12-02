"""Maestro de instrumentos a partir de las listas de símbolos de un proveedor (hito 0.3f).

Instrumento = **cotización** (un símbolo en una bolsa). El mismo ISIN en dos bolsas son dos
instrumentos, enlazados por el ISIN de sus atributos.

`register_listings` (en cada descarga de una lista):
- símbolo nuevo → fila en `instrument`, su símbolo en `instrument_identifier_map` y una versión de
  atributos con `valid_from` = día de la descarga y `known_at` = instante de la descarga;
- símbolo conocido con atributos distintos (nombre, ISIN, moneda, estado...) → versión nueva;
- el paso a **deslistado** lo decide la lista de **activos**: lo que estaba activo y desaparece de
  ella. Si falta más del 10 % (y más de 25 símbolos), la lista se considera truncada y no se carga;
- la lista de deslistados da de alta símbolos nuevos y actualiza los que ya constan como
  deslistados; un símbolo que figura en las dos listas sigue activo. Si el ISIN no coincide con el
  guardado, el proveedor ha reutilizado el símbolo: `quality_event` y no se toca el instrumento.

`derive_listing_history` (después de cargar precios), con `pit_aproximado`:
- versión **histórica**: los atributos de la primera lista vista, válidos desde la primera
  cotización y conocidos cuando se conoció ese primer precio. Sin ella, una consulta PIT de 2010 no
  vería el ISIN ni el nombre de nada;
- versión de **cierre** de los deslistados: `close_date` = última sesión con negociación, conocida
  al final del siguiente día laborable (o al descargar la lista, si fue antes).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

import polars as pl
import sqlalchemy as sa

from inversion.core.enums import AssetClass, InstrumentType, Naturaleza, QualityFlag
from inversion.core.timeutil import ensure_utc
from inversion.db.schema import (
    instrument,
    instrument_attribute_history,
    instrument_identifier_map,
    price_daily,
    quality_event,
)
from inversion.ingest.known_at import EXCHANGES, delisting_known_at
from inversion.ingest.load import LoadResult

UNCLASSIFIED = "sin_clasificar"  # clase de activo de ETFs/ETCs hasta clasificarlos (hito 0.8)
MAX_GONE_ABS = 25
MAX_GONE_SHARE = 0.10
ATTRS = ("isin", "ticker", "exchange_mic", "name", "currency", "listing_status")
HIST_NOTE = "atributos de la primera lista de símbolos vista, aplicados desde la primera cotización"
CLOSE_NOTE = "cierre de cotización: última sesión con negociación según los precios del proveedor"
CLOSE_ADDED_NOTE = "corrección: se añade la fecha de cierre deducida de los precios"
EPSILON = timedelta(microseconds=1)


def _asset_class(instrument_type: str) -> str:
    if instrument_type == InstrumentType.ACCION.value:
        return AssetClass.RENTA_VARIABLE.value
    return UNCLASSIFIED


def provider_instruments(conn: sa.Connection, provider: str) -> dict[str, int]:
    """Símbolo del proveedor → instrumento (la última asociación conocida)."""
    m = instrument_identifier_map
    rows = conn.execute(
        sa.select(m.c.provider_symbol, m.c.instrument_id)
        .where(m.c.provider == provider)
        .order_by(m.c.known_at)
    ).all()
    return {sym: iid for sym, iid in rows}


def _latest_attributes(conn: sa.Connection, ids: list[int]) -> dict[int, dict[str, Any]]:
    a = instrument_attribute_history
    out: dict[int, dict[str, Any]] = {}
    for chunk in _chunks(ids, 5000):
        rows = conn.execute(
            sa.select(a).where(a.c.instrument_id.in_(chunk)).order_by(a.c.known_at, a.c.id)
        ).mappings()
        for r in rows:
            out[r["instrument_id"]] = dict(r)
    return out


def _chunks(items: list[int], size: int) -> list[list[int]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _attribute_row(
    iid: int,
    attrs: dict[str, Any],
    *,
    valid_from: date,
    known_at: datetime,
    provider: str,
    raw_file_id: int | None,
    close_date: date | None = None,
    flag: QualityFlag = QualityFlag.OK,
    note: str | None = None,
) -> dict[str, Any]:
    return {
        "instrument_id": iid,
        **{k: attrs.get(k) for k in ATTRS},
        "close_date": close_date,
        "valid_from": valid_from,
        "known_at": known_at,
        "source": provider,
        "raw_file_id": raw_file_id,
        "naturaleza": Naturaleza.HECHO.value,
        "quality_flag": flag.value,
        "quality_note": note,
    }


class ListingError(ValueError):
    """La lista de símbolos no es fiable (p. ej., truncada): no se carga nada."""


def register_listings(
    conn: sa.Connection,
    df: pl.DataFrame,
    *,
    provider: str,
    exchange_code: str,
    status: str,
    fetched_at: datetime,
    raw_file_id: int | None,
) -> LoadResult:
    """Carga una lista de símbolos de una bolsa (`exchange_code`) y un estado (activo/deslistado).

    Una lista de activos vacía también se procesa: es el caso extremo de lista truncada."""
    fetched_at = ensure_utc(fetched_at)
    if set(df["exchange"]) - {exchange_code} or set(df["listing_status"]) - {status}:
        raise ListingError("una lista de símbolos debe ser de una bolsa y un estado")
    exchange = EXCHANGES[exchange_code]
    conn.execute(sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtext("load:instrument"))))
    known = provider_instruments(conn, provider)
    suffix = f".{exchange.code}"
    on_exchange = {s: i for s, i in known.items() if s.endswith(suffix)}
    latest = _latest_attributes(conn, list(on_exchange.values()))
    new = unchanged = changed = 0
    attr_rows: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []

    def add_version(iid: int, attrs: dict[str, Any], prev: dict[str, Any] | None) -> None:
        attr_rows.append(
            _attribute_row(
                iid,
                attrs,
                valid_from=fetched_at.date(),
                known_at=fetched_at,
                provider=provider,
                raw_file_id=raw_file_id,
                close_date=prev.get("close_date") if prev else None,
            )
        )

    reported = {
        (d["simbolo"], d["isin_deslistado"])
        for d in conn.execute(
            sa.select(quality_event.c.detail).where(
                quality_event.c.check_name == "simbolo_reutilizado"
            )
        ).scalars()
    }
    listed: set[str] = set()
    for row in df.iter_rows(named=True):
        symbol = row["provider_symbol"]
        listed.add(symbol)
        attrs = {
            "isin": row["isin"],
            "ticker": symbol.rsplit(".", 1)[0],
            "exchange_mic": exchange.mic,
            "name": row["name"],
            "currency": row["currency"],
            "listing_status": status,
        }
        iid = known.get(symbol)
        if iid is None:
            iid = conn.execute(
                instrument.insert()
                .values(
                    instrument_type=row["instrument_type"],
                    asset_class=_asset_class(row["instrument_type"]),
                    first_known_at=fetched_at,
                )
                .returning(instrument.c.instrument_id)
            ).scalar_one()
            conn.execute(
                instrument_identifier_map.insert().values(
                    instrument_id=iid,
                    provider=provider,
                    provider_symbol=symbol,
                    valid_from=fetched_at.date(),
                    known_at=fetched_at,
                    source=provider,
                    raw_file_id=raw_file_id,
                    naturaleza=Naturaleza.HECHO.value,
                )
            )
            known[symbol] = iid
            new += 1
            add_version(iid, attrs, None)
            continue
        prev = latest.get(iid)
        if status == "deslistado" and prev is not None:
            if prev["isin"] and attrs["isin"] and prev["isin"] != attrs["isin"]:
                # El proveedor reutilizó el símbolo para otro valor: no se mezclan historias.
                unchanged += 1
                if (symbol, attrs["isin"]) in reported:
                    continue
                events.append(
                    {
                        "detected_at": fetched_at,
                        "table_name": "instrument",
                        "check_name": "simbolo_reutilizado",
                        "severity": "warning",
                        "detail": {
                            "simbolo": symbol,
                            "isin_guardado": prev["isin"],
                            "isin_deslistado": attrs["isin"],
                        },
                        "raw_file_id": raw_file_id,
                    }
                )
                continue
            if prev["listing_status"] == "activo":
                unchanged += 1  # el paso a deslistado lo decide la lista de activos
                continue
        if prev is not None and all(prev.get(k) == attrs[k] for k in ATTRS):
            unchanged += 1
            continue
        changed += 1
        add_version(iid, attrs, prev)

    if status == "activo":
        # Lo que estaba activo y ya no aparece en la lista de activos ha dejado de cotizar.
        was_active = {
            s: i
            for s, i in on_exchange.items()
            if latest.get(i, {}).get("listing_status") == "activo"
        }
        gone = [s for s in was_active if s not in listed]
        if len(gone) > max(MAX_GONE_ABS, MAX_GONE_SHARE * len(was_active)):
            raise ListingError(
                f"{exchange.code}: faltan {len(gone)} de {len(was_active)} activos en la lista;"
                " posible lista truncada, no se carga"
            )
        for s in gone:
            prev = latest[was_active[s]]
            add_version(was_active[s], {**prev, "listing_status": "deslistado"}, prev)
            changed += 1
    if attr_rows:
        conn.execute(instrument_attribute_history.insert(), attr_rows)
    if events:
        conn.execute(quality_event.insert(), events)
    return LoadResult("instrument", df.height, new, unchanged, changed)


def derive_listing_history(conn: sa.Connection, provider: str) -> dict[str, int]:
    """Versiones históricas y de cierre (ver el docstring del módulo). Idempotente."""
    conn.execute(sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtext("load:instrument"))))
    m, p, a = instrument_identifier_map, price_daily, instrument_attribute_history
    symbols = provider_instruments(conn, provider)
    exchange_of = {iid: EXCHANGES[sym.rsplit(".", 1)[1]] for sym, iid in symbols.items()}
    del m
    first = conn.execute(
        sa.select(p.c.instrument_id, p.c.valid_from, sa.func.min(p.c.known_at))
        .where(
            p.c.source == provider,
            sa.tuple_(p.c.instrument_id, p.c.valid_from).in_(
                sa.select(p.c.instrument_id, sa.func.min(p.c.valid_from))
                .where(p.c.source == provider)
                .group_by(p.c.instrument_id)
            ),
        )
        .group_by(p.c.instrument_id, p.c.valid_from)
    ).all()
    last_trade = dict(
        conn.execute(
            sa.select(p.c.instrument_id, sa.func.max(p.c.valid_from))
            .where(
                p.c.source == provider,
                p.c.volume > 0,
                p.c.quality_flag == QualityFlag.OK.value,
            )
            .group_by(p.c.instrument_id)
        ).all()
    )
    versions: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for chunk in _chunks(list(exchange_of), 5000):
        for r in conn.execute(
            sa.select(a).where(a.c.instrument_id.in_(chunk)).order_by(a.c.known_at, a.c.id)
        ).mappings():
            versions[r["instrument_id"]].append(dict(r))
    rows: list[dict[str, Any]] = []
    hist = closed = 0
    for iid, first_day, first_known in first:
        vs = versions.get(iid)
        if not vs or iid not in exchange_of:
            continue
        observed = [v for v in vs if v["quality_flag"] == QualityFlag.OK.value]
        if not observed:
            continue
        if min(v["valid_from"] for v in vs) > first_day:
            base = {**observed[0], "listing_status": "activo"}
            rows.append(
                _attribute_row(
                    iid,
                    base,
                    valid_from=first_day,
                    known_at=ensure_utc(first_known),
                    provider=provider,
                    raw_file_id=observed[0]["raw_file_id"],
                    flag=QualityFlag.PIT_APROXIMADO,
                    note=HIST_NOTE,
                )
            )
            hist += 1
        current = observed[-1]
        last = last_trade.get(iid)
        closes = [v for v in vs if v["close_date"] is not None]
        if current["listing_status"] == "deslistado" and last is not None and not closes:
            known = min(
                delisting_known_at(last, exchange_of[iid]),
                ensure_utc(current["known_at"]),
            )
            close_row = _attribute_row(
                iid,
                current,
                valid_from=last + timedelta(days=1),
                known_at=known,
                provider=provider,
                raw_file_id=current["raw_file_id"],
                close_date=last,
                flag=QualityFlag.PIT_APROXIMADO,
                note=CLOSE_NOTE,
            )
            rows.append(close_row)
            closes = [close_row]
            closed += 1
        if not closes:
            continue
        # Las versiones observadas después del cierre sin fecha de cierre se corrigen con una
        # versión nueva (sin UPDATE): la última versión vigente debe llevarla.
        close = min(closes, key=lambda v: v["known_at"])
        dated = {v["valid_from"] for v in closes}
        for v in observed:
            if (
                v["listing_status"] == "deslistado"
                and v["valid_from"] > close["close_date"]
                and v["close_date"] is None
                and v["valid_from"] not in dated
            ):
                rows.append(
                    _attribute_row(
                        iid,
                        v,
                        valid_from=v["valid_from"],
                        known_at=max(
                            ensure_utc(close["known_at"]), ensure_utc(v["known_at"]) + EPSILON
                        ),
                        provider=provider,
                        raw_file_id=v["raw_file_id"],
                        close_date=close["close_date"],
                        note=CLOSE_ADDED_NOTE,
                    )
                )
    if rows:
        conn.execute(instrument_attribute_history.insert(), rows)
    return {"historicas": hist, "cierres": closed}
