"""EODHD de extremo a extremo con respuestas sintéticas: maestro, deslistados, precios, eventos,
historial PIT de atributos, protección ante listas truncadas, idempotencia y reproceso desde raw."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from polars.testing import assert_frame_equal

from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata
from inversion.ingest.eodhd_job import run_eodhd
from inversion.pit.api import SqlPitReader
from inversion.providers.config import ProviderConfig
from inversion.providers.http import HttpClient
from inversion.quality.coverage import collect_listings
from inversion.raw.store import RawStore

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]
FIX = REPO_ROOT / "tests" / "fixtures" / "eodhd"
CFG = ProviderConfig(
    base_url="https://eodhd.com/api",
    license="test",
    api_key_env="EODHD_TEST_KEY",
    secret_params=("api_token",),
    min_interval_s=0,
    timeout_s=5,
    max_retries=1,
    backoff_s=0,
    correction_window_days=15,
)


def _sym(code: str, isin: str | None, name: str, typ: str = "ETF") -> dict[str, Any]:
    return {"Code": code, "Name": name, "Currency": "EUR", "Type": typ, "Isin": isin}


def _bar(day: str, close: float, volume: float = 100.0) -> dict[str, Any]:
    return {
        "date": day,
        "open": close,
        "high": close + 1,
        "low": close - 1,
        "close": close,
        "volume": volume,
    }


ACTIVE = [_sym("AAAA", "IE0000000001", "World ETF"), _sym("BBBB", "IE0000000002", "Bond ETF")]
DELISTED = [
    _sym("OLD1", "IE0000000009", "Closed ETF"),
    _sym("BBBB", "IE0000000002", "Bond ETF"),  # también en activos: sigue activo
    _sym("AAAA", "IE0000000099", "Other ETF"),  # símbolo reutilizado por otro ISIN
]
PRICES = {
    "AAAA.XETRA": (FIX / "eod_split.json").read_bytes(),
    "BBBB.XETRA": json.dumps([_bar("2020-01-02", 50.0), _bar("2026-12-01", 52.0)]).encode(),
    # Deslistado con cola de relleno (volumen 0, O = H = L = C) tras la última sesión real.
    "OLD1.XETRA": json.dumps(
        [
            _bar("2015-03-02", 10.0),
            _bar("2017-06-06", 3.0),
            {
                "date": "2017-06-07",
                "open": 0.3,
                "high": 0.3,
                "low": 0.3,
                "close": 0.3,
                "volume": 0,
            },
        ]
    ).encode(),
}
IBEX = json.dumps([_bar("1991-09-06", 2779.46, 0), _bar("2026-12-01", 19600.0)]).encode()


class FakeEodhd:
    """Enruta las peticiones como la API real; las listas pueden cambiar entre ejecuciones."""

    def __init__(self) -> None:
        self.active = list(ACTIVE)
        self.delisted = list(DELISTED)
        self.seen: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.seen.append(req)
        parts = req.url.path.split("/")  # /api/<endpoint>/<símbolo>
        endpoint, arg = parts[2], parts[3]
        body: Any = []
        if endpoint == "exchange-symbol-list" and arg == "XETRA":
            body = self.delisted if req.url.params.get("delisted") == "1" else self.active
        elif endpoint == "eod" and arg == "IBEX.INDX":
            return httpx.Response(200, content=IBEX)
        elif endpoint == "eod" and arg in PRICES:
            return httpx.Response(200, content=PRICES[arg])
        elif endpoint == "div" and arg == "AAAA.XETRA":
            return httpx.Response(200, content=(FIX / "div.json").read_bytes())
        elif endpoint == "splits" and arg == "AAAA.XETRA":
            body = [{"date": "2026-06-29", "split": "4.000000/1.000000"}]
        return httpx.Response(200, content=json.dumps(body).encode())


@pytest.fixture(scope="module")
def engine() -> Iterator[sa.Engine]:
    assert URL
    eng = sa.create_engine(URL)
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["url"] = URL
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield eng
    command.downgrade(cfg, "base")
    eng.dispose()


def _run(engine: sa.Engine, store: RawStore, fake: FakeEodhd, at: datetime, **kw: Any) -> Any:
    with HttpClient(
        CFG,
        user_agent="t",
        transport=httpx.MockTransport(fake),
        sleep=lambda s: None,
        now=lambda: at,
    ) as client:
        return run_eodhd(engine=engine, store=store, cfg=CFG, client=client, **kw)


def _table(engine: sa.Engine, name: str, order: list[str]) -> pl.DataFrame:
    t = metadata.tables[name]
    skip = {"id", "ingested_at"}
    cols = [c for c in t.c if c.name not in skip]
    with engine.connect() as conn:
        rows = conn.execute(sa.select(*cols).order_by(*[t.c[o] for o in order])).mappings().all()
    return pl.DataFrame([dict(r) for r in rows], infer_schema_length=None)


def _iid(engine: sa.Engine, symbol: str) -> int:
    with engine.connect() as conn:
        return int(
            conn.execute(
                sa.text(
                    "SELECT instrument_id FROM instrument_identifier_map WHERE provider_symbol = :s"
                ),
                {"s": symbol},
            ).scalar_one()
        )


def test_eodhd_end_to_end(
    engine: sa.Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EODHD_TEST_KEY", "CLAVE-EODHD-PRUEBA")
    store = RawStore(tmp_path / "raw")
    fake = FakeEodhd()
    t1 = datetime(2026, 12, 2, 22, 0, tzinfo=UTC)

    first = _run(engine, store, fake, t1)
    assert first.failures == []
    assert first.totals["instrument"].inserted_new == 3  # AAAA, BBBB y OLD1
    assert first.totals["price_daily"].inserted_new == 4 + 2 + 3
    assert first.totals["distribution"].inserted_new == 3
    assert first.totals["corporate_action"].inserted_new == 1
    assert first.totals["index_level_daily"].inserted_new == 2
    assert first.derived == {"historicas": 3, "cierres": 1}
    assert all(r.url.params["api_token"] == "CLAVE-EODHD-PRUEBA" for r in fake.seen)
    with engine.connect() as conn:
        manifest = conn.execute(sa.text("SELECT endpoint, params::text FROM raw_file")).all()
        events = conn.execute(sa.text("SELECT check_name FROM quality_event")).scalars().all()
    assert all("CLAVE-EODHD-PRUEBA" not in f"{e}{p}" for e, p in manifest)
    assert events == ["simbolo_reutilizado"]

    reader = SqlPitReader(engine, metadata)
    old = _iid(engine, "OLD1.XETRA")

    def attrs_at(as_of: datetime) -> pl.DataFrame:
        return reader.read(
            "instrument_attribute_history", as_of, filters={"instrument_id": old}
        ).sort("valid_from")

    # En 2016, OLD1 cotiza: se ven su ISIN y su nombre, sin fecha de cierre (no se adelanta).
    in_2016 = attrs_at(datetime(2016, 1, 1, tzinfo=UTC))
    assert in_2016["isin"].to_list() == ["IE0000000009"]
    assert in_2016["close_date"].to_list() == [None]
    assert in_2016["quality_flag"].to_list() == ["pit_aproximado"]
    # Al día siguiente laborable de su última sesión real ya consta el cierre (no el relleno).
    after = attrs_at(datetime(2017, 6, 8, 0, 0, tzinfo=UTC))
    assert after["close_date"].to_list()[-1] == date(2017, 6, 6)
    assert attrs_at(datetime(2017, 6, 7, 12, 0, tzinfo=UTC))["close_date"].to_list() == [None]
    # La versión observada hoy (deslistado) también lleva la fecha de cierre (corrección).
    assert attrs_at(t1 + timedelta(hours=1))["close_date"].to_list()[-1] == date(2017, 6, 6)

    with engine.connect() as conn:
        coverage = {(c.exchange, c.status): c for c in collect_listings(conn)}
    assert coverage[("XETRA", "activo")].instruments == 2
    assert coverage[("XETRA", "deslistado")].with_close_date == 1
    assert coverage[("XETRA", "activo")].with_dividends == 1

    prices = _table(engine, "price_daily", ["instrument_id", "valid_from"])
    tail = prices.filter(pl.col("valid_from") == date(2017, 6, 7)).row(0, named=True)
    assert tail["quality_flag"] == "cuarentena"

    # Segunda pasada el mismo día: nada nuevo (idempotente). El deslistado no se vuelve a pedir.
    fake.seen.clear()
    again = _run(engine, store, fake, t1)
    assert again.failures == []
    assert sum(r.inserted_new for r in again.totals.values()) == 0
    assert not any("OLD1" in r.url.path for r in fake.seen)
    with engine.connect() as conn:
        n_events = conn.execute(sa.text("SELECT count(*) FROM quality_event")).scalar_one()
    assert n_events == 1  # el símbolo reutilizado se avisa una sola vez

    # Lista de activos truncada: no se carga y nada pasa a deslistado.
    fake.active = []
    monkeypatch.setattr("inversion.ingest.listings.MAX_GONE_ABS", 0)
    truncated = _run(engine, store, fake, datetime(2026, 12, 3, 22, 0, tzinfo=UTC))
    assert any("truncada" in f for f in truncated.failures)

    # AAAA desaparece de la lista de activos (sin superar el umbral): pasa a deslistado.
    monkeypatch.setattr("inversion.ingest.listings.MAX_GONE_ABS", 25)
    fake.active = [ACTIVE[1]]
    t4 = datetime(2026, 12, 4, 22, 0, tzinfo=UTC)
    fourth = _run(engine, store, fake, t4, stages=["listados"])
    assert fourth.totals["instrument"].corrections == 1
    now = reader.read(
        "instrument_attribute_history", t4, filters={"instrument_id": _iid(engine, "AAAA.XETRA")}
    ).sort("valid_from")
    assert now["listing_status"].to_list()[-1] == "deslistado"

    # Reproceso desde raw: mismas filas en las tablas de hechos.
    tables = {
        "price_daily": ["instrument_id", "valid_from", "known_at"],
        "distribution": ["instrument_id", "ex_date", "known_at"],
        "corporate_action": ["instrument_id", "ex_date", "known_at"],
        "index_level_daily": ["index_code", "valid_from", "known_at"],
    }
    original = {t: _table(engine, t, o).drop("raw_file_id") for t, o in tables.items()}
    with engine.begin() as conn:
        for t in tables:
            conn.execute(sa.text(f"DELETE FROM {t}"))
    replay = run_eodhd(
        engine=engine,
        store=store,
        cfg=CFG,
        client=None,
        replay=True,
        stages=["instrumentos", "indices"],
        full=True,
    )
    assert replay.failures == []
    for t, o in tables.items():
        assert_frame_equal(_table(engine, t, o).drop("raw_file_id"), original[t])
