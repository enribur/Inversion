"""Hito 2.2: Risk Engine del runtime (decisión, veto y abstención)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest
import sqlalchemy as sa

from inversion.backtest.engine import first_session_of_month
from inversion.risk.overlay import SurvivalWeights
from inversion.risk.risk_engine import RiskEngine
from inversion.risk.system import load_system

SYS = load_system()


def _sessions(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


DAYS = _sessions(date(2027, 1, 4), 70)
FRESH = {c: DAYS[0] for c in SYS.classes}
S_CALM = np.full(len(SYS.steps), 0.05)  # todo cabe: escalón 0


def cal(days: list[date]) -> dict[str, list[date]]:
    return {c: days for c in SYS.classes}


def test_system_loads_the_frozen_mix_and_every_step_passes_its_own_limits() -> None:
    assert SYS.weights(0) == pytest.approx({"rv": 0.27, "es": 0.03, "bonos": 0.35, "oro": 0.15,
                                            "mon": 0.20})  # fmt: skip
    eng = RiskEngine(SYS)
    for i in range(len(SYS.steps)):
        assert eng.check(SYS.weights(i), i > 0, None) == [], i
    assert len(SYS.config_sha) == 64


def test_first_decision_sets_targets_and_records_config() -> None:
    eng = RiskEngine(SYS)
    d = eng.decide(DAYS[0], 0.0, S_CALM, FRESH, cal(DAYS[:1]))
    assert d.changed and d.step == 0 and d.abstain is None and not d.vetoes
    assert d.config_sha == SYS.config_sha and eng.targets == SYS.weights(0)


def test_stale_or_missing_prices_abstain_and_keep_targets() -> None:
    eng = RiskEngine(SYS)
    eng.decide(DAYS[0], 0.0, S_CALM, FRESH, cal(DAYS[:1]))
    old = {**{c: DAYS[1] for c in SYS.classes}, "oro": DAYS[0]}
    d = eng.decide(DAYS[1], 0.0, S_CALM, old, cal(DAYS[:2]))
    assert d.abstain and "oro" in d.abstain and d.targets == SYS.weights(0)
    miss = {c: DAYS[1] for c in SYS.classes if c != "mon"}
    assert "sin precio" in (eng.decide(DAYS[1], 0.0, S_CALM, miss, cal(DAYS[:2])).abstain or "")


def test_out_of_band_targets_are_vetoed_outside_emergency() -> None:
    eng = RiskEngine(SYS)
    low_equity = {"rv": 0.18, "es": 0.02, "bonos": 0.40, "oro": 0.15, "mon": 0.25}
    assert any("renta_variable" in v for v in eng.check(low_equity, False, None))
    assert eng.check(low_equity, True, None) == []  # en emergencia la RV puede bajar
    too_much_gold = {"rv": 0.27, "es": 0.03, "bonos": 0.30, "oro": 0.20, "mon": 0.20}
    assert any("oro" in v for v in eng.check(too_much_gold, True, None))
    spain = {"rv": 0.20, "es": 0.10, "bonos": 0.35, "oro": 0.15, "mon": 0.20}
    assert any("España" in v for v in eng.check(spain, False, None))
    jump = SYS.weights(0) | {"rv": 0.12, "mon": 0.35}
    assert any("cambio" in v for v in eng.check(jump, True, SYS.weights(0)))


def test_rule_acts_once_per_month() -> None:
    eng = RiskEngine(SYS)
    eng.decide(DAYS[0], 0.0, S_CALM, FRESH, cal(DAYS[:1]))
    crash = np.full(len(SYS.steps), 0.05)
    crash[0] = 0.30  # el escalón 0 ya no cabe
    fresh = {c: DAYS[5] for c in SYS.classes}
    assert eng.decide(DAYS[5], 0.12, crash, fresh, cal(DAYS[:6])).step == 0
    feb = next(i for i in range(1, len(DAYS)) if first_session_of_month(DAYS[i], DAYS[i - 1]))
    fresh = {c: DAYS[feb] for c in SYS.classes}
    d = eng.decide(DAYS[feb], 0.12, crash, fresh, cal(DAYS[: feb + 1]))
    assert d.step == 1 and d.changed and d.emergency


def test_decisions_match_the_validated_engine_strategy() -> None:
    """Con la misma caída al cierre anterior, el Risk Engine elige los mismos escalones que la
    estrategia SurvivalWeights validada en la Fase 1 (sin deriva: cartera de referencia)."""
    rng = np.random.default_rng(11)
    days = _sessions(date(2027, 1, 4), 400)
    rets = {d: rng.normal(-0.002, 0.03, len(SYS.classes)) * np.array([1, 1, 0.3, 0.5, 0.0])
            for d in days}  # fmt: skip
    months = {(d.year, d.month) for d in days}
    s_tables = {m: np.linspace(0.20, 0.02, len(SYS.steps)) for m in months}
    ids = {c: i for i, c in enumerate(SYS.classes)}
    sw = SurvivalWeights(SYS.classes, ids, list(SYS.steps), rets, s_tables)
    eng = RiskEngine(SYS)
    prev: date | None = None
    for i, d in enumerate(days):
        dd_prev = 1.0 - sw.level / sw.peak
        sw.is_rebalance_day(d, prev)
        monthly = first_session_of_month(d, prev)
        if monthly or i == 0:
            eng.decide(d, dd_prev, s_tables[(d.year, d.month)],
                       {c: d for c in SYS.classes}, cal(days[: i + 1]))  # fmt: skip
            assert eng.step == sw.step, d
        prev = d
    assert max(e.step for e in eng.log) > 0  # la prueba ejercita la regla


def _path_steps(rets: dict[date, np.ndarray], days: list[date]) -> list[int]:
    months = {(d.year, d.month) for d in days}
    s_tables = {m: np.linspace(0.20, 0.02, len(SYS.steps)) for m in months}
    ids = {c: i for i, c in enumerate(SYS.classes)}
    sw = SurvivalWeights(SYS.classes, ids, list(SYS.steps), rets, s_tables)
    eng = RiskEngine(SYS)
    out, prev = [], None
    for i, d in enumerate(days):
        dd_prev = 1.0 - sw.level / sw.peak
        sw.is_rebalance_day(d, prev)
        fresh = {c: d for c in SYS.classes}
        eng.decide(d, dd_prev, s_tables[(d.year, d.month)], fresh, cal(days[: i + 1]))
        out.append(eng.step)
        prev = d
    return out


def test_risk_engine_has_no_lookahead() -> None:
    """Cambiar las rentabilidades desde el día k (incluido) no cambia ninguna decisión hasta k:
    la del propio día k decide con la caída del cierre anterior."""
    rng = np.random.default_rng(12)
    days = _sessions(date(2027, 1, 4), 300)
    base = {d: rng.normal(-0.002, 0.03, len(SYS.classes)) * np.array([1, 1, 0.3, 0.5, 0.0])
            for d in days}  # fmt: skip
    k = 150
    shocked = {d: (r - 0.2 if i >= k else r) for i, (d, r) in enumerate(base.items())}
    a, b = _path_steps(base, days), _path_steps(shocked, days)
    assert a[: k + 1] == b[: k + 1]
    assert a != b  # el choque sí cambia decisiones posteriores


def test_a_holiday_on_one_exchange_does_not_make_its_price_stale() -> None:
    """Día festivo solo en Madrid: LYXIB (es) no cotiza; su último precio es de la víspera y no
    está antiguo en su propio calendario. Con un calendario único se abstendría sin motivo."""
    eng = RiskEngine(SYS)
    day, eve = DAYS[3], DAYS[2]
    # Madrid cerrado el día; su calendario publicado sigue después (sesiones futuras conocidas).
    sessions = {c: DAYS[:4] for c in SYS.classes} | {"es": DAYS[:3] + DAYS[4:6]}
    dates = {c: day for c in SYS.classes} | {"es": eve}
    d = eng.decide(day, 0.0, S_CALM, dates, sessions)
    assert d.abstain is None
    stale = {c: DAYS[:4] for c in SYS.classes}  # Madrid abierto y sin precio del día
    assert eng.decide(day, 0.0, S_CALM, dates, stale).abstain


def test_incoherent_limits_freeze_without_fire_sales_but_still_allow_derisking() -> None:
    """El titular baja el oro máximo al 10 %: ningún escalón con renta variable lo cumple (todos
    llevan un 15 % de oro). Bajar por la escalera para cumplirlo vendería toda la bolsa: el Risk
    Engine no lo hace. Se abstiene con alerta y no sube riesgo, pero la regla sí puede reducirlo
    si llega una caída."""
    from dataclasses import replace

    from inversion.core.config import Band
    from inversion.core.enums import AssetClass

    eng = RiskEngine(SYS)
    eng.decide(DAYS[0], 0.0, S_CALM, {c: DAYS[0] for c in SYS.classes}, cal(DAYS[:1]))
    assert eng.incoherences() == []
    bands = {**SYS.limits.outer_limits, AssetClass.ORO: Band(min=0.0, max=0.10)}
    eng.system = replace(SYS, limits=SYS.limits.model_copy(update={"outer_limits": bands}))
    assert eng.incoherences()
    d = eng.decide(DAYS[1], 0.0, S_CALM, {c: DAYS[1] for c in SYS.classes}, cal(DAYS[:2]))
    assert d.vetoes and "incoherente" in d.vetoes[0] and d.step == 0 and not d.changed
    crash = np.full(len(SYS.steps), 0.05)
    crash[0] = 0.30
    feb = next(i for i in range(1, len(DAYS)) if first_session_of_month(DAYS[i], DAYS[i - 1]))
    d = eng.decide(DAYS[feb], 0.12, crash, {c: DAYS[feb] for c in SYS.classes},
                   cal(DAYS[: feb + 1]))  # fmt: skip
    assert d.changed and d.step == 1 and d.vetoes  # reduce riesgo y sigue alertando


def _crash() -> np.ndarray:
    crash = np.full(len(SYS.steps), 0.05)
    crash[0] = 0.30
    return crash


FEB = next(i for i in range(1, len(DAYS)) if first_session_of_month(DAYS[i], DAYS[i - 1]))


def _fresh(i: int) -> dict[str, date]:
    return {c: DAYS[i] for c in SYS.classes}


def test_abstention_on_the_first_session_keeps_the_monthly_decision_pending() -> None:
    eng = RiskEngine(SYS)
    eng.decide(DAYS[0], 0.0, S_CALM, FRESH, cal(DAYS[:1]))
    stale = _fresh(FEB) | {"oro": DAYS[FEB - 1]}
    d = eng.decide(DAYS[FEB], 0.20, _crash(), stale, cal(DAYS[: FEB + 1]))
    assert d.abstain and "pendiente" in d.reason and d.step == 0
    d = eng.decide(DAYS[FEB + 1], 0.12, _crash(), _fresh(FEB + 1), cal(DAYS[: FEB + 2]))
    assert d.step == 1 and d.changed and d.month == "2027-02"


def test_a_second_call_in_the_same_month_does_not_move_again() -> None:
    eng = RiskEngine(SYS)
    eng.decide(DAYS[0], 0.0, S_CALM, FRESH, cal(DAYS[:1]))
    deep = np.full(len(SYS.steps), 0.30)
    deep[-1] = 0.0  # solo el último escalón cabe
    first = eng.decide(DAYS[FEB], 0.20, deep, _fresh(FEB), cal(DAYS[: FEB + 1]))
    again = eng.decide(DAYS[FEB], 0.20, deep, _fresh(FEB), cal(DAYS[: FEB + 1]))
    assert first.changed and not again.changed and again.step == first.step
    moved = max(abs(first.targets[c] - SYS.weights(0)[c]) for c in SYS.classes)
    assert moved <= SYS.max_change + 1e-9


def test_a_stricter_owner_cap_is_an_incoherence_and_never_blocks_derisking() -> None:
    """El titular baja el tope mensual al 5 %: los saltos de la escalera (≈ 8,6 pp) ya no caben.
    Antes el veto bloqueaba la reducción para siempre; ahora es una incoherencia que alerta, y la
    regla reduce con el tope del sistema validado."""
    from dataclasses import replace

    eng = RiskEngine(SYS)
    eng.decide(DAYS[0], 0.0, S_CALM, FRESH, cal(DAYS[:1]))
    eng.system = replace(SYS, limits=SYS.limits.model_copy(
        update={"max_monthly_change_per_class": 0.05}))  # fmt: skip
    assert any("salto" in x for x in eng.incoherences())
    d = eng.decide(DAYS[FEB], 0.20, _crash(), _fresh(FEB), cal(DAYS[: FEB + 1]))
    assert d.step >= 1 and d.changed and d.vetoes


def test_a_calendar_that_does_not_reach_the_day_abstains() -> None:
    eng = RiskEngine(SYS)
    d = eng.decide(DAYS[3], 0.0, S_CALM, _fresh(1), cal(DAYS[:2]))  # calendario hasta DAYS[1]
    assert d.abstain and "calendario" in d.abstain


def test_restart_restores_the_state_and_does_not_add_risk() -> None:
    """Cartera en el escalón 8 y proceso reiniciado: el motor nuevo sale del registro, no del
    escalón 0, y una caída no lo devuelve hacia más renta variable sin tope."""
    from inversion.db.schema import risk_decision
    from inversion.risk.risk_engine import save

    db = sa.create_engine("sqlite://")
    risk_decision.create(db)
    eng = RiskEngine(SYS)
    deep = np.full(len(SYS.steps), 0.30)
    deep[-1] = 0.0
    with db.begin() as conn:
        save(conn, "paper", eng.decide(DAYS[0], 0.0, S_CALM, FRESH, cal(DAYS[:1])))
        eng.step, eng.targets = 8, SYS.weights(8)  # tras varios meses de caída
        save(conn, "paper", eng.decide(DAYS[FEB], 0.30, deep, _fresh(FEB), cal(DAYS[: FEB + 1])))
    with db.begin() as conn:
        again = RiskEngine.restore(SYS, conn, "paper")
    assert again.step == eng.step and again.targets == eng.targets
    assert again.decided_month == "2027-02"
    mar = next(i for i in range(FEB + 1, len(DAYS))
               if first_session_of_month(DAYS[i], DAYS[i - 1]))  # fmt: skip
    d = again.decide(DAYS[mar], 0.20, _crash(), _fresh(mar), cal(DAYS[: mar + 1]))
    assert d.step >= eng.step - 1 and not d.vetoes  # baja como mucho un escalón (tope)
