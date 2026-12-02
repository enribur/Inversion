"""Reglas de las estrategias de referencia, preregistradas en docs/plan_hito_0_8.md §1.

Funciones puras sobre listas de números: las usan el motor (con su vista PIT), el cálculo
vectorizado mensual de la historia larga y el cálculo diario independiente. Sin parámetros
ajustables.
"""

from __future__ import annotations

import itertools
import math
import statistics
from collections.abc import Mapping, Sequence
from datetime import date, timedelta

RISKY = ("rv", "bonos", "oro")  # renta variable global, bonos euro 3-7, oro
SIXTY_FORTY = {"rv": 0.6, "bonos": 0.4}
PERMANENT = {"rv": 0.25, "bonos": 0.25, "oro": 0.25}  # + 25 % de liquidez (lo que no se invierte)

# Ventanas preregistradas
RP_MONTHS = 36  # paridad de riesgo, historia larga
TREND_MONTHS = 12
# Periodo diario: "252 sesiones" se aplica como el último año natural (365 días). Aclaración del
# 2026-12-02, antes de ver resultados: el ETF de bonos no negocia muchos días (2010-2018) y 252
# sesiones CON negociación llegaban a cubrir tres años; los dos cálculos lo leían distinto.
WINDOW_DAYS = 365
MAX_BASE_GAP_DAYS = 60  # el cierre de referencia de hace un año no puede ser más antiguo
MIN_DAILY_OBS = 20


def inverse_volatility(returns: Mapping[str, Sequence[float]], min_obs: int) -> dict[str, float]:
    """Pesos ∝ 1/volatilidad, sumando 1. Vacío si alguna clase no tiene datos suficientes."""
    inv = {}
    for k, r in returns.items():
        if len(r) < min_obs:
            return {}
        vol = statistics.pstdev(r)
        if not vol > 0:
            return {}
        inv[k] = 1 / vol
    total = sum(inv.values())
    return {k: v / total for k, v in inv.items()}


def trend(trailing: Mapping[str, float | None], cash: float | None) -> dict[str, float]:
    """Cada clase pesa 1/n si su rentabilidad del periodo supera a la liquidez; si no, liquidez.

    Sin dato de una clase o de la liquidez, la clase no se compra (abstención, no se inventa).
    """
    share = 1 / len(trailing)
    if cash is None:
        return {}
    return {k: share for k, r in trailing.items() if r is not None and r > cash}


def log_returns(levels: Sequence[float]) -> list[float]:
    return [math.log(b / a) for a, b in itertools.pairwise(levels) if a > 0 and b > 0]


def inverse_realized_vol(returns: Mapping[str, Sequence[float]], min_obs: int) -> dict[str, float]:
    """Pesos ∝ 1/√(Σ r²) en una misma ventana de tiempo para todas las clases.

    La suma de cuadrados no depende de cuántos días sin negociación agrupe cada rentabilidad (la
    de varios días equivale a la suma de las diarias), a diferencia de la desviación típica por
    observación.
    """
    inv = {}
    for k, r in returns.items():
        if len(r) < min_obs:
            return {}
        ss = math.fsum(x * x for x in r)
        if not ss > 0:
            return {}
        inv[k] = 1 / math.sqrt(ss)
    total = sum(inv.values())
    return {k: v / total for k, v in inv.items()}


def year_window(points: Sequence[tuple[date, float]], day: date) -> list[tuple[date, float]]:
    """Cierre de referencia (el último en o antes de `day` − 365 días) y siguientes hasta `day`.

    Vacío si no hay cierre de referencia o es demasiado antiguo (abstención).
    """
    start = day - timedelta(days=WINDOW_DAYS)
    pts = sorted(p for p in points if p[0] <= day)
    base = [p for p in pts if p[0] <= start]
    if not base or (start - base[-1][0]).days > MAX_BASE_GAP_DAYS:
        return []
    return [base[-1], *[p for p in pts if p[0] > start]]


def trailing_return(window: Sequence[tuple[date, float]]) -> float | None:
    return window[-1][1] / window[0][1] - 1 if len(window) >= 2 else None
