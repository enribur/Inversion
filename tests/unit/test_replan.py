"""Preregistro 2.7c: plan extra cuando una orden caduca sin ejecutarse y la cartera queda fuera de
banda (el caso del arranque 2015-10 de la tercera ejecución de la puerta)."""

from __future__ import annotations

from datetime import date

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
