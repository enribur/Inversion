"""El sistema congelado de la Fase 1 (`config/sistema_fase1.yaml`) listo para el runtime (hito 2.2).

Junta la mezcla, la escalera de la regla de supervivencia v4 y el mapeo de clases del simulador a
las clases de `config/risk_limits.yaml`. La huella sha256 de los ficheros se registra en cada
decisión: si alguien cambia un límite, queda a la vista qué decisiones se tomaron con qué
configuración.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml
from numpy.typing import NDArray

from inversion.core.config import RiskLimits, config_dir, load_risk_limits
from inversion.core.enums import AssetClass
from inversion.risk.survival import check_ladder, ladder

Array = NDArray[np.float64]


@dataclass(frozen=True)
class System:
    classes: tuple[str, ...]  # clases del simulador, en orden (rv, es, bonos, oro, mon)
    base: dict[str, float]
    steps: tuple[Array, ...]
    limit_class: dict[str, AssetClass]
    equity: tuple[str, ...]  # clases que son renta variable
    spain: str  # clase de España dentro de la renta variable
    instruments: dict[str, str]
    max_dd: float
    horizon: int
    max_change: float
    min_order_eur: float
    tariff: str  # operativa.tarifa
    min_cash: float  # operativa.liquidez_minima_efectivo
    spain_cap: bool  # operativa.espana_dentro_de_rv (preregistro 2.7)
    class_cap: bool  # operativa.compras_hasta_maximo (preregistro 2.7b)
    cap_band: bool  # operativa.venta_limite_con_banda (preregistro 2.7c)
    # operativa.liquidez_minima_siempre (auditoría 2026-12-08, O4): las compras dejan caja +
    # monetario ≥ min_liquidity de risk_limits.yaml también por debajo de 6.667 €; 0 = sin control
    liquidity_floor: float
    limits: RiskLimits
    config_sha: str  # sha256 de sistema_fase1.yaml + risk_limits.yaml

    def weights(self, step: int) -> dict[str, float]:
        return {c: float(w) for c, w in zip(self.classes, self.steps[step], strict=True)}


def load_system(directory: Path | None = None) -> System:
    d = directory or config_dir()
    sys_path, lim_path = d / "sistema_fase1.yaml", d / "risk_limits.yaml"
    raw = sys_path.read_bytes() + b"\x1e" + lim_path.read_bytes()
    doc = yaml.safe_load(sys_path.read_text(encoding="utf-8"))
    limits = load_risk_limits(lim_path)
    base = {k: float(v) for k, v in doc["mezcla"].items()}
    classes = tuple(base)
    rule = doc["riesgo"]["regla_supervivencia"]
    lad = rule["escalera"]
    steps = ladder(base, classes, lad["renta_variable"], lad["conservar_no_monetario"],
                   caps=lad.get("topes_por_clase"))  # fmt: skip
    max_change = float(rule["cambio_maximo_mes"])
    check_ladder(steps, max_change)
    limit_class = {k: AssetClass(v) for k, v in doc["clases"].items()}
    if float(doc["riesgo"]["caida_maxima"]) != limits.drawdown.max_drawdown:
        raise ValueError("la caída máxima del sistema no coincide con risk_limits.yaml")
    return System(
        classes=classes, base=base, steps=tuple(np.asarray(s) for s in steps),
        limit_class=limit_class,
        equity=tuple(c for c in classes if limit_class[c] == AssetClass.RENTA_VARIABLE),
        spain="es", instruments=dict(doc["instrumentos"]),
        max_dd=float(doc["riesgo"]["caida_maxima"]), horizon=int(rule["horizonte_meses"]),
        max_change=max_change, min_order_eur=float(doc["operativa"]["umbral_compra_eur"]),
        tariff=str(doc["operativa"]["tarifa"]),
        min_cash=float(doc["operativa"]["liquidez_minima_efectivo"]),
        spain_cap=bool(doc["operativa"].get("espana_dentro_de_rv", False)),
        class_cap=bool(doc["operativa"].get("compras_hasta_maximo", False)),
        cap_band=bool(doc["operativa"].get("venta_limite_con_banda", False)),
        liquidity_floor=(limits.min_liquidity
                         if doc["operativa"].get("liquidez_minima_siempre", False) else 0.0),
        limits=limits, config_sha=hashlib.sha256(raw).hexdigest(),
    )  # fmt: skip
