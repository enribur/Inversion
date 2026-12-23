"""Simulacro de recuperación (hito 3.5): sin red, nunca sobre la base de producción, comparación
de decisiones."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa

from inversion.ops import recovery_drill as R
from inversion.ops.backup import drop_database
from inversion.runtime.submit import BrokerDown


def _d(**over: Any) -> dict[str, Any]:
    base = {"step": 0, "targets": {"rv": 0.27, "mon": 0.73}, "emergency": False, "abstain": None,
            "vetoes": []}  # fmt: skip
    return base | over


def test_same_decision() -> None:
    assert R.same_decision(_d(), _d(targets={"rv": 0.27 + 1e-12, "mon": 0.73}))
    assert not R.same_decision(_d(), _d(step=1))
    assert not R.same_decision(_d(), _d(targets={"rv": 0.28, "mon": 0.72}))
    assert not R.same_decision(_d(), _d(vetoes=["x"]))
    assert not R.same_decision(_d(), _d(abstain="sin precio"))
    assert not R.same_decision(_d(), None)


def test_offline_fetch_never_downloads(tmp_path: Path) -> None:
    (tmp_path / "2026-12-16.xml").write_bytes(b"<x/>")
    fetch = R.offline_fetch(tmp_path)
    assert fetch(date(2026, 12, 16)) == b"<x/>"
    with pytest.raises(BrokerDown, match="sin red"):
        fetch(date(2026, 12, 17))


def test_never_drops_or_uses_the_production_database(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "postgresql://u:p@localhost:5432/inversion"
    admin = sa.create_engine(url)
    with pytest.raises(ValueError, match="producción"):
        drop_database(admin, "inversion")
    monkeypatch.setattr(R, "load_ibkr_config", lambda: SimpleNamespace(drill=False))
    with pytest.raises(ValueError, match="producción"):
        R.drill(admin, url, Path("/nada"), datetime(2026, 12, 17, 12, tzinfo=UTC),
                scratch="inversion")  # fmt: skip


def test_refuses_while_the_order_drill_uses_the_broker(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "postgresql://u:p@localhost:5432/inversion"
    import inversion.runtime.ibkr_drill as D

    monkeypatch.setattr(R, "load_ibkr_config", lambda: SimpleNamespace(drill=True))
    monkeypatch.setattr(D, "active", lambda engine, cfg, now=None: True)
    with pytest.raises(R.OrderDrillActive, match="bróker"):
        R.drill(sa.create_engine(url), url, Path("/nada"), datetime(2026, 12, 17, 12, tzinfo=UTC))
    # programado para más adelante (ronda 2 con `desde` futuro) o ya terminado: no lo impide
    monkeypatch.setattr(D, "active", lambda engine, cfg, now=None: False)
    with pytest.raises(Exception) as other:
        R.drill(sa.create_engine(url), url, Path("/nada"), datetime(2026, 12, 17, 12, tzinfo=UTC))
    assert "bróker" not in str(other.value)
    with pytest.raises(RuntimeError, match="sesión"):
        R.drill(sa.create_engine(url), url, Path("/nada"), datetime(2026, 12, 19, 12, tzinfo=UTC))


def test_op_skips_without_failing_while_the_order_drill_is_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Revisión 2026-12-23: con el repaso de órdenes en curso, el simulacro de los miércoles se
    omite sin fallar (antes daba una alerta urgente falsa); cualquier otro error sigue fallando."""
    import dagster as dg

    from inversion.orchestration import operacion as O

    monkeypatch.setenv("INVERSION_DATABASE_URL", "postgresql://u:p@localhost:5432/inversion")
    monkeypatch.setattr(O, "is_session", lambda day: True)
    monkeypatch.setattr(O, "_engine", lambda context: None)
    monkeypatch.setattr(O.F, "default_archive", lambda: SimpleNamespace(root=Path("/nada")))

    def active(*args: object, **kwargs: object) -> dict:
        raise R.OrderDrillActive("el simulacro de órdenes está activo")

    monkeypatch.setattr(O.RD, "drill", active)
    O.op_simulacro_recuperacion(dg.build_op_context())  # no lanza

    def broken(*args: object, **kwargs: object) -> dict:
        raise RuntimeError("sin copia")

    monkeypatch.setattr(O.RD, "drill", broken)
    with pytest.raises(RuntimeError, match="sin copia"):
        O.op_simulacro_recuperacion(dg.build_op_context())
