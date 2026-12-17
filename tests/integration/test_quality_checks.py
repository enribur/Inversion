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


def test_blocks_expire_when_the_provider_fixes_the_datum(engine: sa.Engine) -> None:
    """Hito 3.0: el bloqueo que el control ya no devuelve se resuelve (no se borra) y deja de
    excluir el dato; si el error vuelve, se reabre. Un bloqueo nuevo en una entidad vigilada se
    devuelve aparte (para el aviso al titular)."""
    from inversion.quality.checks import refresh

    days = _weekdays(date(2024, 1, 2), 10)
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM quality_issue"))
        conn.execute(sa.text("DELETE FROM price_daily"))
        _insert_prices(conn, 1, [(d, 100.0, 101.0, 99.0) for d in days])
        # el proveedor publica una versión con máximo < mínimo...
        conn.execute(sa.text(
            "INSERT INTO price_daily (instrument_id, valid_from, open, high, low, close, volume,"
            " currency, known_at, source, naturaleza, quality_flag)"
            " VALUES (1, :d, 100, 98, 99, 100, 100, 'EUR', :k, 'test', 'hecho', 'ok')"),
            {"d": days[5], "k": KNOWN + timedelta(days=1)})  # fmt: skip
    first = refresh(engine, frozenset({"1"}))
    assert ("ohlc_maximo_menor_que_minimo", "price_daily", "1", days[5]) in first.watched_blocks
    assert refresh(engine, frozenset({"1"})).watched_blocks == []  # ya abierta: no se repite

    with engine.begin() as conn:  # ...y después la corrige
        conn.execute(sa.text(
            "INSERT INTO price_daily (instrument_id, valid_from, open, high, low, close, volume,"
            " currency, known_at, source, naturaleza, quality_flag)"
            " VALUES (1, :d, 100, 101, 99, 100, 100, 'EUR', :k, 'test', 'hecho', 'ok')"),
            {"d": days[5], "k": KNOWN + timedelta(days=2)})  # fmt: skip
    fixed = refresh(engine)
    assert fixed.resolved["ohlc_maximo_menor_que_minimo"] == {"bloqueo": 1}
    assert "ohlc_maximo_menor_que_minimo" not in fixed.open_counts
    with engine.connect() as conn:
        row = conn.execute(sa.text(
            "SELECT resolved_at IS NOT NULL FROM quality_issue"
            " WHERE check_name = 'ohlc_maximo_menor_que_minimo'")).one()  # fmt: skip
    assert row == (True,)  # se conserva, resuelta


def test_impossible_event_dates_are_blocked_and_not_applied(engine: sa.Engine) -> None:
    """El dividendo del año 2701 (revisión de datos 2026-12-16): bloqueado y el backtester no
    lo aplica; uno anunciado para dentro de un mes es normal."""
    from inversion.backtest.data import load_market
    from inversion.quality.checks import refresh

    days = _weekdays(date(2024, 1, 2), 30)
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM quality_issue"))
        conn.execute(sa.text("DELETE FROM price_daily"))
        conn.execute(sa.text("DELETE FROM distribution"))
        _insert_prices(conn, 1, [(d, 100.0, 101.0, 99.0) for d in days])
        for ex, known in ((date(2701, 1, 26), KNOWN), (days[20], datetime(2024, 1, 5, tzinfo=UTC))):
            conn.execute(sa.text(
                "INSERT INTO distribution (instrument_id, ex_date, amount, currency, valid_from,"
                " known_at, source, naturaleza)"
                " VALUES (1, :e, 0.45, 'EUR', :e, :k, 'test', 'hecho')"),
                {"e": ex, "k": known})  # fmt: skip
    out = refresh(engine, frozenset({"1"}))
    assert ("fecha_imposible_distribucion", "distribution", "1", date(2701, 1, 26)) in (
        out.watched_blocks
    )
    assert out.open_counts["fecha_imposible_distribucion"] == {"bloqueo": 1}
    market = load_market(engine, [1], days[0], days[-1])
    assert set(market.distributions[1]) == {days[20]}


def test_scheduled_quality_alerts_once_for_system_instruments(engine: sa.Engine) -> None:
    from inversion.ops import data_quality as DQ

    now = datetime(2026, 12, 18, 5, 15, tzinfo=UTC)
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM quality_issue"))
        conn.execute(sa.text("DELETE FROM alert"))
    text = DQ.run(engine, now, watch={"1": "TEST.XETRA"})
    assert "en el sistema: 1" in text
    again = DQ.run(engine, now, watch={"1": "TEST.XETRA"})
    assert "en el sistema: 0" in again
    with engine.connect() as conn:
        alerts = conn.execute(
            sa.text("SELECT level, kind, message FROM alert WHERE kind = 'calidad_bloqueo'")
        ).all()
    assert len(alerts) == 1 and alerts[0][0] == "aviso" and "TEST.XETRA 2701-01-26" in alerts[0][2]


def test_causal_checks_do_not_change_with_later_data(engine: sa.Engine) -> None:
    """No-lookahead de los controles (revisión 3.5, I3): lo que marca un control causal hasta la
    fecha t no cambia al llegar datos posteriores a t. Los no causales están en NON_CAUSAL."""
    from inversion.quality.checks import CHECKS, NON_CAUSAL, refresh

    assert {
        "cierre_ajustado_sospechoso",
        "salto_sin_evento",
        "episodio_factor_100",
        "precio_congelado",
        "hueco_de_precios",
        "distribuciones_ausentes",
    } == NON_CAUSAL
    causal = [c.name for c in CHECKS if c.causal]
    days = _weekdays(date(2024, 1, 2), 160)
    t = days[79]
    rows = []
    for n, d in enumerate(days):
        c = 100 * math.exp(0.01 * math.sin(n * 1.7) + 0.0002 * n)
        rows.append((d, c, c * 1.005, c * 0.995))
    for k in (20, 110):  # máximo < mínimo, antes y después de t
        rows[k] = (days[k], rows[k][1], rows[k][1] * 0.99, rows[k][1] * 1.01)
    for k in (40, 130):  # cierre 5 % sobre el máximo
        c = rows[k][1]
        rows[k] = (days[k], c * 1.05, c * 1.005, c * 0.995)
    for k in range(100, 125):  # un mes entero "ajustado" y saltos después de t
        c = rows[k][1] * (3.0 if k % 2 else 1.0)
        rows[k] = (days[k], c, c * 1.005, c * 0.995)

    def marked() -> set[tuple[str, date]]:
        with engine.connect() as conn:
            return {
                (str(n), d)
                for n, d in conn.execute(sa.text(
                    "SELECT check_name, valid_from FROM quality_issue WHERE resolved_at IS NULL"
                    " AND entity = '7' AND valid_from <= :t AND check_name = ANY(:c)"),
                    {"t": t, "c": causal}).all()
            }  # fmt: skip

    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM quality_issue"))
        conn.execute(sa.text("DELETE FROM price_daily"))
        conn.execute(sa.text(
            "INSERT INTO instrument (instrument_id, instrument_type, asset_class, first_known_at)"
            " VALUES (7, 'etf', 'sin_clasificar', :k) ON CONFLICT DO NOTHING"),
            {"k": KNOWN})  # fmt: skip
        _insert_prices(conn, 7, [r for r in rows if r[0] <= t])
    refresh(engine)
    before = marked()
    assert {n for n, _ in before} >= {"ohlc_maximo_menor_que_minimo", "ohlc_cierre_fuera_de_rango"}
    with engine.begin() as conn:
        _insert_prices(conn, 7, [r for r in rows if r[0] > t])
    refresh(engine)
    assert marked() == before


def test_a_reopened_issue_renews_its_detail_and_detection_time(engine: sa.Engine) -> None:
    from inversion.quality.checks import refresh

    days = _weekdays(date(2024, 1, 2), 10)
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM quality_issue"))
        conn.execute(sa.text("DELETE FROM price_daily"))
        _insert_prices(conn, 1, [(d, 100.0, 98.0, 99.0) if d == days[5] else (d, 100.0, 101.0, 99.0)
                                 for d in days])  # fmt: skip
    t1 = datetime(2026, 12, 1, tzinfo=UTC)
    refresh(engine, at=t1)
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE quality_issue SET resolved_at = :t"), {"t": t1})
    t2 = datetime(2026, 12, 10, tzinfo=UTC)
    refresh(engine, at=t2)
    with engine.connect() as conn:
        row = conn.execute(sa.text(
            "SELECT detected_at, resolved_at FROM quality_issue"
            " WHERE check_name = 'ohlc_maximo_menor_que_minimo'")).one()  # fmt: skip
    assert row == (t2, None)
