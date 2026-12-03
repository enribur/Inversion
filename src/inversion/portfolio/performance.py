"""Valor, rentabilidad (TWR) y caída de la cartera REAL (hito 2.1).

Hasta la Fase 1 la regla de supervivencia medía la caída sobre la cartera de referencia (pesos
objetivo reequilibrados cada día). Aquí se mide sobre lo que de verdad hay: títulos del libro ×
precio de cierre en euros conocido ese día, más la caja. Las aportaciones son flujos externos y no
cuentan como rentabilidad: método de participaciones, la misma convención que el motor (el flujo
entra al valor de la participación del día sin él).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import pandas as pd

from inversion.backtest.config import TaxConfig
from inversion.backtest.tax import TaxBook
from inversion.portfolio.ledger import Event, Kind, State, apply, ordered


@dataclass(frozen=True)
class Valuation:
    day: date
    nav: float
    cash: float
    flow: float  # aportaciones del día (flujo externo)
    unit_value: float


class MissingPrice(KeyError):
    """Falta el precio de un instrumento en cartera: el sistema se abstiene, no lo inventa."""


def valuations(
    events: Iterable[Event], prices: Mapping[date, Mapping[int, float]], days: Sequence[date],
    tax_cfg: TaxConfig,
) -> list[Valuation]:  # fmt: skip
    """Valoración al cierre de cada día de `days` (ordenados) con los movimientos de fecha valor
    ≤ ese día. `prices[día][instrumento]`: cierre en euros conocido ese día."""
    evs = ordered(events)
    state = State(TaxBook(tax_cfg))
    i, units, unit_value = 0, 0.0, 1.0
    out: list[Valuation] = []
    for day in days:
        flow = 0.0
        while i < len(evs) and evs[i].valid_from <= day:
            apply(state, evs[i])
            if evs[i].kind == Kind.APORTACION:
                flow += evs[i].cash_eur
            i += 1
        px = prices.get(day, {})
        nav = state.cash
        for iid, qty in state.positions().items():
            if iid not in px:
                raise MissingPrice(f"sin precio de {iid} el {day}: abstención")
            nav += qty * px[iid]
        if units > 0:
            pre = (nav - flow) / units
            if pre <= 0:
                raise ValueError(f"valor de la participación no positivo el {day}")
            unit_value = pre
        units += flow / unit_value
        if units > 0:
            unit_value = nav / units
        out.append(Valuation(day, nav, state.cash, flow, unit_value))
    return out


def twr_index(vals: Sequence[Valuation]) -> pd.Series:
    """Índice de rentabilidad (valor de la participación) desde que hay dinero."""
    s = pd.Series([v.unit_value for v in vals], index=pd.to_datetime([v.day for v in vals]))
    started = [v.nav > 0 or v.flow > 0 for v in vals]
    return s[pd.Series(started, index=s.index).cummax()]


def drawdown(index: pd.Series) -> float:
    """Caída actual desde el máximo (≥ 0)."""
    return float(1.0 - index.iloc[-1] / index.cummax().iloc[-1]) if len(index) else 0.0


def max_drawdown(index: pd.Series) -> float:
    return float((1.0 - index / index.cummax()).max()) if len(index) else 0.0
