"""Configuración declarativa (YAML + Pydantic), inmutable en tiempo de ejecución.

Las rutas nunca se fijan en el código: se resuelven desde la variable de entorno
`INVERSION_CONFIG_DIR` (por defecto `<repo>/config`) y `INVERSION_DATA_DIR`, para que el
proyecto sea portable entre máquinas (desarrollo y Mac mini de producción).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from inversion.core.enums import AssetClass

REPO_ROOT = Path(__file__).resolve().parents[3]


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Band(FrozenModel):
    """Banda [min, max] como fracción del patrimonio del sistema (0-1)."""

    min: float = Field(ge=0.0, le=1.0)
    max: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_order(self) -> Band:
        if self.min > self.max:
            raise ValueError(f"banda inválida: min {self.min} > max {self.max}")
        return self


class MaxDrawdownPolicy(FrozenModel):
    """Pérdida máxima variable decidida por el titular (docs/diseno.md §15.1.1)."""

    profile: Literal["prudente", "moderado", "dinamico", "personalizado"]
    max_drawdown: float = Field(
        gt=0.0, lt=1.0, description="Fracción positiva, p. ej. 0.25 = -25 %"
    )
    mode: Literal["manual", "reglas"]
    increase_cooling_days: int = Field(ge=0)
    decided_on: str
    # Renta variable mínima solo en emergencia (regla de supervivencia, hito 1.5b revisión 4).
    emergency_min_equity: float = Field(ge=0.0, le=1.0, default=0.30)
    emergency_max_liquidity: float = Field(ge=0.0, le=1.0, default=0.70)


class SpainStocksSleeve(FrozenModel):
    """Bloque discrecional de valores españoles (docs/diseno.md §19)."""

    max_share_of_spain_equity: float = Field(ge=0.0, le=1.0)
    max_weight_per_stock: float = Field(gt=0.0, le=1.0)
    max_sector_share_of_sleeve: float = Field(gt=0.0, le=1.0)
    min_market_cap_eur: float = Field(ge=0.0)
    min_avg_daily_volume_eur: float = Field(ge=0.0)
    system_managed_share: float = Field(ge=0.0, le=1.0, default=0.0)


class CryptoSleeve(FrozenModel):
    """Bloque discrecional de criptomonedas mediante ETPs (docs/diseno.md §19)."""

    max_weight: float = Field(ge=0.0, le=1.0)
    system_managed_share: float = Field(ge=0.0, le=1.0, default=0.0)
    allowed_underlyings: tuple[str, ...]
    require_physical_backing: bool
    require_kid: bool

    @model_validator(mode="after")
    def _safety(self) -> CryptoSleeve:
        if not self.require_physical_backing or not self.require_kid:
            raise ValueError("los ETPs cripto deben exigir respaldo físico y KID (§18.5, §19.3)")
        return self


class DiscretionarySleeves(FrozenModel):
    spain_stocks: SpainStocksSleeve
    crypto: CryptoSleeve


class RiskLimits(FrozenModel):
    """Límites exteriores del titular. Solo lectura para el runtime (§15.4)."""

    drawdown: MaxDrawdownPolicy
    min_liquidity: float = Field(ge=0.0, le=1.0)
    outer_limits: dict[AssetClass, Band]
    spain_band_within_equity: Band
    spain_target_within_equity: float | None = Field(default=None, ge=0.0, le=1.0)
    max_monthly_change_per_class: float = Field(gt=0.0, le=1.0)
    discretionary: DiscretionarySleeves
    provisional: bool = True

    @model_validator(mode="after")
    def _check_feasible(self) -> RiskLimits:
        mins = sum(b.min for b in self.outer_limits.values())
        liquidity_band = self.outer_limits.get(AssetClass.LIQUIDEZ)
        if liquidity_band is not None and liquidity_band.min < self.min_liquidity:
            raise ValueError("el mínimo de la banda de liquidez es inferior a la liquidez mínima")
        if mins > 1.0 + 1e-9:
            raise ValueError(f"los mínimos de las bandas suman {mins:.2f} > 1: cartera imposible")
        crypto_band = self.outer_limits.get(AssetClass.CRIPTO)
        crypto_max = crypto_band.max if crypto_band is not None else 0.0
        if self.discretionary.crypto.max_weight > crypto_max + 1e-12:
            raise ValueError(
                "el bloque cripto discrecional supera el límite exterior de la clase cripto"
            )
        target, band = self.spain_target_within_equity, self.spain_band_within_equity
        if target is not None and not band.min <= target <= band.max:
            raise ValueError("el objetivo de España está fuera de su banda")
        maxs = sum(b.max for b in self.outer_limits.values())
        if maxs < 1.0 - 1e-9:
            raise ValueError(f"los máximos de las bandas suman {maxs:.2f} < 1: cartera imposible")
        return self


def config_dir() -> Path:
    return Path(os.environ.get("INVERSION_CONFIG_DIR", REPO_ROOT / "config"))


def data_dir() -> Path:
    return Path(os.environ.get("INVERSION_DATA_DIR", REPO_ROOT / "data"))


def _load_yaml(path: Path) -> object:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_risk_limits(path: Path | None = None) -> RiskLimits:
    return RiskLimits.model_validate(_load_yaml(path or config_dir() / "risk_limits.yaml"))
