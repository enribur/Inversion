"""Potencia del criterio motor ↔ cálculo independiente (auditoría 2026-12-02).

Los criterios (mismos pesos en cada decisión y diferencia anual < 0,5 pp) tienen que detectar
errores sembrados: un día de lookahead y cinco sesiones de retraso en la ejecución.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

import pandas as pd

from inversion.reference import independent

START, END = date(2016, 1, 4), date(2021, 12, 31)


def _data() -> tuple[pd.DataFrame, pd.Series]:
    days = [START - timedelta(days=500) + timedelta(n) for n in range(2700)]
    days = [d for d in days if d.weekday() < 5 and d <= END]
    cols = {}
    for j, k in enumerate(independent.CLASSES):
        p, vals = 100.0, []
        for n, _ in enumerate(days):
            # tendencias que cambian de signo y saltos diarios para que un día importe
            p *= math.exp(0.004 * math.sin(n / (40 + 15 * j)) + 0.01 * math.sin(n * 1.7 + j))
            vals.append(p)
        cols[k] = vals
    rates = pd.Series(1.0 + 0.5 * pd.Series(range(len(days))).map(lambda n: math.sin(n / 90)))
    rates.index = days
    return pd.DataFrame(cols, index=days), rates


def _flags(name: str, **seed: int) -> tuple[float, int]:
    closes, rates = _data()
    base_nav, base_w, base_x = independent.run(closes, rates, name, START, END, 1e5)
    nav, w, x = independent.run(closes, rates, name, START, END, 1e5, **seed)
    max_pp, w_differ, x_differ, _ = independent.compare(base_nav, base_w, nav, w, base_x, x)
    return max_pp, w_differ + x_differ


def _detected(name: str, **seed: int) -> bool:
    max_pp, differ = _flags(name, **seed)
    return differ > 0 or max_pp >= 0.5


def test_identical_runs_pass() -> None:
    for name in ("60_40", "cartera_permanente", "paridad_de_riesgo", "tendencia"):
        assert _flags(name) == (0.0, 0)


def test_one_day_lookahead_is_detected_where_weights_depend_on_data() -> None:
    assert _detected("paridad_de_riesgo", lookahead=1)
    assert _detected("tendencia", lookahead=1)


def test_five_session_delay_is_detected() -> None:
    """Por la fecha de ejecución: la rentabilidad anual sola no lo distinguía en paridad de
    riesgo ni en la cartera permanente."""
    for name in ("60_40", "cartera_permanente", "paridad_de_riesgo", "tendencia"):
        assert _detected(name, delay=6), name
    for name in ("60_40", "paridad_de_riesgo", "tendencia"):
        assert _detected(name, delay=2), name  # incluso una sesión de retraso
