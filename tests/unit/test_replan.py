"""Preregistro 2.7c: plan extra cuando una orden caduca sin ejecutarse y la cartera queda fuera de
banda (el caso del arranque 2015-10 de la tercera ejecución de la puerta)."""

from __future__ import annotations

from datetime import date
from typing import Any

from inversion.risk.system import load_system
from inversion.runtime.daily import class_weights, replan_due

SYS = load_system()
PLAN = {"day": date(2027, 12, 1), "orders": [{"order_ref": "a"}]}
OK = {"renta_variable": 0.30, "bonos_gobierno": 0.35, "oro": 0.15, "liquidez": 0.20}
LOW_RV = {"renta_variable": 0.222, "bonos_gobierno": 0.43, "oro": 0.15, "liquidez": 0.198}


EXPIRY = date(2027, 12, 8)  # quinta sesión tras el 1-12-2027: su cierre es el último intento


def test_an_unfilled_order_out_of_band_triggers_a_replan_the_day_it_expires() -> None:
    why = replan_due(SYS, PLAN, set(), EXPIRY, LOW_RV, 6727.0, 0.10, 5)
    assert why and "renta_variable 0.222" in why


def test_no_replan_before_or_after_expiry_if_filled_in_band_or_too_small() -> None:
    assert replan_due(SYS, PLAN, set(), date(2027, 12, 7), LOW_RV, 6727.0, 0.10, 5) is None
    # Solo el día en que caduca: no semanas después por una orden que nunca se ejecutará.
    assert replan_due(SYS, PLAN, set(), date(2027, 12, 9), LOW_RV, 6727.0, 0.10, 5) is None
    assert replan_due(SYS, PLAN, set(), date(2027, 12, 20), LOW_RV, 6727.0, 0.10, 5) is None
    assert replan_due(SYS, PLAN, {"a"}, EXPIRY, LOW_RV, 6727.0, 0.10, 5) is None
    assert replan_due(SYS, PLAN, set(), EXPIRY, OK, 6727.0, 0.10, 5) is None
    assert replan_due(SYS, PLAN, set(), EXPIRY, LOW_RV, 6000.0, 0.10, 5) is None


def test_in_an_emergency_the_emergency_limits_apply() -> None:
    """Revisión del 2026-12-04: en emergencia la renta variable puede bajar a su mínimo de
    emergencia; un 10 % no es estar fuera de banda."""
    em = {"renta_variable": 0.10, "bonos_gobierno": 0.40, "oro": 0.15, "liquidez": 0.35}
    assert replan_due(SYS, PLAN, set(), EXPIRY, em, 9000.0, 0.10, 5)
    assert replan_due(SYS, PLAN, set(), EXPIRY, em, 9000.0, 0.10, 5, emergency=True) is None


def test_spain_above_its_band_within_equity_also_counts() -> None:
    assert replan_due(SYS, PLAN, set(), EXPIRY, OK, 9000.0, 0.23, 5)


def test_class_weights_by_limit_class_and_no_price_means_no_valuation() -> None:
    ids = {c: i for i, c in enumerate(SYS.classes, start=1)}
    pos = {ids["rv"]: 10.0, ids["es"]: 2.0, ids["mon"]: 5.0}
    px: dict[int, float | None] = {ids["rv"]: 100.0, ids["es"]: 50.0, ids["mon"]: 100.0}
    w, nav, spain = class_weights(SYS, pos, 400.0, px, ids)
    assert nav == 2000.0 and abs(w["renta_variable"] - 0.55) < 1e-12
    assert abs(w["liquidez"] - 0.45) < 1e-12 and abs(spain - 100 / 1100) < 1e-12
    px[ids["es"]] = None
    assert class_weights(SYS, pos, 400.0, px, ids)[1] == 0.0


def test_band_breaches_lists_each_class_out_of_band() -> None:
    from inversion.runtime.daily import band_breaches

    assert band_breaches(SYS, OK, 0.10) == []
    assert [n for n, _x in band_breaches(SYS, LOW_RV, 0.10)] == ["renta_variable"]
    assert band_breaches(SYS, OK, 0.23)  # España por encima de su banda dentro de la RV


def test_the_band_watch_alerts_once_per_episode_without_trading(monkeypatch: Any) -> None:
    """Fase 4 (plan 4.5): solo aviso, una vez por episodio; nada por debajo del patrimonio en que
    la orden mínima permite corregir; los cierres se leen hasta el día de la decisión."""
    from datetime import UTC, datetime
    from types import SimpleNamespace as NS

    import sqlalchemy as sa

    import inversion.runtime.daily as DL
    from inversion.db.schema import alert, order_submission

    eng = sa.create_engine("sqlite://")
    alert.create(eng)
    order_submission.create(eng)
    seen: list[date] = []

    def close(_market: Any, _iid: int, d: date) -> float:
        seen.append(d)
        return 1.0

    nav = {"v": 9000.0}
    monkeypatch.setattr(DL, "replay", lambda *a, **k: NS(positions=lambda: {1: 1.0}, cash=0.0))
    monkeypatch.setattr(DL, "last_close_eur", close)
    monkeypatch.setattr(DL, "class_weights", lambda *a: (LOW_RV, nav["v"], 0.10))
    ctx = NS(tax_cfg=None, market=None, ids={})
    day = date(2027, 12, 14)
    at = datetime(2027, 12, 14, 7, 30, tzinfo=UTC)
    with eng.begin() as conn:
        for k in range(3):  # tres mañanas seguidas con el mismo episodio: un solo aviso
            DL._band_watch(conn, "ibkr_paper", SYS, ctx, day, [], False,
                           at.replace(day=14 + k))  # fmt: skip
        rows = conn.execute(sa.select(alert.c.kind, alert.c.level, alert.c.message)).all()
        assert [(k, lv) for k, lv, _m in rows] == [("fuera_de_banda", "aviso")]
        assert "renta_variable" in rows[0][2]
        assert not conn.execute(sa.select(sa.func.count()).select_from(order_submission)).scalar()
    assert seen and all(d <= day for d in seen)  # sin datos posteriores a la decisión
    nav["v"] = 5000.0  # por debajo de ≈ 6.667 €: la orden mínima no permite corregir
    with eng.begin() as conn:
        conn.execute(alert.delete())
        DL._band_watch(conn, "ibkr_paper", SYS, ctx, day, [], False, at)
        assert not conn.execute(sa.select(sa.func.count()).select_from(alert)).scalar()


def test_a_strong_equity_drop_alerts_once_without_lookahead() -> None:
    """Aviso de caída fuerte (petición del titular, 2026-12-17): solo aviso, una vez por sesión, y
    solo con cierres hasta el día de la decisión."""
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace as NS

    import sqlalchemy as sa

    import inversion.runtime.daily as DL
    from inversion.db.schema import alert

    closes = {date(2027, 3, 1): 100.0, date(2027, 3, 2): 94.0, date(2027, 3, 3): 80.0}

    def last_valid(_iid: int, d: date) -> tuple[date, float] | None:
        known = [(k, v) for k, v in closes.items() if k <= d]
        return max(known) if known else None

    ctx = NS(ids={c: i for i, c in enumerate(SYS.equity, 1)}, market=NS(last_valid=last_valid))
    eng = sa.create_engine("sqlite://")
    alert.create(eng)
    at = datetime(2027, 3, 3, 7, tzinfo=UTC)
    with eng.begin() as conn:
        DL._drop_watch(conn, "ibkr_paper", SYS, ctx, date(2027, 3, 1), at)
        assert not conn.execute(sa.select(sa.func.count()).select_from(alert)).scalar()
        # El 2-3 cae un 6 %: se ve con el cierre del 2-3, no antes; la caída del 3-3 aún no se usa.
        for k in range(2):
            DL._drop_watch(conn, "ibkr_paper", SYS, ctx, date(2027, 3, 2), at + timedelta(hours=k))
        msgs = conn.execute(sa.select(alert.c.message)).scalars().all()
        assert len(msgs) == len(SYS.equity) and all(
            "-6.0%" in m and "2027-03-02" in m for m in msgs
        )
