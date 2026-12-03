"""Sistema congelado de la Fase 1 frente a los límites del titular y los preregistros (hito 1.6)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
import yaml

from inversion.core.config import config_dir, load_risk_limits
from inversion.core.enums import AssetClass
from inversion.risk.survival import check_ladder, ladder
from inversion.simulation.inputs import CLASSES


def _yaml(name: str) -> Any:
    return yaml.safe_load((config_dir() / name).read_text(encoding="utf-8"))


SYS = _yaml("sistema_fase1.yaml")
RL = load_risk_limits()


def _steps() -> list[np.ndarray]:
    lad = SYS["riesgo"]["regla_supervivencia"]["escalera"]
    return ladder(SYS["mezcla"], CLASSES, lad["renta_variable"], lad["conservar_no_monetario"],
                  caps=lad["topes_por_clase"])  # fmt: skip


def _by_class(w: np.ndarray) -> dict[str, float]:
    out: dict[str, float] = {}
    for c, x in zip(CLASSES, w, strict=True):
        k = SYS["clases"][c]
        out[k] = out.get(k, 0.0) + float(x)
    return out


def test_mix_sums_to_one_and_spain_target() -> None:
    m = SYS["mezcla"]
    assert sum(m.values()) == pytest.approx(1.0)
    assert m["es"] / (m["rv"] + m["es"]) == pytest.approx(RL.spain_target_within_equity)


def test_matches_preregistrations() -> None:
    pr14, pr5b = _yaml("preregistro_1_4.yaml"), _yaml("preregistro_1_5b.yaml")
    assert SYS["instrumentos"] == pr14["instrumentos"]
    rv2 = pr14["revision_2"]["variante"]
    op = SYS["operativa"]
    assert (op["tarifa"], op["umbral_compra_eur"]) == (rv2["tarifa"], rv2["umbral_compra_eur"])
    assert SYS["mezcla"]["mon"] == pytest.approx(rv2["monetario"])
    rule, frozen = pr5b["revision_4"]["regla_supervivencia"], SYS["riesgo"]["regla_supervivencia"]
    assert frozen["escalera"] == rule["escalera"]
    assert frozen["horizonte_meses"] == rule["horizonte_meses"]


def test_matches_owner_limits() -> None:
    r = SYS["riesgo"]
    rule = r["regla_supervivencia"]
    assert r["caida_maxima"] == RL.drawdown.max_drawdown
    assert rule["cambio_maximo_mes"] == RL.max_monthly_change_per_class
    assert rule["renta_variable_minima_emergencia"] == RL.drawdown.emergency_min_equity
    assert rule["liquidez_maxima_emergencia"] == RL.drawdown.emergency_max_liquidity


def test_every_ladder_step_fits_owner_bands() -> None:
    """Escalón 0 dentro de las bandas normales; los demás (emergencia) con las dos excepciones que
    autorizó el titular: renta variable mínima y liquidez máxima. Y cada escalón alcanzable."""
    steps = _steps()
    check_ladder(steps, RL.max_monthly_change_per_class)
    for i, w in enumerate(steps):
        for k, x in _by_class(w).items():
            band = RL.outer_limits[AssetClass(k)]
            lo, hi = band.min, band.max
            if i > 0 and k == "renta_variable":
                lo = RL.drawdown.emergency_min_equity
            if i > 0 and k == "liquidez":
                hi = RL.drawdown.emergency_max_liquidity
            assert lo - 1e-9 <= x <= hi + 1e-9, f"escalón {i}: {k} = {x:.3f} fuera de [{lo}, {hi}]"
    assert _by_class(steps[0])["liquidez"] >= RL.min_liquidity


def test_caps_come_from_owner_bands() -> None:
    caps = SYS["riesgo"]["regla_supervivencia"]["escalera"]["topes_por_clase"]
    for c, cap in caps.items():
        assert cap == RL.outer_limits[AssetClass(SYS["clases"][c])].max
