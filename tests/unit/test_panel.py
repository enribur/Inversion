"""Panel (hito 3.3): datos de cada página desde el libro, y el simulador nunca toca config/."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from test_evaluation import _history
from test_shadow import MAD, SYS, _db, setup  # noqa: F401  (fixture)

import inversion.runtime.shadow as SH
from inversion.core.config import config_dir
from inversion.db.schema import human_decision, notification, quality_issue
from inversion.panel import data as D


@pytest.fixture
def shadow(setup: Any) -> tuple[sa.Engine, list[date], Any]:  # noqa: F811
    _, days, ctx = setup
    db = _db()
    for t in (human_decision, notification, quality_issue):
        t.create(db)
    for d in days[1:90]:
        SH.morning(db, datetime.combine(d, time(7, 30), MAD))
        SH.submit_window(db, datetime.combine(d, time(11, 0), MAD))
    return db, days, ctx


def test_portfolio_adds_up(shadow: Any) -> None:
    db, days, ctx = shadow
    now = datetime.combine(days[89], time(20), MAD)
    with db.connect() as conn:
        t, s = D.portfolio(conn, "sombra", SYS, ctx, days[88], now)
    assert s["patrimonio"] > 0
    assert t.frame["valor €"].sum() == pytest.approx(s["patrimonio"])
    assert t.frame["peso"].sum() == pytest.approx(1.0)
    assert "HECHO" in t.nature and "ESTIMACIÓN" in t.nature


def test_risks_performance_journal_and_operation(shadow: Any) -> None:
    db, days, ctx = shadow
    now = datetime.combine(days[89], time(20), MAD)
    with db.connect() as conn:
        r = D.risks(conn, "sombra", SYS, ctx, days[88], now)
        p = D.performance(conn, "sombra", SYS, ctx, _history(days), days[88], now)
        j = D.journal(conn, "sombra", 400, False, now)
        ops = D.operation(conn, now)
    assert r.targets and 0 <= r.drawdown < SYS.max_dd and r.margin > 0
    assert {"cuenta", "esperado p5", "esperado p95"} <= set(p.frame.columns)
    last = p.frame.dropna().iloc[-1]
    assert last["esperado p5"] < last["esperado p95"]
    assert not j.frame.empty and set(j.frame["tipo"]) >= {"decision", "plan"}
    assert [t.title for t in ops][:3] == ["Alertas de los últimos 7 días",
                                          "Últimos avisos enviados",
                                          "Incidencias de calidad abiertas"]  # fmt: skip


def _digest(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.glob("*.yaml")):
        h.update(p.read_bytes())
    return h.hexdigest()


def test_simulator_never_touches_config() -> None:
    before = _digest(config_dir())
    cur = D.current_limits()
    s_table = [0.05 * i for i in range(len(SYS.steps))][::-1]
    same = D.simulate_limits(cur, s_table, 0.0)
    tighter = D.simulate_limits({**cur, "outer_limits.renta_variable.min": 0.35,
                                 "drawdown.max_drawdown": 0.20}, s_table, 0.0)  # fmt: skip
    assert _digest(config_dir()) == before
    assert same.ok and same.changes == []
    assert set(same.ladder["vetos hoy"]) == set(same.ladder["vetos propuestos"])
    assert tighter.ok and len(tighter.changes) == 2
    assert (tighter.ladder["vetos propuestos"] != "—").any()  # algún escalón deja de caber
    a, b = tighter.required_now
    assert a is not None and b is not None and b >= a  # menos caída tolerada: escalón igual o más prudente


def test_simulator_rejects_unknown_limits_and_reports_invalid_ones() -> None:
    with pytest.raises(ValueError, match="no editables"):
        D.simulate_limits({"discretionary.crypto.max_weight": 0.5}, None, 0.0)
    bad = D.simulate_limits({"max_monthly_change_per_class": 0.0001}, None, 0.0)
    assert not bad.ok or bad.changes  # o no carga (escalera incoherente) o lo dice
