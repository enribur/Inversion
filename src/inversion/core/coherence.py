"""Informe de coherencia de los límites del titular (docs/diseno.md §15.1.1 y §19.3).

El sistema no decide por el titular: informa, con cifras, de si los límites configurados son
coherentes con la pérdida máxima declarada. Las pérdidas de estrés son supuestos conservadores
documentados (no previsiones) y se revisarán con la simulación de la Fase 1.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from inversion.core.config import Band, RiskLimits, load_risk_limits
from inversion.core.enums import AssetClass

# Supuestos de estrés (fracción de pérdida). Caída aislada de cripto similar a 2014, 2018 y 2022.
CRYPTO_ISOLATED_LOSS = 0.80
# Escenario conjunto tipo 2022: caída simultánea de acciones, bonos y cripto.
JOINT_STRESS_LOSS: dict[AssetClass, float] = {
    AssetClass.RENTA_VARIABLE: 0.20,
    AssetClass.BONOS_GOBIERNO: 0.15,
    AssetClass.BONOS_INFLACION: 0.10,
    AssetClass.ORO: 0.0,
    AssetClass.LIQUIDEZ: 0.0,
    AssetClass.TENDENCIA: 0.0,
    AssetClass.CRIPTO: 0.70,
}
WARNING_SHARE_OF_MARGIN = 0.5


class Severity(StrEnum):
    INFO = "informacion"
    AVISO = "aviso"
    INCOHERENTE = "incoherente"


@dataclass(frozen=True)
class CoherenceIssue:
    severity: Severity
    check: str
    message: str
    estimated_loss: float
    max_drawdown: float


def _crypto_isolated(limits: RiskLimits) -> CoherenceIssue:
    crypto_max = max(
        limits.discretionary.crypto.max_weight,
        limits.outer_limits.get(AssetClass.CRIPTO, _zero()).max,
    )
    loss = crypto_max * CRYPTO_ISOLATED_LOSS
    dd = limits.drawdown.max_drawdown
    if loss > dd:
        sev = Severity.INCOHERENTE
        msg = (
            f"Con un {crypto_max:.0%} en cripto, una caída del {CRYPTO_ISOLATED_LOSS:.0%} restaría "
            f"{loss:.1%} del patrimonio: supera la pérdida máxima del {dd:.0%} aunque el resto "
            "estuviera en liquidez. Para que sea coherente, el límite cripto debería ser "
            f"como mucho {dd / CRYPTO_ISOLATED_LOSS:.0%}, o la pérdida máxima al menos {loss:.0%}."
        )
    elif loss > WARNING_SHARE_OF_MARGIN * dd:
        sev = Severity.AVISO
        msg = (
            f"Una caída del {CRYPTO_ISOLATED_LOSS:.0%} en cripto consumiría {loss:.1%} de "
            f"patrimonio, más de la mitad del margen de pérdida máxima ({dd:.0%})."
        )
    else:
        sev = Severity.INFO
        msg = (
            f"Una caída del {CRYPTO_ISOLATED_LOSS:.0%} en cripto restaría {loss:.1%} "
            f"({loss / dd:.0%} del margen de pérdida máxima del {dd:.0%})."
        )
    return CoherenceIssue(sev, "cripto_caida_aislada", msg, loss, dd)


def _joint_stress(limits: RiskLimits) -> CoherenceIssue:
    """Peor caso aproximado: clases con pérdida en sus pesos máximos, el resto en liquidez."""
    dd = limits.drawdown.max_drawdown
    remaining = 1.0
    loss = 0.0
    weights: dict[AssetClass, float] = {}
    for cls in sorted(JOINT_STRESS_LOSS, key=lambda c: JOINT_STRESS_LOSS[c], reverse=True):
        band = limits.outer_limits.get(cls)
        if band is None or JOINT_STRESS_LOSS[cls] == 0.0:
            continue
        w = min(band.max, remaining)
        if cls is AssetClass.CRIPTO:
            w = min(max(band.max, limits.discretionary.crypto.max_weight), remaining)
        weights[cls] = w
        remaining -= w
        loss += w * JOINT_STRESS_LOSS[cls]
    detail = ", ".join(f"{c.value} {w:.0%}" for c, w in weights.items())
    if loss > dd:
        sev = Severity.AVISO
        msg = (
            f"En un escenario tipo 2022 con los pesos máximos permitidos ({detail}), la pérdida "
            f"estimada sería {loss:.1%}, superior a la pérdida máxima del {dd:.0%}. El Risk Engine "
            "deberá mantener los pesos efectivos por debajo de los máximos para respetarla."
        )
    else:
        sev = Severity.INFO
        msg = f"Escenario tipo 2022 con pesos máximos ({detail}): pérdida estimada {loss:.1%}."
    return CoherenceIssue(sev, "estres_conjunto_2022", msg, loss, dd)


def _zero() -> Band:
    return Band(min=0.0, max=0.0)


def coherence_report(limits: RiskLimits) -> list[CoherenceIssue]:
    return [_crypto_isolated(limits), _joint_stress(limits)]


def main() -> None:  # pragma: no cover - utilidad de línea de comandos
    for issue in coherence_report(load_risk_limits()):
        print(f"[{issue.severity.value.upper()}] {issue.check}: {issue.message}")


if __name__ == "__main__":  # pragma: no cover
    main()
