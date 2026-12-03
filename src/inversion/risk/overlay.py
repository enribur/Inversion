"""Estrategia del motor diario con la regla de caída del 1.5b (Risk Engine en el backtest).

Envuelve los pesos fijos de la decisión 10. Cada sesión, al cierre, lee la fila de decisión ya
calculada punto en el tiempo (`decision.decision_row`), avanza la máquina de estados del oro y,
si cambia el escalón, rebalancea ese día. Supuesto declarado: la regla mide la cartera de
referencia (pesos objetivo reequilibrados cada día), no los pesos reales con deriva.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from inversion.backtest.engine import first_session_of_month
from inversion.pit.api import PitView
from inversion.risk.limits import GoldOverlay, gold_weights


@dataclass
class RiskLimitedWeights:
    base: dict[str, float]  # pesos objetivo por clase (decisión 10)
    ids: dict[str, int]  # clase → instrumento
    rows: Mapping[date, Mapping[str, Any]]  # decisión de cada día (al cierre)
    overlay: GoldOverlay
    act: bool = True  # False = «sin acciones»: solo registra
    name: str = "moderado_con_limites"
    tables: frozenset[str] = frozenset({"price_daily"})
    veto: bool = False
    no_data: bool = False
    _force: bool = False
    days_over: int = 0
    days_no_data: int = 0
    alerts: list[str] = field(default_factory=list)

    def is_rebalance_day(self, day: date, prev: date | None) -> bool:
        row = self.rows.get(day)
        changed = False
        if row is not None and self.act:
            before = self.overlay.idx
            ratios = [float(row[f"ratio_{g}"]) for g in self.overlay.levels]
            self.veto = self.overlay.update(str(day), (day.year, day.month), ratios)
            self.no_data = bool(row["sin_datos"])
            changed = self.overlay.idx != before
            self._force = self._force or self.overlay.idx > before
            self.days_over += self.veto
            self.days_no_data += self.no_data
            if self.veto and self.overlay.idx == len(self.overlay.levels) - 1:
                self.alerts.append(f"{day}: límite superado con el oro a 0; la renta variable "
                                   "está en su mínimo")  # fmt: skip
        return first_session_of_month(day, prev) or changed

    def target_weights(self, view: PitView, day: date) -> dict[int, float]:
        del view, day
        w = gold_weights(self.base, self.overlay.gold)
        return {self.ids[k]: v for k, v in w.items() if v > 0 or k == "oro"}

    def order_constraints(self, day: date) -> tuple[frozenset[int], frozenset[int]]:
        del day
        no_buy: set[int] = set()
        if self.veto:
            no_buy.add(self.ids["oro"])
        if self.no_data:
            no_buy |= {i for k, i in self.ids.items() if k != "mon"}
        force = frozenset({self.ids["oro"]}) if self._force else frozenset()
        self._force = False
        return frozenset(no_buy), force
