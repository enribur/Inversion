"""Controles de calidad sobre datos sintéticos: cada control detecta su caso, no marca los datos
buenos y es repetible (la clave única evita duplicados)."""

from __future__ import annotations

import math
import os
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from inversion.core.config import REPO_ROOT
from inversion.quality.checks import run_checks

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]
KNOWN = datetime(2026, 12, 1, tzinfo=UTC)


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


def _weekdays(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _insert_prices(
    conn: sa.Connection, iid: int, rows: list[tuple[date, float, float, float]]
) -> None:
    conn.execute(
        sa.text(
            "INSERT INTO price_daily (instrument_id, valid_from, open, high, low, close, volume,"
            " currency, known_at, source, naturaleza, quality_flag)"
            " VALUES (:i, :d, :c, :h, :l, :c, 100, 'EUR', :k, 'test', 'hecho', 'ok')"
        ),
        [
            {
                "i": iid,
                "d": d,
                "c": c,
                "h": h,
                "l": lo,
                "k": datetime.combine(d, datetime.min.time(), UTC) + timedelta(hours=20),
            }
            for d, c, h, lo in rows
        ],
    )


def test_checks_detect_cases_and_are_repeatable(engine: sa.Engine) -> None:
    days = _weekdays(date(2024, 1, 2), 200)
    with engine.begin() as conn:
        for iid in (1, 2, 3):
            conn.execute(
                sa.text(
                    "INSERT INTO instrument (instrument_id, instrument_type, asset_class,"
                    " first_known_at) VALUES (:i, 'etf', 'sin_clasificar', :k)"
                ),
                {"i": iid, "k": KNOWN},
            )
        # Instrumento 1: paseo aleatorio suave (determinista) con tres defectos.
        rows = []
        for n, d in enumerate(days):
            c = 100 * math.exp(0.01 * math.sin(n * 1.7) + 0.0002 * n)
            rows.append((d, c, c * 1.005, c * 0.995))
        rows[50] = (days[50], rows[50][1], rows[50][1] * 0.99, rows[50][1] * 1.01)  # máx < mín
        c60 = rows[60][1]
        rows[60] = (days[60], c60 * 1.05, c60 * 1.005, c60 * 0.995)  # cierre 5 % sobre el máximo
        c100 = rows[100][1] * 2.0  # salto del +100 % sin evento
        rows[100] = (days[100], c100, c100 * 1.005, c100 * 0.995)
        _insert_prices(conn, 1, rows)
        # Instrumento 2: cierres ajustados (6 % por debajo del rango) durante todo un mes.
        rows2 = []
        for d in days[:40]:
            c = 100.0 + (d.toordinal() % 7) * 0.1
            adjusted = d.month == 2
            rows2.append((d, c * 0.94 if adjusted else c, c * 1.002, c * 0.998))
        _insert_prices(conn, 2, rows2)
        # Instrumento 3: cinco sesiones en peniques (×100) en mitad de una serie en libras.
        rows3 = []
        for n, d in enumerate(days):
            c = 10 * math.exp(0.01 * math.sin(n * 1.3))
            c = c * 100 if 120 <= n < 125 else c
            rows3.append((d, c, c * 1.005, c * 0.995))
        _insert_prices(conn, 3, rows3)

    first = run_checks(engine)
    assert first["ohlc_maximo_menor_que_minimo"] == {"bloqueo": 1}
    assert first["ohlc_cierre_fuera_de_rango"].get("bloqueo", 0) >= 1
    with engine.connect() as conn:
        jumps = conn.execute(
            sa.text(
                "SELECT entity, valid_from, severity FROM quality_issue"
                " WHERE check_name = 'salto_sin_evento'"
            )
        ).all()
        adjusted = conn.execute(
            sa.text(
                "SELECT count(*), min(valid_from), max(valid_from) FROM quality_issue"
                " WHERE check_name = 'cierre_ajustado_sospechoso' AND entity = '2'"
            )
        ).one()
    assert ("1", days[100], "bloqueo") in jumps  # +100 % en un día: bloqueo
    feb = [d for d in days[:40] if d.month == 2]
    assert adjusted == (len(feb), feb[0], feb[-1])  # todo febrero, nada de enero ni marzo

    with engine.connect() as conn:
        episode = (
            conn.execute(
                sa.text(
                    "SELECT valid_from FROM quality_issue WHERE check_name = 'episodio_factor_100'"
                    " AND entity = '3' ORDER BY 1"
                )
            )
            .scalars()
            .all()
        )
    assert episode == days[120:125]  # todo el episodio, nada fuera

    again = run_checks(engine)
    assert again == first  # repetible: sin duplicados
