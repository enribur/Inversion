import pytest

from inversion.core.coherence import Severity, coherence_report
from inversion.core.config import RiskLimits, load_risk_limits


def _with(crypto: float, max_dd: float) -> RiskLimits:
    data = load_risk_limits().model_dump(mode="json")
    data["outer_limits"]["cripto"]["max"] = crypto
    data["discretionary"]["crypto"]["max_weight"] = crypto
    data["drawdown"]["max_drawdown"] = max_dd
    return RiskLimits.model_validate(data)


def _crypto_issue(limits: RiskLimits):  # type: ignore[no-untyped-def]
    return next(i for i in coherence_report(limits) if i.check == "cripto_caida_aislada")


def test_current_config_crypto_is_informative() -> None:
    issue = _crypto_issue(load_risk_limits())  # 10 % cripto, -25 %
    assert issue.severity is Severity.INFO
    assert issue.estimated_loss == pytest.approx(0.08)


def test_crypto_warning_above_half_margin() -> None:
    assert _crypto_issue(_with(0.20, 0.25)).severity is Severity.AVISO


def test_crypto_50_percent_is_incoherent_with_moderate_profile() -> None:
    issue = _crypto_issue(_with(0.50, 0.25))
    assert issue.severity is Severity.INCOHERENTE
    assert issue.estimated_loss == pytest.approx(0.40)
    assert "31%" in issue.message  # límite coherente máximo: 25 % / 80 %


def test_crypto_50_percent_coherent_only_with_large_drawdown() -> None:
    assert _crypto_issue(_with(0.50, 0.45)).severity is not Severity.INCOHERENTE


def test_joint_stress_reported() -> None:
    joint = next(
        i for i in coherence_report(load_risk_limits()) if i.check == "estres_conjunto_2022"
    )
    assert joint.estimated_loss > 0
