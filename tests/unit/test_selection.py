"""Regla de elección preregistrada del hito 1.3, con casos inventados."""

from __future__ import annotations

import pytest

from inversion.simulation.selection import (
    Prereg,
    UnitEval,
    grid,
    load_prereg,
    risk_parity,
    select,
    versus_alternatives,
)

PR = load_prereg()
S1, S2 = PR["semillas"]
MOD = next(p for p in PR.profiles if p.name == "moderado")


def unit(
    rv: float,
    *,
    p: float = 0.01,
    p_seed2: float | None = None,
    p_prem: dict[float, float] | None = None,
    stress: float = -0.20,
    wealth: float | None = None,
    halves: dict[str, float] | None = None,
    alt: str | None = None,
    gold: float = 0.10,
    synth: float | None = None,
) -> UnitEval:
    cash = 0.05
    w = (rv, round(1 - rv - gold - cash, 4), gold, cash)
    probs = {}
    for s in PR["submuestras"]:
        for b in PR["bloques"]:
            for prem in PR["primas"]:
                base = (p_prem or {}).get(prem, p)
                probs[(s, b, prem, S1)] = base
                probs[(s, b, prem, S2)] = base if p_seed2 is None else p_seed2
    hv = halves or {"A": 0.01, "B": 0.01}
    return UnitEval(
        name=f"rv{rv * 100:.0f}" + (f"_{alt}" if alt else ""),
        profile="moderado",
        weights=w,
        stress={"2007-09": stress, "sintético": stress if synth is None else synth},
        p=probs,
        halves={(h, b): hv[h] for h in ("A", "B") for b in PR["bloques"]},
        wealth={
            prem: (wealth if wealth is not None else 30_000 + rv * 10_000) for prem in PR["primas"]
        },
        alternative=alt,
    )


def test_grid_has_216_mixes_within_limits() -> None:
    g = grid(PR)
    assert len(g) == 216
    for _, (rv, bonds, gold, cash) in g:
        assert abs(rv + bonds + gold + cash - 1) < 1e-9
        assert 0 <= bonds <= 0.60 + 1e-9 and 0 <= gold <= 0.15 + 1e-9 and cash >= 0.05 - 1e-9
    assert sum(1 for prof in PR.profiles for _, w in g if prof.in_band(w[0])) == 295


def test_picks_most_wealth_among_feasible() -> None:
    units = [unit(0.30), unit(0.40), unit(0.45, stress=-0.26), unit(0.50, p=0.06)]
    sel = select(units, MOD, PR)
    assert sel.final is not None and sel.final.rv == 0.40  # 0,45 falla la crisis; 0,50 la prob.


def test_abstains_when_nothing_fits() -> None:
    sel = select([unit(0.30, stress=-0.30), unit(0.40, p=0.2)], MOD, PR)
    assert sel.final is None and "abstiene" in sel.notes[-1]


def test_unstable_premiums_take_the_prudent_premium() -> None:
    # Con la prima del 5 % cabe 0,50; con la del 2 %, solo 0,30.
    units = [unit(0.30), unit(0.40, p_prem={0.02: 0.08, 0.035: 0.04, 0.05: 0.01}),
             unit(0.50, p_prem={0.02: 0.2, 0.035: 0.2, 0.05: 0.01})]  # fmt: skip
    sel = select(units, MOD, PR)
    assert not sel.stable and sel.final is not None and sel.final.rv == 0.30


def test_second_seed_disagreement_takes_the_more_prudent() -> None:
    units = [unit(0.35), unit(0.40, p_seed2=0.051)]
    sel = select(units, MOD, PR)
    assert sel.base is not None and sel.base.rv == 0.40
    assert sel.final is not None and sel.final.rv == 0.35


def test_failed_cross_check_takes_the_more_prudent() -> None:
    # Con la mitad A cabe 0,45, pero en la mitad B incumple: se toma la más prudente.
    units = [unit(0.35), unit(0.45, halves={"A": 0.01, "B": 0.09})]
    sel = select(units, MOD, PR)
    assert sel.base is not None and sel.base.rv == 0.45
    assert not sel.cross_ok["A"]
    assert sel.final is not None and sel.final.rv == 0.35


def test_alternative_adopted_unless_beaten_by_threshold() -> None:
    elected = [unit(0.40, wealth=30_300)]
    alt = [unit(0.40, wealth=30_000, alt="perfil moderado", gold=0.15)]
    v = versus_alternatives(select(elected, MOD, PR), alt, PR)
    assert v.adopted is not None and v.adopted.alternative == "perfil moderado"  # +1 % < 1,3 %
    elected2 = [unit(0.40, wealth=30_500)]
    v2 = versus_alternatives(select(elected2, MOD, PR), alt, PR)
    assert v2.adopted is not None and v2.adopted.alternative is None  # +1,7 % > 1,3 %


def test_infeasible_alternative_does_not_compete() -> None:
    v = versus_alternatives(select([unit(0.40)], MOD, PR),
                            [unit(0.45, alt="x", wealth=99_999, stress=-0.3)], PR)  # fmt: skip
    assert v.adopted is not None and v.adopted.alternative is None


def test_risk_parity_respects_caps() -> None:
    rv, bonds, gold, cash = risk_parity({"rv": 0.16, "bonos": 0.044, "oro": 0.186},
                                        {"bonos": 0.60, "oro": 0.15})  # fmt: skip
    assert bonds == pytest.approx(0.60) and gold <= 0.15 + 1e-12
    assert rv + bonds + gold + cash == pytest.approx(1.0) and cash > 0.05


def _synthetic_state(n_paths: int = 30, months: int = 24):  # type: ignore[no-untyped-def]
    import numpy as np
    import pandas as pd

    from inversion.simulation.allocation import State
    from inversion.simulation.daily import Shapes
    from inversion.simulation.inputs import CLASSES, History
    from inversion.simulation.run import subset
    from inversion.simulation.selection import Prereg

    rng = np.random.default_rng(7)
    idx = pd.date_range("1972-10-01", "2026-11-01", freq="MS")
    n = len(idx)
    rets = pd.DataFrame(rng.normal([0.007, 0.007, 0.003, 0.004, 0.0016],
                                   [0.045, 0.06, 0.012, 0.05, 0.0], (n, len(CLASSES))),
                        index=idx, columns=list(CLASSES))  # fmt: skip
    hist = History(rets, pd.Series(0.02, index=idx), 0, dict.fromkeys(CLASSES, 0.0))
    lin = Shapes.linear(n)
    shapes = Shapes(rng.normal(0, 0.01, lin.dev.shape), lin.frac, lin.source)
    raw = dict(PR.raw) | {"trayectorias": n_paths, "meses": months}
    pr = Prereg(raw)
    subs = {k: subset(hist, shapes, a, b) for k, (a, b) in
            {**raw["submuestras"], **raw["mitades"]}.items()}  # fmt: skip
    annual = {p: np.array([0.02 + p, 0.02 + p, 0.03, 0.04, 0.019]) for p in raw["primas"]}
    hs = dict.fromkeys(CLASSES, 5.0)
    return State(pr, hist, shapes, {k: (h, s) for k, (h, s) in subs.items() if s is not None},
                 annual, 0.02, hs, 2026)  # fmt: skip


def test_end_to_end_on_synthetic_history() -> None:
    """Prueba de humo sin datos reales: evaluación, elección, sensibilidades, informe."""
    import importlib.util
    from datetime import UTC, datetime

    import numpy as np

    from inversion.core.config import REPO_ROOT
    from inversion.simulation.allocation import Task, evaluate, init

    st = _synthetic_state()
    init(st)
    pr = st.pr
    prof = next(p for p in pr.profiles if p.name == "moderado")
    tasks = [Task(n, w, prof) for n, w in grid(pr) if prof.in_band(w[0])][:6]
    tasks.append(Task("alt:x", (0.40, 0.55, 0.0, 0.05), prof, alternative="40/55/0/5"))
    results = [(t, *evaluate(t)) for t in tasks]
    for _, u, h in results:
        assert len(u.p) == 2 * 2 * 3 * 2 and len(u.halves) == 4 and len(u.wealth) == 3
        assert all(0 <= v <= 1 for v in u.p.values()) and np.isfinite(h).all()
        assert all(dd <= 0 for dd in u.stress.values())
    spec = importlib.util.spec_from_file_location("af", REPO_ROOT / "scripts/asignacion_fase1.py")
    assert spec is not None and spec.loader is not None
    af = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(af)
    units = [u for _, u, _ in results]
    sel = select(units, prof, pr)
    v = versus_alternatives(sel, [u for u in units if u.alternative], pr)
    sens = {}
    if v.adopted is not None:
        task = next(t for t, u, _ in results if u.name == v.adopted.name)
        sens["moderado"] = af.sensitivities(st, task, v.adopted, sel, units)
    defl = af.deflate(results, st.history)
    text = af.render(datetime.now(UTC), pr, "0" * 40, 0.02, 0.025, st.half_spread_bp,
                     {"moderado": sel}, {"moderado": v}, sens, units, defl, 7, 1.0, 7)  # fmt: skip
    assert "Perfil moderado" in text and "Deflated Sharpe" in text


def test_script_refuses_without_committed_prereg(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import importlib.util
    import subprocess

    from inversion.core.config import REPO_ROOT

    spec = importlib.util.spec_from_file_location("af2", REPO_ROOT / "scripts/asignacion_fase1.py")
    assert spec is not None and spec.loader is not None
    af = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(af)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / af.PREREG).write_text("version: 1\n")
    monkeypatch.setattr(af, "REPO_ROOT", tmp_path)
    with pytest.raises(subprocess.CalledProcessError):  # no está en git
        af.check_prereg()
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}  # fmt: skip
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "commit", "-qm", "p"], cwd=tmp_path, check=True, env=env | {"PATH": "/usr/bin:/bin"}
    )
    assert len(af.check_prereg()) == 40
    (tmp_path / "config" / af.PREREG).write_text("version: 2\n")
    with pytest.raises(SystemExit):  # cambiado sin commit
        af.check_prereg()


RES = Prereg({**PR.raw, "regla_reserva": True})


def test_reserve_rule_picks_least_synthetic_loss_among_real_feasible() -> None:
    # Ninguna supera el sintético (−25 %): se elige la que menos pierde en él entre las que
    # cumplen las crisis reales y la probabilidad, aunque tenga menos patrimonio.
    units = [unit(0.30, synth=-0.27), unit(0.40, synth=-0.26, p=0.09),
             unit(0.35, synth=-0.28), unit(0.45, synth=-0.255, stress=-0.30)]  # fmt: skip
    for u in units:
        u.stress["2007-09"] = max(u.stress["2007-09"], -0.2) if u.rv != 0.45 else -0.30
    sel = select(units, MOD, RES)
    assert sel.reserve and sel.final is not None and sel.final.rv == 0.30
    v1 = Prereg({**PR.raw, "regla_reserva": False})
    assert select(units, MOD, v1).final is None  # sin la revisión 3, abstención


def test_reserve_rule_inactive_when_some_mix_passes_synthetic() -> None:
    units = [unit(0.30, synth=-0.24), unit(0.40, synth=-0.26)]
    sel = select(units, MOD, RES)
    assert not sel.reserve and sel.final is not None and sel.final.rv == 0.30


def test_reserve_alternative_competes_on_synthetic_loss() -> None:
    sel = select([unit(0.30, synth=-0.27)], MOD, RES)
    v = versus_alternatives(sel, [unit(0.35, synth=-0.26, alt="y", wealth=1.0)], RES)
    assert v.adopted is not None and v.adopted.alternative == "y"
    v2 = versus_alternatives(sel, [unit(0.35, synth=-0.28, alt="y", wealth=99_999)], RES)
    assert v2.adopted is not None and v2.adopted.alternative is None


def test_rev3_rebuilds_units_exactly_from_registered_metrics() -> None:
    import importlib.util

    import pandas as pd

    from inversion.core.config import REPO_ROOT

    spec = importlib.util.spec_from_file_location(
        "rev3", REPO_ROOT / "scripts/asignacion_fase1_rev3.py"
    )
    assert spec is not None and spec.loader is not None
    rev3 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rev3)
    u = unit(0.35, p=0.031, p_seed2=0.04, alt="40/55/0/5")
    u.stress = {name: -0.1 - i / 100 for i, name in enumerate(rev3.CRISES)}
    u.extra = {"caida_p50": -0.2, "p_margen_fijo_1_2": 0.08}
    row = pd.Series(
        {f"metrics.{k}": v for k, v in rev3.af.flat_metrics(u).items()}
        | {"params.pesos_rv_bonos_oro_liq": str(u.weights), "params.perfil": u.profile,
           "params.alternativa": u.alternative, "tags.configuracion": f"{u.name}@{u.profile}"}
    )  # fmt: skip
    back = rev3.unit_from_row(row, PR)
    assert back == u
