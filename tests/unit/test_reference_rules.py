"""Reglas de las estrategias de referencia (docs/plan_hito_0_8.md §1)."""

from __future__ import annotations

import math
from datetime import date, timedelta

import pandas as pd
import pytest

from inversion.reference import longrun, rules


def test_inverse_realized_vol_ignores_gaps() -> None:
    # Misma varianza diaria; "b" agrupa los días de dos en dos (un día de cada dos sin negociación).
    a = [0.01, -0.01] * 50
    b = [0.01 * math.sqrt(2), -0.01 * math.sqrt(2)] * 25
    w = rules.inverse_realized_vol({"a": a, "b": b}, 20)
    assert w["a"] == pytest.approx(0.5) and w["b"] == pytest.approx(0.5)
    assert rules.inverse_realized_vol({"a": a, "b": b[:10]}, 20) == {}  # pocos datos: abstención


def test_year_window_and_trailing_return() -> None:
    day = date(2024, 6, 3)
    pts = [(day - timedelta(days=400), 90.0), (day - timedelta(days=370), 100.0), (day, 110.0)]
    w = rules.year_window(pts, day)
    assert w[0] == (day - timedelta(days=370), 100.0)
    assert rules.trailing_return(w) == pytest.approx(0.10)
    # Cierre de referencia más de 60 días anterior al inicio de la ventana: abstención.
    assert rules.year_window([(day - timedelta(days=500), 1.0), (day, 2.0)], day) == []
    # Nunca usa puntos posteriores al día de decisión.
    assert rules.year_window([*pts, (day + timedelta(days=1), 1e9)], day)[-1] == (day, 110.0)


def test_trend_abstains_without_cash_or_data() -> None:
    assert rules.trend({"rv": 0.1, "bonos": -0.02, "oro": None}, 0.0) == {
        "rv": pytest.approx(1 / 3)
    }
    assert rules.trend({"rv": 0.1}, None) == {}


def test_longrun_uses_only_past_months() -> None:
    """No-lookahead de la historia larga: cambiar el futuro no cambia los pesos del pasado."""
    idx = pd.date_range("2000-01-01", periods=120, freq="MS")
    base = pd.DataFrame(
        {
            "rv": [0.01 * math.sin(i) for i in range(120)],
            "bonos": [0.003 + 0.002 * math.sin(i / 3) for i in range(120)],
            "oro": [0.005 * math.cos(i) for i in range(120)],
            "cash": [0.001] * 120,
        },
        index=idx,
    )
    poisoned = base.copy()
    poisoned.loc[idx[80] :, "rv"] = [0.5 + 0.1 * math.sin(i) for i in range(40)]
    for name in ("paridad_de_riesgo", "tendencia", "cartera_permanente"):
        a, b = longrun.run(base, name), longrun.run(poisoned, name)
        cut = idx[80]
        pd.testing.assert_frame_equal(
            a.weights[a.weights.index <= cut], b.weights[b.weights.index <= cut]
        )
        assert a.returns[a.returns.index < cut].equals(b.returns[b.returns.index < cut])


def test_permanent_rebalances_only_in_january() -> None:
    idx = pd.date_range("2000-01-01", periods=24, freq="MS")
    df = pd.DataFrame(
        {"rv": [0.05] * 24, "bonos": [0.0] * 24, "oro": [0.0] * 24, "cash": [0.0] * 24}, index=idx
    )
    w = longrun.run(df, "cartera_permanente").weights
    assert w.loc[idx[0], "rv"] == pytest.approx(0.25) and w.loc[idx[12], "rv"] == pytest.approx(
        0.25
    )
    assert w.loc[idx[6], "rv"] > 0.25  # deriva entre rebalanceos


def test_trend_all_cash_is_a_decision_not_missing_data() -> None:
    """Regresión: todo en liquidez no puede confundirse con falta de datos (retrasaba el inicio)."""
    idx = pd.date_range("2000-01-01", periods=30, freq="MS")
    neg = [-0.01] * 30
    df = pd.DataFrame({"rv": neg, "bonos": neg, "oro": neg, "cash": [0.001] * 30}, index=idx)
    r = longrun.run(df, "tendencia")
    assert r.returns.index[0] == idx[12]  # primer mes con 12 meses de historia
    assert (r.weights.sum(axis=1) == 0).all()
