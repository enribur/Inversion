"""Evaluación periódica (hito 3.2): intervalo esperado sin el propio periodo, benchmark sin
inventar meses, fidelidad paper/sombra, cuentas desde el libro y envío una sola vez."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any

import numpy as np
import pandas as pd
import pytest
import sqlalchemy as sa
from test_shadow import MAD, SYS, _db, setup  # noqa: F401  (fixture)

import inversion.runtime.shadow as SH
from inversion.db.schema import human_decision, notification
from inversion.evaluation import render as R
from inversion.evaluation.report import (
    AccountEval,
    Period,
    build,
    expected_interval,
    fidelity,
    mix_monthly,
    month_period,
    period_return,
    quarter_period,
)


def _monthly(values: list[float], start: str = "2000-01-01") -> pd.Series:
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"))


def test_periods() -> None:
    assert month_period(date(2026, 12, 17)) == Period(date(2026, 12, 1), date(2026, 12, 31))
    q = quarter_period(date(2026, 9, 30))
    assert q == Period(date(2026, 7, 1), date(2026, 9, 30)) and q.months == 3
    assert month_period(date(2024, 2, 5)).last == date(2024, 2, 29)


def test_expected_interval_uses_only_months_before_the_period() -> None:
    """No-lookahead: un mes extremo DENTRO del periodo evaluado no cambia su intervalo."""
    base = [0.01] * 60
    a = _monthly([*base, 0.5])
    b = _monthly([*base, -0.5])
    before = date(2005, 1, 1)  # el mes 61 (enero de 2005) es el evaluado
    ia, ib = expected_interval(a, 1, before), expected_interval(b, 1, before)
    assert ia == ib and ia is not None and ia[1] == 60
    assert ia[0][0] == pytest.approx(0.01)
    assert expected_interval(_monthly([0.01] * 10), 1, date(2001, 1, 1)) is None  # poca historia


def test_three_month_windows_compound() -> None:
    m = _monthly([0.1, 0.0, 0.0, 0.1, 0.0, 0.0] * 5)
    got = expected_interval(m, 3, date(2010, 1, 1), qs=(0.0, 1.0))
    assert got is not None and got[0] == pytest.approx((0.1, 0.1))


def test_period_return_needs_every_month() -> None:
    m = _monthly([0.01, 0.02, 0.03], "2026-07-01")
    assert period_return(m, quarter_period(date(2026, 9, 30))) == pytest.approx(
        1.01 * 1.02 * 1.03 - 1)  # fmt: skip
    assert period_return(m.iloc[:2], quarter_period(date(2026, 9, 30))) is None


def test_mix_is_weighted_by_class() -> None:
    h = pd.DataFrame({"rv": [0.1], "bonos": [0.0]}, index=pd.to_datetime(["2026-01-01"]))
    assert mix_monthly(h, {"rv": 0.3, "bonos": 0.7}).iloc[0] == pytest.approx(0.03)


def _acc(name: str, monthly: dict[str, tuple[int, dict[str, float]]]) -> AccountEval:
    return AccountEval(name, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, {}, 0.0, 0.0, 0, 0, 0, 0, 0, {}, monthly)


def test_fidelity_flags_different_decisions() -> None:
    p = _acc("ibkr_paper", {"2027-01": (0, {"rv": 0.3}), "2027-02": (1, {"rv": 0.2})})
    s = _acc("sombra", {"2027-01": (0, {"rv": 0.3}), "2027-02": (0, {"rv": 0.3})})
    out = fidelity([p, s])
    assert out[0].startswith("2027-01: misma") and "DIFIEREN" in out[1]
    assert fidelity([p]) == []


@pytest.fixture
def shadow(setup: Any) -> tuple[sa.Engine, list[date], Any]:  # noqa: F811
    _, days, ctx = setup
    db = _db()
    human_decision.create(db)
    notification.create(db)
    for d in days[1:90]:
        SH.morning(db, datetime.combine(d, time(7, 30), MAD))
        SH.submit_window(db, datetime.combine(d, time(11, 0), MAD))
    return db, days, ctx


def _history(days: list[date]) -> pd.DataFrame:
    idx = pd.date_range("1990-01-01", pd.Timestamp(days[-1]).to_period("M").to_timestamp(),
                        freq="MS")  # fmt: skip
    rng = np.random.default_rng(0)
    return pd.DataFrame({c: rng.normal(0.004, 0.02, len(idx)) for c in SYS.classes}, index=idx)


def test_report_from_the_shadow_ledger(shadow: Any) -> None:
    db, days, ctx = shadow
    period = month_period(days[80])
    now = datetime.combine(days[89], time(20), MAD)
    rep = build(db, SYS, ctx, _history(days), period, accounts=("sombra",), now=now)
    a = rep.accounts[0]
    assert a.nav_end is not None and a.nav_end > 0 and a.twr is not None
    assert a.invested is not None and a.invested > 0.5  # la sombra ya invierte
    assert a.weights and abs(sum(a.weights.values()) - 1.0) < 1e-9
    assert rep.expected is not None and rep.windows > 100
    text = "\n".join(R.lines(rep))
    assert "ESTIMACIÓN" in text and "HECHOS" in text and "Rentabilidad (TWR)" in text


def test_uninvested_account_is_called_out(shadow: Any) -> None:
    db, days, ctx = shadow
    period = month_period(days[1])
    rep = build(db, SYS, ctx, _history(days), period, accounts=("sombra",),
                now=datetime.combine(days[3], time(20), MAD))  # fmt: skip
    assert rep.accounts[0].invested == 0.0  # 100 € < umbral de 500 €: todo en caja
    assert any("sin títulos" in n for n in rep.notes)


def test_report_is_sent_once(shadow: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    db, days, ctx = shadow
    import inversion.runtime.context as C
    import inversion.simulation.inputs as I

    monkeypatch.setattr(C, "build_context", lambda engine, today, now=None: (SYS, ctx))

    class Hist:
        returns = _history(days)

    monkeypatch.setattr(I, "load_history", lambda engine, reader, now: Hist())
    sent: list[tuple[str, str, str | None]] = []

    class Mail:
        def send(self, subject: str, body: str, html: str | None = None) -> None:
            sent.append((subject, body, html))

    month = date(days[80].year, 3, 31) if days[80].month == 3 else days[80]
    now = datetime(2030, 1, 1, tzinfo=UTC)
    first = R.send_report(db, Mail(), month, now)
    again = R.send_report(db, Mail(), month, now)
    assert first and again == []
    assert len(sent) == len(first) and sent[0][2] and "INFORME" in str(sent[0][2])
