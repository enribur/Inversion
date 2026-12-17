"""Carga del `Market` desde PostgreSQL: última versión, GBX → GBP, bloqueos, eventos, FX e ITF."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from inversion.backtest.data import load_market, symbol_ids
from inversion.core.config import REPO_ROOT
from inversion.db import schema as s

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]
K1 = datetime(2024, 1, 10, tzinfo=UTC)
K2 = datetime(2024, 2, 1, tzinfo=UTC)  # corrección posterior
BT = {"source": "test", "naturaleza": "hecho"}


def bt(valid_from: date, known_at: datetime = K1) -> dict[str, object]:
    return {"valid_from": valid_from, "known_at": known_at, **BT}


def px(iid: int, day: date, close: float, ccy: str, known_at: datetime) -> dict[str, object]:
    return {
        "instrument_id": iid,
        "close": close,
        "currency": ccy,
        "open": close,
        "high": close,
        "low": close,
        "volume": 10.0,
        **bt(day, known_at),
    }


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


def test_load_market(engine: sa.Engine) -> None:
    d1, d2, d3 = date(2024, 1, 8), date(2024, 1, 9), date(2024, 1, 10)
    with engine.begin() as conn:
        conn.execute(
            sa.insert(s.instrument),
            [
                {
                    "instrument_id": 1,
                    "instrument_type": "etf",
                    "asset_class": "rv",
                    "first_known_at": K1,
                },
                {
                    "instrument_id": 2,
                    "instrument_type": "accion",
                    "asset_class": "rv",
                    "first_known_at": K1,
                },
            ],
        )
        conn.execute(
            sa.insert(s.instrument_identifier_map),
            [
                {"instrument_id": i, "provider": "eodhd", "provider_symbol": sym, **bt(d1)}
                for i, sym in ((1, "TST.LSE"), (2, "AENA.MC"))
            ],
        )
        conn.execute(
            sa.insert(s.instrument_attribute_history),
            [{"instrument_id": 2, "isin": "ES0105046017", "valid_from": d1, "known_at": K1, **BT}],
        )
        conn.execute(
            sa.insert(s.price_daily),
            [
                px(1, d1, 1000.0, "GBX", K1),
                px(1, d2, 1100.0, "GBX", K1),
                px(1, d2, 1050.0, "GBX", K2),  # corrección
                px(1, d3, 9e9, "GBX", K1),  # bloqueada
                px(2, d1, 150.0, "EUR", K1),
            ],
        )
        issue = {"check_name": "x", "table_name": "price_daily", "severity": "bloqueo"}
        conn.execute(sa.insert(s.quality_issue), [{**issue, "entity": "1", "valid_from": d3}])
        conn.execute(
            sa.insert(s.distribution),
            [{"instrument_id": 1, "ex_date": d2, "amount": 50.0, "currency": "GBX", **bt(d2)}],
        )
        conn.execute(
            sa.insert(s.corporate_action),
            [{"instrument_id": 2, "action_type": "split", "ex_date": d2, "ratio": 10.0, **bt(d2)}],
        )
        conn.execute(
            sa.insert(s.fx_rate_daily),
            [{"pair": "EURGBP", "valid_from": d1, "rate": 0.86, "known_at": K1, **BT}],
        )
        conn.execute(
            sa.insert(s.ftt_eligibility),
            [
                {
                    "isin": "ES0105046009",
                    "year": 2024,
                    "valid_from": date(2024, 1, 1),
                    "known_at": K1,
                    **BT,
                }
            ],
        )

    ids = symbol_ids(engine, ["TST.LSE", "AENA.MC"])
    m = load_market(engine, list(ids.values()), date(2024, 1, 1), date(2024, 1, 31))
    assert m.info[1].currency == "GBP"  # GBX → GBP
    assert m.bars[1][d1].close == pytest.approx(10.0)
    assert m.bars[1][d2].close == pytest.approx(10.5)  # la corrección (última versión)
    assert m.valid_bar(1, d3) is None and m.last_valid(1, d3) == (
        d2,
        pytest.approx(10.5),
    )  # bloqueada
    assert m.distributions[1][d2] == (pytest.approx(0.5), "GBP")
    assert m.splits[2][d2] == 10.0
    assert m.fx_rate("GBP", d3) == 0.86
    assert m.info[2].kind == "accion"
    # Aena: ISIN antiguo hasta 2025-06-18 (config/isin_historico.yaml) → sujeta al ITF en 2024.
    assert m.itf_applies(2, date(2024, 3, 1))


def test_stocks_cannot_use_blocks_from_checks_that_look_ahead(engine: sa.Engine) -> None:
    """Revisión 3.5 (I3): un bloqueo de un control que usa datos posteriores (aquí, el salto sin
    evento, que mide la dispersión con toda la serie) no puede filtrar una acción en un backtest.
    En una ETF sí se aplica: el sistema en vivo la lee con lo conocido hoy."""
    from inversion.backtest.data import LookaheadRisk

    ids = symbol_ids(engine, ["TST.LSE", "AENA.MC"])
    issue = {"check_name": "salto_sin_evento", "table_name": "price_daily", "severity": "bloqueo"}
    with engine.begin() as conn:
        conn.execute(sa.insert(s.quality_issue), [{**issue, "entity": "2",
                                                   "valid_from": date(2024, 1, 9)}])  # fmt: skip
    try:
        with pytest.raises(LookaheadRisk, match="salto_sin_evento"):
            load_market(engine, list(ids.values()), date(2024, 1, 1), date(2024, 1, 31))
        load_market(engine, [ids["TST.LSE"]], date(2024, 1, 1), date(2024, 1, 31))
    finally:
        with engine.begin() as conn:
            conn.execute(sa.delete(s.quality_issue).where(s.quality_issue.c.entity == "2"))
