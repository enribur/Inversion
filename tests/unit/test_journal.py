"""Diario de decisiones (hito 3.1): foto de entradas en cada decisión de producción, decisión
recalculable desde el diario, sin datos posteriores a la decisión, y vista unificada."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any

import pytest
import sqlalchemy as sa
from test_shadow import MAD, SYS, _db, setup  # noqa: F401  (fixture)

import inversion.runtime.shadow as SH
from inversion.db.schema import decision_input, human_decision, risk_decision
from inversion.journal.reconstruct import reconstruct_all
from inversion.journal.record import config_fingerprint, record_human
from inversion.journal.view import entries


@pytest.fixture
def run(setup: Any) -> tuple[sa.Engine, list[date]]:  # noqa: F811
    _, days, _ctx = setup
    db = _db()
    human_decision.create(db)
    for d in days[1:70]:
        SH.morning(db, datetime.combine(d, time(7, 30), MAD))
        SH.submit_window(db, datetime.combine(d, time(11, 0), MAD))
    return db, days


def test_every_production_decision_has_its_inputs(run: Any) -> None:
    db, _ = run
    with db.connect() as conn:
        ids = set(conn.execute(sa.select(risk_decision.c.id)).scalars())
        rows = conn.execute(sa.select(decision_input)).mappings().all()
    assert ids and {r["risk_decision_id"] for r in rows} == ids
    cfg = config_fingerprint()
    for r in rows:
        assert r["config"] == cfg and r["code_rev"]
        assert set(r["data"]["precios"]) == set(SYS.classes)
        assert r["data"]["bloqueos"] == {c: [] for c in SYS.classes}  # sin incidencias


def test_no_input_is_later_than_the_decision(run: Any) -> None:
    """No-lookahead del diario: los precios usados son de la sesión de la decisión o anteriores, y
    el libro leído no tiene movimientos conocidos después de la hora de lectura."""
    db, _ = run
    with db.connect() as conn:
        rows = conn.execute(sa.select(decision_input)).mappings().all()
    for r in rows:
        for p in r["data"]["precios"].values():
            assert p["fecha"] is None or date.fromisoformat(p["fecha"]) <= r["day"]
        last = r["ledger"]["ultimo_known_at"]
        known_by = r["known_by"].replace(tzinfo=UTC) if r["known_by"].tzinfo is None else (
            r["known_by"])  # fmt: skip
        assert last is None or datetime.fromisoformat(last) <= known_by


def test_each_decision_is_reconstructed_from_the_journal(run: Any) -> None:
    db, _ = run
    with db.connect() as conn:
        checks = reconstruct_all(conn, "sombra", SYS)
    assert checks and {c.status for c in checks} == {"coincide"}
    assert any("escalón" in c.detail for c in checks)  # incluye decisiones mensuales


def test_a_tampered_input_is_caught(run: Any) -> None:
    """Si la foto no fuera la que se usó (aquí: otra caída previa), el recálculo lo detecta. En
    PostgreSQL ni siquiera se puede cambiar (disparador; test de integración)."""
    db, _ = run
    with db.begin() as conn:
        first = conn.execute(sa.select(risk_decision.c.id).where(risk_decision.c.month.is_not(None))
                             .order_by(risk_decision.c.id)).scalars().first()  # fmt: skip
        s = conn.execute(sa.select(decision_input.c.s_table).where(
            decision_input.c.risk_decision_id == first)).scalar_one()  # fmt: skip
        conn.execute(decision_input.update().where(decision_input.c.risk_decision_id == first)
                     .values(drawdown_prev=0.99, s_table=[0.5] * len(s)))  # fmt: skip
    with db.connect() as conn:
        bad = [c for c in reconstruct_all(conn, "sombra", SYS) if c.status != "coincide"]
    assert bad and bad[0].decision_id == first and bad[0].status == "difiere"


def test_the_journal_view_is_ordered_and_explained(run: Any) -> None:
    db, _ = run
    with db.begin() as conn:
        record_human(conn, at=datetime(2027, 1, 20, 18, tzinfo=UTC), kind="config",
                     summary="tolerancia de caja 0,01 €", reason="la subcuenta cuadra al céntimo",
                     ref="43a066a")  # fmt: skip
    with db.connect() as conn:
        allv = entries(conn, "sombra")
        lean = entries(conn, "sombra", daily=False)
    assert [e.at for e in allv] == sorted(e.at for e in allv)
    kinds = {e.kind for e in allv}
    assert {"decision", "plan", "movimiento", "titular"} <= kinds
    assert len(lean) < len(allv)
    monthly = [e for e in allv if e.title.startswith("Decisión mensual")]
    assert monthly and "Entradas: precios hasta" in monthly[0].detail
    human = [e for e in allv if e.kind == "titular"]
    assert human[0].actor == "titular" and "43a066a" in human[0].detail


@pytest.mark.parametrize(
    ("kwargs", "msg"),
    [({"kind": "capricho"}, "desconocido"), ({"reason": " "}, "motivo"),
     ({"at": datetime(2026, 12, 16, 18)}, "zona")],  # noqa: DTZ001  (es lo que se prueba)
)  # fmt: skip
def test_human_decisions_need_kind_reason_and_zone(kwargs: dict[str, Any], msg: str) -> None:
    db = sa.create_engine("sqlite://")
    human_decision.create(db)
    base: dict[str, Any] = {"at": datetime(2026, 12, 16, 18, tzinfo=UTC), "kind": "config",
                            "summary": "x", "reason": "y"}  # fmt: skip
    with db.begin() as conn, pytest.raises(ValueError, match=msg):
        record_human(conn, **(base | kwargs))


def test_a_failing_photo_does_not_lose_the_decision(
    setup: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Revisión independiente 3.5: si la foto del diario falla, la decisión se guarda igual y
    queda un aviso."""
    import inversion.runtime.daily as D
    from inversion.db.schema import alert

    _, days, _ctx = setup
    db = _db()

    def boom(*a: Any, **k: Any) -> None:
        raise OSError("no se puede leer config/sistema.yaml")

    monkeypatch.setattr(D, "record_inputs", boom)
    SH.morning(db, datetime.combine(days[1], time(7, 30), MAD))
    with db.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(risk_decision)).scalar_one()
        assert not conn.execute(sa.select(sa.func.count()).select_from(decision_input)).scalar_one()
        kinds = set(conn.execute(sa.select(alert.c.kind)).scalars())
    assert "diario_sin_foto" in kinds


def test_the_photo_records_the_price_version_known_at_decision_time() -> None:
    """Una corrección del precio llegada después de `known_by` no se apunta en la foto como si la
    decisión la hubiera usado (revisión independiente del 17-12)."""
    from datetime import UTC, date, datetime

    import sqlalchemy as sa

    from inversion.journal.record import _known_at

    eng = sa.create_engine("sqlite://")
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE price_daily (instrument_id INT, valid_from DATE, "
                             "known_at TIMESTAMP)"))  # fmt: skip
        conn.execute(sa.text("INSERT INTO price_daily VALUES (1, '2027-01-04', "
                             "'2027-01-04 22:00:00'), "
                             "(1, '2027-01-04', '2027-01-06 09:00:00')"))  # fmt: skip
        got = _known_at(conn, 1, date(2027, 1, 4), datetime(2027, 1, 5, 7, 30, tzinfo=UTC))
    assert got is not None and got.startswith("2027-01-04")
