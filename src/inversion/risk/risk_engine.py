"""Risk Engine del runtime (hito 2.2, revisado): decide los pesos objetivo y puede vetarlos.

Cada sesión, al cierre:
1. **Abstención** si falta el precio de alguna clase, es más antiguo de lo permitido en el
   calendario de SU bolsa o ese calendario no llega al día: no hay decisión y se mantienen los
   objetivos vigentes (no se inventan datos).
2. **Regla de supervivencia v4, una vez por mes y por clave de mes.** La decisión del mes queda
   pendiente hasta la primera sesión del mes con datos válidos (una abstención el día 1 no se salta
   la regla todo el mes) y se toma con la caída de la cartera REAL al cierre anterior. Otra llamada
   en el mismo mes no hace nada: relanzar el proceso no avanza dos escalones.
3. **Veto**: objetivos dentro de `risk_limits.yaml` leído sobre objetivos (en emergencia, con los
   límites de emergencia), banda de España, liquidez mínima y cambio máximo por clase y mes (el más
   estricto entre el sistema y el titular).
4. **Configuración incoherente** con el sistema congelado (un escalón fuera de los límites, o un
   salto entre escalones mayor que el tope mensual del titular): ni arreglos ni aumentos de riesgo;
   la regla solo puede reducirlo (con el tope del sistema validado, para que un tope más estricto no
   la bloquee), y cada día se alerta. Esa reducción no pasa por el veto: es deliberado.

El estado (escalón, objetivos y último mes decidido) se guarda en `risk_decision` (solo altas) y se
reconstruye desde ahí con `RiskEngine.restore`: un reinicio no devuelve el motor al escalón 0.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import sqlalchemy as sa
from numpy.typing import NDArray

from inversion.core.enums import AssetClass
from inversion.db.schema import risk_decision
from inversion.risk.survival import move, required_step
from inversion.risk.system import System

Array = NDArray[np.float64]
TOL = 1e-9


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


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
    month: str | None = None  # mes cuya decisión mensual se tomó aquí


@dataclass
class RiskEngine:
    system: System
    max_age_sessions: int = 0
    step: int = 0
    targets: dict[str, float] | None = None  # objetivos vigentes
    decided_month: str | None = None  # último mes con decisión mensual tomada
    blocked: str | None = None  # estado guardado que no encaja con la configuración vigente
    log: list[Decision] = field(default_factory=list)

    @property
    def cap(self) -> float:
        """Tope de cambio por clase y mes: el más estricto entre el sistema y el titular."""
        return min(self.system.max_change, self.system.limits.max_monthly_change_per_class)

    def decide(
        self,
        day: date,
        drawdown_prev: float,
        s_table: Array | None,
        data_dates: Mapping[str, date],
        sessions: Mapping[str, Sequence[date]],
    ) -> Decision:
        """`drawdown_prev`: caída (≥ 0) de la cartera real al cierre anterior. `s_table`: tabla S
        del mes (historia anterior al mes). `data_dates`: fecha del último precio de cada clase.
        `sessions[clase]`: calendario publicado de SU bolsa, que tiene que llegar al menos a `day`
        (las sesiones futuras conocidas cuentan: así un festivo local no parece un calendario
        desactualizado)."""
        sys = self.system
        month = month_key(day)
        due = self.decided_month != month or self.targets is None
        stale = self.blocked or self._stale(day, data_dates, sessions)
        if stale:
            why = "abstención por datos" + ("; decisión del mes pendiente" if due else "")
            return self._record(Decision(day, self.step, dict(self.targets or {}), self.step > 0,
                                         abstain=stale, reason=why,
                                         config_sha=sys.config_sha))  # fmt: skip
        incoherent = self.incoherences()
        alert = ("configuración incoherente: " + " | ".join(incoherent)) if incoherent else ""
        if not due:
            assert self.targets is not None
            return self._record(Decision(day, self.step, dict(self.targets), self.step > 0,
                                         vetoes=(alert,) if alert else (),
                                         reason="mes ya decidido",
                                         config_sha=sys.config_sha))  # fmt: skip
        if s_table is None:
            raise KeyError(f"sin tabla S para {month}: la regla no puede quedar inactiva")
        target = required_step(s_table, drawdown_prev, sys.max_dd)
        cap = sys.max_change if incoherent else self.cap
        step, _ = move(self.step, target, list(sys.steps), np.zeros(len(sys.classes)), cap)
        reason = f"caída {drawdown_prev:.3f}: escalón requerido {target}, alcanzable {step}"
        if incoherent and self.targets is not None:
            self.decided_month = month
            if step > self.step:
                self.step, self.targets = step, sys.weights(step)
                return self._record(Decision(day, step, dict(self.targets), True, changed=True,
                                             vetoes=(alert,), reason=f"{reason}; solo reducción",
                                             config_sha=sys.config_sha, month=month))  # fmt: skip
            return self._record(Decision(day, self.step, dict(self.targets), self.step > 0,
                                         abstain=alert, vetoes=(alert,), reason=reason,
                                         config_sha=sys.config_sha, month=month))  # fmt: skip
        proposal = sys.weights(step)
        vetoes = self.check(proposal, step > 0, self.targets)
        if vetoes:
            if self.targets is None:
                # Sin objetivos vigentes no hay nada que mantener: el mes sigue pendiente.
                return self._record(Decision(day, self.step, {}, False,
                                             abstain="veto sin objetivos vigentes",
                                             vetoes=tuple(vetoes),
                                             config_sha=sys.config_sha))  # fmt: skip
            self.decided_month = month
            return self._record(Decision(day, self.step, dict(self.targets), self.step > 0,
                                         vetoes=tuple(vetoes), reason="veto: se mantienen",
                                         config_sha=sys.config_sha, month=month))  # fmt: skip
        changed = self.targets is None or step != self.step
        self.step, self.targets, self.decided_month = step, proposal, month
        return self._record(Decision(day, step, dict(proposal), step > 0, changed=changed,
                                     reason=reason, config_sha=sys.config_sha,
                                     month=month))  # fmt: skip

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
                if d > self.cap + TOL:
                    out.append(f"{c}: cambio de {d:.4f} > {self.cap}")
        return out

    def incoherences(self) -> list[str]:
        """Contradicciones entre el sistema congelado y los límites vigentes: escalones fuera de
        límites (la mezcla con los normales; los demás, con los de emergencia) y saltos entre
        escalones consecutivos mayores que el tope mensual. Vacía si es coherente."""
        sys = self.system
        out = []
        for i in range(len(sys.steps)):
            bad = self.check(sys.weights(i), i > 0, None)
            if bad:
                out.append(f"escalón {i}: {'; '.join(bad)}")
        for i in range(len(sys.steps) - 1):
            jump = float(np.abs(np.asarray(sys.steps[i + 1]) - np.asarray(sys.steps[i])).max())
            if jump > self.cap + TOL:
                out.append(f"salto {i}→{i + 1} de {jump:.4f} > tope mensual {self.cap}")
        return out

    def _stale(
        self, day: date, data_dates: Mapping[str, date], sessions: Mapping[str, Sequence[date]]
    ) -> str:
        missing = [c for c in self.system.classes if c not in data_dates]
        if missing:
            return f"sin precio: {', '.join(missing)}"
        old = []
        for c in self.system.classes:
            d, cal = data_dates[c], sessions.get(c, ())
            if not cal or max(cal) < day:
                # Un calendario que no llega al día haría pasar un precio antiguo por fresco.
                old.append(f"{c} (calendario sin cubrir el {day})")
                continue
            age = sum(1 for x in cal if d < x <= day)
            if d > day or age > self.max_age_sessions:
                old.append(f"{c} ({d})")
        return f"precio antiguo: {', '.join(old)}" if old else ""

    def _record(self, d: Decision) -> Decision:
        self.log.append(d)
        return d

    # --- Persistencia ---------------------------------------------------------------------------

    @classmethod
    def restore(
        cls,
        system: System,
        conn: sa.Connection,
        account: str,
        max_age_sessions: int = 0,
        before_id: int | None = None,
    ) -> RiskEngine:
        """Motor con el estado de las decisiones guardadas de la cuenta (nuevo si no hay).
        `before_id`: solo las decisiones anteriores a esa (diario: recalcular una decisión)."""
        eng = cls(system, max_age_sessions)
        q = sa.select(risk_decision).where(risk_decision.c.account == account)
        if before_id is not None:
            q = q.where(risk_decision.c.id < before_id)
        rows = conn.execute(q.order_by(risk_decision.c.id)).mappings().all()
        sha = None
        for r in rows:
            if r["targets"]:
                eng.step = int(r["step"])
                eng.targets = {k: float(v) for k, v in r["targets"].items()}
                sha = str(r["config_sha"])
            if r["month"] is not None:
                eng.decided_month = str(r["month"])
        if eng.targets is not None and sha != system.config_sha:
            # La configuración cambió desde la última decisión (p. ej., el titular endureció un
            # límite). Si los objetivos vigentes son un escalón de la escalera nueva, se sigue desde
            # ahí; si no, el escalón guardado no significa lo mismo: abstención y alerta, sin
            # traducirlo por nuestra cuenta (ningún parámetro cambia solo).
            same = [i for i in range(len(system.steps))
                    if all(abs(system.weights(i).get(c, -1.0) - w) < 1e-9
                           for c, w in eng.targets.items())]  # fmt: skip
            if same:
                eng.step = min(same, key=lambda i: abs(i - eng.step))
            else:
                eng.blocked = (f"configuración cambiada ({sha[:8] if sha else '?'} → "
                               f"{system.config_sha[:8]}): los objetivos vigentes no son ningún "
                               "escalón del sistema nuevo; revisión del titular")  # fmt: skip
        return eng


def save(conn: sa.Connection, account: str, d: Decision) -> int:
    """Guarda una decisión (solo altas; una decisión mensual por mes y cuenta); devuelve su id."""
    res = conn.execute(risk_decision.insert().values(
        account=account, day=d.day, month=d.month, step=d.step, targets=d.targets,
        emergency=d.emergency, abstain=d.abstain, vetoes=list(d.vetoes), changed=d.changed,
        reason=d.reason, config_sha=d.config_sha))  # fmt: skip
    pk = res.inserted_primary_key
    assert pk is not None
    return int(pk[0])
