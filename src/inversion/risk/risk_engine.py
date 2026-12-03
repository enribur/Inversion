"""Risk Engine del runtime (hito 2.2): decide los pesos objetivo y puede vetarlos.

Cada sesión, al cierre:
1. **Abstención** si falta el precio de alguna clase o es más antiguo de lo permitido: no hay
   decisión y se mantienen los objetivos vigentes (no se inventan datos).
2. **Regla de supervivencia v4**, solo en la primera sesión del mes y con la caída de la cartera
   REAL al cierre anterior (la regla validada decide cada mes; plan de la Fase 2, hito 2.2).
3. **Veto**: los objetivos tienen que estar dentro de `risk_limits.yaml` leído sobre objetivos
   (en emergencia, cuando la regla actúa, con los límites de emergencia), la banda de España, la
   liquidez mínima y el cambio máximo por clase y mes. Si algo falla, se mantienen los objetivos
   vigentes y la decisión queda registrada con el motivo. El veto no se puede saltar desde aquí.

Cada decisión lleva la huella de la configuración con la que se tomó.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from numpy.typing import NDArray

from inversion.core.enums import AssetClass
from inversion.risk.survival import move, required_step
from inversion.risk.system import System

Array = NDArray[np.float64]
TOL = 1e-9


@dataclass(frozen=True)
class Decision:
    day: date
    step: int
    targets: dict[str, float]  # por clase del simulador
    emergency: bool
    abstain: str | None = None
    vetoes: tuple[str, ...] = ()
    changed: bool = False
    reason: str = ""
    config_sha: str = ""


@dataclass
class RiskEngine:
    system: System
    max_age_sessions: int = 0
    step: int = 0
    targets: dict[str, float] | None = None  # objetivos vigentes
    log: list[Decision] = field(default_factory=list)

    def decide(
        self,
        day: date,
        monthly: bool,
        drawdown_prev: float,
        s_table: Array | None,
        data_dates: Mapping[str, date],
        sessions: Sequence[date],
    ) -> Decision:
        """`drawdown_prev`: caída (≥ 0) de la cartera real al cierre anterior. `data_dates`: fecha
        del último precio de cada clase. `sessions`: sesiones hasta `day` incluida (para medir la
        antigüedad en sesiones)."""
        sys = self.system
        stale = self._stale(day, data_dates, sessions)
        if stale:
            return self._record(
                Decision(
                    day,
                    self.step,
                    dict(self.targets or {}),
                    self.step > 0,
                    abstain=stale,
                    reason="abstención por datos",
                    config_sha=sys.config_sha,
                )
            )
        step = self.step
        reason = "sin cambios"
        if monthly or self.targets is None:
            if s_table is None:
                raise KeyError(f"sin tabla S para {day:%Y-%m}: la regla no puede quedar inactiva")
            target = required_step(s_table, drawdown_prev, sys.max_dd)
            step, _ = move(
                self.step, target, list(sys.steps), np.zeros(len(sys.classes)), sys.max_change
            )
            reason = (
                f"caída {drawdown_prev:.3f}: escalón requerido {target}, alcanzable {step}"
                if step != self.step or target != self.step
                else "regla: sin cambios"
            )
        proposal = sys.weights(step)
        vetoes = self.check(proposal, step > 0, self.targets)
        if vetoes:
            if self.targets is None:
                return self._record(
                    Decision(
                        day,
                        self.step,
                        {},
                        False,
                        abstain="veto sin objetivos vigentes",
                        vetoes=tuple(vetoes),
                        config_sha=sys.config_sha,
                    )
                )
            return self._record(
                Decision(
                    day,
                    self.step,
                    dict(self.targets),
                    self.step > 0,
                    vetoes=tuple(vetoes),
                    reason="veto: se mantienen",
                    config_sha=sys.config_sha,
                )
            )
        changed = self.targets is None or step != self.step
        self.step, self.targets = step, proposal
        return self._record(
            Decision(
                day,
                step,
                dict(proposal),
                step > 0,
                changed=changed,
                reason=reason,
                config_sha=sys.config_sha,
            )
        )

    def check(
        self, targets: Mapping[str, float], emergency: bool, previous: Mapping[str, float] | None
    ) -> list[str]:
        """Motivos de veto de unos objetivos (lista vacía si se aceptan)."""
        sys, lim = self.system, self.system.limits
        out: list[str] = []
        total = sum(targets.values())
        if abs(total - 1.0) > 1e-6 or any(w < -TOL for w in targets.values()):
            out.append(f"pesos no válidos (suman {total:.6f} o hay negativos)")
        by_class: dict[AssetClass, float] = {}
        for c, w in targets.items():
            by_class[sys.limit_class[c]] = by_class.get(sys.limit_class[c], 0.0) + w
        for ac, w in by_class.items():
            band = lim.outer_limits.get(ac)
            if band is None:
                out.append(f"{ac.value}: clase fuera del universo permitido")
                continue
            lo, hi = band.min, band.max
            if emergency and ac == AssetClass.RENTA_VARIABLE:
                lo = min(lo, lim.drawdown.emergency_min_equity)
            if emergency and ac == AssetClass.LIQUIDEZ:
                hi = max(hi, lim.drawdown.emergency_max_liquidity)
            if not lo - TOL <= w <= hi + TOL:
                out.append(f"{ac.value} {w:.4f} fuera de [{lo:.2f}, {hi:.2f}]")
        if by_class.get(AssetClass.LIQUIDEZ, 0.0) < lim.min_liquidity - TOL:
            out.append(f"liquidez por debajo del mínimo {lim.min_liquidity:.2f}")
        equity = sum(targets.get(c, 0.0) for c in sys.equity)
        if equity > TOL:
            share = targets.get(sys.spain, 0.0) / equity
            b = lim.spain_band_within_equity
            if not b.min - TOL <= share <= b.max + TOL:
                out.append(f"España {share:.4f} de la renta variable fuera de [{b.min}, {b.max}]")
        if previous:
            for c in targets:
                d = abs(targets[c] - previous.get(c, 0.0))
                if d > lim.max_monthly_change_per_class + TOL:
                    out.append(f"{c}: cambio de {d:.4f} > {lim.max_monthly_change_per_class}")
        return out

    def _stale(self, day: date, data_dates: Mapping[str, date], sessions: Sequence[date]) -> str:
        missing = [c for c in self.system.classes if c not in data_dates]
        if missing:
            return f"sin precio: {', '.join(missing)}"
        idx = {d: i for i, d in enumerate(sessions)}
        if day not in idx:
            return f"{day} no es una sesión"
        old = []
        for c in self.system.classes:
            d = data_dates[c]
            age = idx[day] - idx[d] if d in idx else len(sessions)
            if d > day or age > self.max_age_sessions:
                old.append(f"{c} ({d})")
        return f"precio antiguo: {', '.join(old)}" if old else ""

    def _record(self, d: Decision) -> Decision:
        self.log.append(d)
        return d
