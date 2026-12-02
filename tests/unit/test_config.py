from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from inversion.core.config import RiskLimits, load_risk_limits
from inversion.core.enums import AssetClass


def test_default_risk_limits_load_moderate_profile() -> None:
    limits = load_risk_limits()
    assert limits.drawdown.profile == "moderado"
    assert limits.drawdown.max_drawdown == pytest.approx(0.25)
    assert limits.outer_limits[AssetClass.CRIPTO].max == pytest.approx(0.10)
    assert limits.discretionary.crypto.max_weight <= limits.outer_limits[AssetClass.CRIPTO].max
    assert limits.outer_limits[AssetClass.LIQUIDEZ].min >= limits.min_liquidity


def test_risk_limits_are_immutable() -> None:
    limits = load_risk_limits()
    with pytest.raises(ValidationError):
        limits.min_liquidity = 0.0  # type: ignore[misc]


def _base() -> dict[str, object]:
    from inversion.core.config import config_dir

    data = yaml.safe_load((config_dir() / "risk_limits.yaml").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_infeasible_minimums_rejected() -> None:
    data = _base()
    data["outer_limits"]["renta_variable"] = {"min": 0.9, "max": 0.95}  # type: ignore[index]
    data["outer_limits"]["liquidez"] = {"min": 0.2, "max": 0.7}  # type: ignore[index]
    with pytest.raises(ValidationError):
        RiskLimits.model_validate(data)


def test_liquidity_band_below_minimum_rejected() -> None:
    data = _base()
    data["outer_limits"]["liquidez"] = {"min": 0.0, "max": 0.7}  # type: ignore[index]
    with pytest.raises(ValidationError):
        RiskLimits.model_validate(data)


def test_config_dir_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from inversion.core.config import config_dir

    monkeypatch.setenv("INVERSION_CONFIG_DIR", str(tmp_path))
    assert config_dir() == tmp_path


def test_crypto_sleeve_above_class_limit_rejected() -> None:
    data = _base()
    data["discretionary"]["crypto"]["max_weight"] = 0.20  # type: ignore[index]
    with pytest.raises(ValidationError):
        RiskLimits.model_validate(data)


def test_crypto_sleeve_requires_physical_backing() -> None:
    data = _base()
    data["discretionary"]["crypto"]["require_physical_backing"] = False  # type: ignore[index]
    with pytest.raises(ValidationError):
        RiskLimits.model_validate(data)


def test_spain_sleeve_defaults() -> None:
    sleeve = load_risk_limits().discretionary.spain_stocks
    assert sleeve.max_share_of_spain_equity == pytest.approx(0.5)
    assert sleeve.max_weight_per_stock == pytest.approx(0.03)


def test_system_managed_share_starts_at_zero() -> None:
    sleeves = load_risk_limits().discretionary
    assert sleeves.spain_stocks.system_managed_share == 0.0  # hasta la Fase 6
    assert sleeves.crypto.system_managed_share == 0.0  # hasta la Fase 8


def test_spain_band_decided_2026_12_02() -> None:
    limits = load_risk_limits()
    assert (limits.spain_band_within_equity.min, limits.spain_band_within_equity.max) == (0.0, 0.15)
    assert limits.spain_target_within_equity == pytest.approx(0.10)


def test_spain_target_must_be_inside_band() -> None:
    data = _base()
    data["spain_target_within_equity"] = 0.5
    with pytest.raises(ValidationError):
        RiskLimits.model_validate(data)
