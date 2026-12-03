"""Estrategia del motor diario con la regla de supervivencia del 1.5b (revisión 4).

Cada sesión, al cierre, actualiza la caída desde el máximo de la cartera con los pesos objetivo
vigentes y las rentabilidades del día. Solo en la primera sesión de cada mes (como la regla
validada en el 1.5b), con la caída al cierre anterior y la tabla S del mes (historia mensual hasta
el mes anterior, punto en el tiempo), busca el escalón más arriesgado que cabe en el colchón y
avanza hacia él sin pasar del cambio máximo por clase y mes; lo que baja de objetivo se vende
aunque no pase la banda. Supuesto declarado: la caída se mide sobre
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
    _force: frozenset[int] = frozenset()
    log: list[tuple[str, int, float]] = field(default_factory=list)
    days_reduced: int = 0
    worst_dd: float = 0.0

    def __post_init__(self) -> None:
        check_ladder(self.steps, self.max_change)

    def is_rebalance_day(self, day: date, prev: date | None) -> bool:
        # Caída al cierre ANTERIOR: la misma información con la que decide el simulador validado
        # (fin del mes anterior). La rentabilidad de hoy se acumula con los pesos vigentes.
        dd_prev = 1.0 - self.level / self.peak
        r = self.daily_returns.get(day)
        if r is not None:
            self.level *= 1.0 + float(self.steps[self.step] @ r)
            self.peak = max(self.peak, self.level)
        self.worst_dd = max(self.worst_dd, 1.0 - self.level / self.peak)
        monthly = first_session_of_month(day, prev)
        month = (day.year, day.month)
        s = self.s_by_month.get(month)
        if self.act and monthly and s is None:
            raise KeyError(
                f"sin tabla S para {month}: la regla no puede quedar inactiva en silencio"
            )
        # Solo en la primera sesión del mes, como la regla validada en el 1.5b (decidir cada día
        # baja y sube de escalón alrededor del umbral: más operaciones y una regla no validada).
        if self.act and monthly and s is not None:
            before = self.step
            target = required_step(s, dd_prev, self.max_dd)
            self.step, _ = move(self.step, target, self.steps, np.zeros(len(self.classes)),
                                self.max_change)  # fmt: skip
            if self.step != before:
                old, new = self.steps[before], self.steps[self.step]
                self._force = frozenset(self.ids[c] for j, c in enumerate(self.classes)
                                        if new[j] < old[j] - 1e-12)  # fmt: skip
                self.log.append((str(day), self.step, dd_prev))
        self.days_reduced += self.step > 0
        return monthly

    def target_weights(self, view: PitView, day: date) -> dict[int, float]:
        del view, day
        w = self.steps[self.step]
        return {self.ids[c]: float(w[j]) for j, c in enumerate(self.classes)}

    def order_constraints(self, day: date) -> tuple[frozenset[int], frozenset[int]]:
        del day
        force, self._force = self._force, frozenset()
        return frozenset(), force
