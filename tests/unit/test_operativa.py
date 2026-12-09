"""Regla de elección de las variantes operativas del hito 1.4 (config/preregistro_1_4.yaml)."""

from __future__ import annotations

import pytest

from inversion.core.config import config_dir
from inversion.simulation.allocation import State, Task, specs
from inversion.simulation.operativa import Variant, choose, is_current, risk_ok, variants
from inversion.simulation.selection import Prereg, UnitEval, load_prereg

PR = load_prereg(config_dir() / "preregistro_1_4.yaml")
PRIMAS = PR["primas"]


def _unit(wealth: float | dict[float, float], p: float = 0.01, crisis: float = -0.20) -> UnitEval:
    w = wealth if isinstance(wealth, dict) else dict.fromkeys(PRIMAS, wealth)
    keys = [(s, b, pr, seed) for s in PR["submuestras"] for b in PR["bloques"] for pr in PRIMAS
            for seed in PR["semillas"]]  # fmt: skip
    stress = {"2007-09": crisis, "sintético (RV −55 %, bonos −15 % en 18 meses)": -0.30}
    return UnitEval("x", "moderado", (0.3, 0.35, 0.15, 0.2), stress, dict.fromkeys(keys, p), {}, w)


def _evals(overrides: dict[str, UnitEval]) -> tuple[dict[Variant, UnitEval], dict[Variant, float]]:
    ev, s2 = {}, {}
    for v in variants(PR):
        u = overrides.get(v.name, _unit(30_000.0))
        ev[v] = u
        s2[v] = u.wealth[PR["prima_central"]]
    return ev, s2


def test_twenty_variants_and_one_current_per_tariff() -> None:
    vs = variants(PR)
    assert len(vs) == 20
    assert sum(is_current(v, PR) for v in vs) == 2


def test_current_stays_when_nobody_beats_the_threshold() -> None:
    # +0,5 % < 0,53 %: no basta.
    ev, s2 = _evals({"fija_umbral500_efectivo": _unit(30_150.0)})
    got = choose(ev, s2, 0.25, PR)["ibkr_fija"]
    assert got.chosen == "fija_umbral0_efectivo"


def test_variant_must_beat_in_all_three_premiums_and_second_seed() -> None:
    good = _unit(30_300.0)  # +1 %
    one_bad = _unit({0.02: 30_300.0, 0.035: 30_300.0, 0.05: 30_100.0})
    ev, s2 = _evals({"fija_umbral0_monetario": good, "fija_umbral750_efectivo": one_bad})
    assert choose(ev, s2, 0.25, PR)["ibkr_fija"].chosen == "fija_umbral0_monetario"
    s2[next(v for v in ev if v.name == "fija_umbral0_monetario")] = (
        30_000.0  # semilla 2 no confirma
    )
    assert choose(ev, s2, 0.25, PR)["ibkr_fija"].chosen == "fija_umbral0_efectivo"


def test_risk_conditions_veto_and_tariffs_are_separate() -> None:
    risky = _unit(31_000.0, p=0.06)
    deep = _unit(31_000.0, crisis=-0.26)
    ev, s2 = _evals({"escalonada_umbral0_monetario": risky,
                     "escalonada_umbral500_monetario": deep,
                     "escalonada_umbral750_monetario": _unit(30_400.0)})  # fmt: skip
    got = choose(ev, s2, 0.25, PR)
    assert got["ibkr_escalonada"].chosen == "escalonada_umbral750_monetario"
    assert "probabilidad" in got["ibkr_escalonada"].rejected["escalonada_umbral0_monetario"]
    assert "crisis" in got["ibkr_escalonada"].rejected["escalonada_umbral500_monetario"]
    assert got["ibkr_fija"].chosen == "fija_umbral0_efectivo"
    # El sintético no veta (se publica): un −30 % en él no impide cumplir.
    assert risk_ok(_unit(1.0), 0.25, PR)[0]


def test_task_defaults_reproduce_the_1_3_spec_and_money_moves_cash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import numpy as np

    from inversion.simulation.inputs import CLASSES

    st = State(Prereg({"riesgo_sin_comision_minima": True}), None, None, {}, {}, 0.02, {}, 2026)  # type: ignore[arg-type]
    prof = PR.profiles[0]
    base = Task("m", (0.3, 0.35, 0.15, 0.2), prof, es_share=0.1)
    mix, _, w = specs(base, st)
    assert "mon" not in mix.weights and w.min_order == 0.0 and w.class_commission == ()
    mon = Task("m", (0.3, 0.35, 0.15, 0.2), prof, es_share=0.1, money=0.15, min_order=750.0,
               tariff="ibkr_escalonada")  # fmt: skip
    mix2, _, w2 = specs(mon, st)
    assert mix2.weights["mon"] == pytest.approx(0.15)
    assert w2.min_order == 750.0 and w2.commission_fee == pytest.approx(0.20)
    assert w2.targets.sum() == pytest.approx(0.95)  # 5 % de efectivo
    assert np.isclose(w2.targets[CLASSES.index("mon")], 0.15)
    with pytest.raises(ValueError):
        specs(Task("m", (0.3, 0.35, 0.15, 0.2), prof, es_share=0.1, money=0.25), st)


def test_risk_spec_drops_every_minimum_commission_including_spain() -> None:
    st = State(Prereg({"riesgo_sin_comision_minima": True}), None, None, {}, {}, 0.02, {}, 2026)  # type: ignore[arg-type]
    t = Task("m", (0.3, 0.35, 0.15, 0.2), PR.profiles[0], es_share=0.1, tariff="ibkr_escalonada")
    _, risk, wealth = specs(t, st)
    from inversion.backtest.config import load_costs

    fija = load_costs().tarifas["ibkr_fija"].min_eur
    assert wealth.class_commission[0][2] == pytest.approx(fija)  # España, mínimo de la fija
    assert risk.commission_min == 0.0
    assert all(c[2] == 0.0 for c in risk.class_commission)


def test_all_liquidity_in_money_market_without_cash_minimum() -> None:
    st = State(Prereg({"riesgo_sin_comision_minima": True}), None, None, {}, {}, 0.02, {}, 2026)  # type: ignore[arg-type]
    t = Task("m", (0.3, 0.35, 0.15, 0.2), PR.profiles[0], es_share=0.1, money=0.20,
             min_liquidity=0.0)  # fmt: skip
    mix, _, w = specs(t, st)
    assert mix.weights["mon"] == pytest.approx(0.20)
    assert w.targets.sum() == pytest.approx(1.0) and w.min_liquidity == 0.0
