"""Estrategia del motor diario con la regla de supervivencia del 1.5b (revisión 4).

Cada sesión, al cierre, actualiza la caída desde el máximo de la cartera con los pesos objetivo
vigentes y las rentabilidades del día; con la tabla S del mes (historia mensual hasta el mes
anterior, punto en el tiempo) busca el escalón más arriesgado que cabe en el colchón y avanza
hacia él sin pasar del cambio máximo por clase y mes. Si cambia de escalón, rebalancea ese día y
vende lo que baja de objetivo aunque no pase la banda. Supuesto declarado: la caída se mide sobre
la cartera de referencia (pesos objetivo reequilibrados cada día), no sobre la real con deriva.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from numpy.typing import NDArray

from inversion.backtest.engine import first_session_of_month
from inversion.pit.api import PitView
from inversion.risk.survival import check_ladder, move, required_step

Array = NDArray[np.float64]


@dataclass
class SurvivalWeights:
    classes: Sequence[str]
    ids: dict[str, int]  # clase → instrumento
    steps: Sequence[Array]  # escalera (pesos por clase, en el orden de `classes`)
    daily_returns: Mapping[date, Array]  # rentabilidad de cada clase el día
    s_by_month: Mapping[tuple[int, int], Array]  # (año, mes) → S de cada escalón
    max_dd: float = 0.25
    max_change: float = 0.10
    act: bool = True
    name: str = "moderado_supervivencia"
    tables: frozenset[str] = frozenset({"price_daily"})
    step: int = 0
    level: float = 1.0
    peak: float = 1.0
    _month: tuple[int, int] = (0, 0)
    _used: Array = field(default_factory=lambda: np.zeros(0))
    _force: frozenset[int] = frozenset()
    log: list[tuple[str, int, float]] = field(default_factory=list)
    days_reduced: int = 0
    worst_dd: float = 0.0

    def __post_init__(self) -> None:
        check_ladder(self.steps, self.max_change)

    def is_rebalance_day(self, day: date, prev: date | None) -> bool:
        r = self.daily_returns.get(day)
        if r is not None:
            self.level *= 1.0 + float(self.steps[self.step] @ r)
            self.peak = max(self.peak, self.level)
        dd = 1.0 - self.level / self.peak
        self.worst_dd = max(self.worst_dd, dd)
        month = (day.year, day.month)
        if month != self._month or len(self._used) == 0:
            self._month, self._used = month, np.zeros(len(self.classes))
        changed = False
        s = self.s_by_month.get(month)
        if self.act and s is None:
            raise KeyError(
                f"sin tabla S para {month}: la regla no puede quedar inactiva en silencio"
            )
        if self.act and s is not None:
            before = self.step
            target = required_step(s, dd, self.max_dd)
            self.step, self._used = move(self.step, target, self.steps, self._used,
                                         self.max_change)  # fmt: skip
            if self.step != before:
                changed = True
                old, new = self.steps[before], self.steps[self.step]
                self._force = frozenset(self.ids[c] for j, c in enumerate(self.classes)
                                        if new[j] < old[j] - 1e-12)  # fmt: skip
                self.log.append((str(day), self.step, dd))
        self.days_reduced += self.step > 0
        return first_session_of_month(day, prev) or changed

    def target_weights(self, view: PitView, day: date) -> dict[int, float]:
        del view, day
        w = self.steps[self.step]
        return {self.ids[c]: float(w[j]) for j, c in enumerate(self.classes)}

    def order_constraints(self, day: date) -> tuple[frozenset[int], frozenset[int]]:
        del day
        force, self._force = self._force, frozenset()
        return frozenset(), force
