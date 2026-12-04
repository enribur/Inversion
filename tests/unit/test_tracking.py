"""Registro obligatorio de ensayos (hito 0.9)."""

from __future__ import annotations

import inspect
import re
from datetime import date
from pathlib import Path
from unittest import mock

import pytest
import sqlalchemy as sa

from inversion.backtest.config import BacktestConfig, load_delisting, load_tax
from inversion.backtest.engine import FixedWeights, run_backtest
from inversion.backtest.market import Market
from inversion.backtest.synthetic import etf, flat_bars, pit_reader, simple_costs, weekdays
from inversion.core.config import REPO_ROOT
from inversion.db.schema import trial_ledger
from inversion.validation import tracking
from inversion.validation.tracking import (
    Family,
    MlflowTracker,
    SinRegistro,
    count_trials,
    ledger_vs_mlflow,
    load_families,
)

FAMILIES = {"pruebas": Family("pruebas", "0.9", "tests", True)}


def _engine() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    trial_ledger.create(eng)
    return eng


def _run(tracker: object, **kw: object) -> object:
    days = weekdays(date(2023, 1, 2), date(2023, 3, 31))
    m = Market(info={1: etf(1)}, bars={1: flat_bars(days, 10.0)})
    cfg = BacktestConfig(start=days[0], end=days[-1], costs=False)
    return run_backtest(
        cfg, FixedWeights({1: 1.0}), m, pit_reader(m), simple_costs(), load_tax(),
        load_delisting(), tracker=tracker, **kw,  # type: ignore[arg-type]
    )  # fmt: skip


def test_run_backtest_requires_a_tracker() -> None:
    param = inspect.signature(run_backtest).parameters["tracker"]
    assert param.default is inspect.Parameter.empty and param.kind is param.KEYWORD_ONLY


def test_sin_registro_leaves_a_warning() -> None:
    res = _run(SinRegistro("depuración"))
    assert any("sin registro" in w for w in res.warnings)  # type: ignore[attr-defined]


def test_sin_registro_is_not_used_in_production_code() -> None:
    offenders = [
        str(p.relative_to(REPO_ROOT))
        for p in (REPO_ROOT / "src").rglob("*.py")
        if p.name != "tracking.py" and re.search(r"SinRegistro\(", p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_unregistered_family_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no preregistrada"):
        MlflowTracker(f"file://{tmp_path}", _engine(), "inventada", "s", FAMILIES)


def test_families_file_is_valid() -> None:
    fams = load_families()
    assert {"fase0_referencia", "validacion_motor"} <= set(fams)


def test_registered_run_goes_to_mlflow_and_ledger(tmp_path: Path) -> None:
    eng = _engine()
    t = MlflowTracker(f"file://{tmp_path}", eng, "pruebas", "sintetico", FAMILIES)
    _run(t, configuracion="a")
    _run(t, configuracion="a", variante="costes x2")  # variante: no suma intentos
    _run(t, configuracion="b")
    assert count_trials(eng, "pruebas") == 2
    assert any(tmp_path.rglob("rentabilidades.parquet"))
    missing_in_ledger, missing_in_mlflow = ledger_vs_mlflow(eng, f"file://{tmp_path}", "pruebas")
    assert missing_in_ledger == set() and missing_in_mlflow == set()


def test_dirty_tree_runs_are_drafts_that_still_count(tmp_path: Path) -> None:
    eng = _engine()
    t = MlflowTracker(f"file://{tmp_path}", eng, "pruebas", "sintetico", FAMILIES)
    with mock.patch("inversion.backtest.results.git_dirty", return_value=(True, "abc")):
        _run(t, configuracion="probada en borrador")
    with eng.connect() as conn:
        row = conn.execute(sa.select(trial_ledger)).mappings().one()
    assert row["borrador"] is True
    assert count_trials(eng, "pruebas") == 1


def test_deleted_mlflow_run_is_still_detected(tmp_path: Path) -> None:
    from mlflow.tracking import MlflowClient

    eng = _engine()
    uri = f"file://{tmp_path}"
    t = MlflowTracker(uri, eng, "pruebas", "sintetico", FAMILIES)
    _run(t, configuracion="a")
    run_id = next(iter(ledger_vs_mlflow(eng, uri, "pruebas")[1] | _ledger_ids(eng)))
    MlflowClient(uri).delete_run(run_id)
    assert ledger_vs_mlflow(eng, uri, "pruebas") == (set(), set())  # borrado ≠ desaparecido
    assert count_trials(eng, "pruebas") == 1


def test_mlflow_failure_fails_the_run(tmp_path: Path) -> None:
    t = MlflowTracker(f"file://{tmp_path}", _engine(), "pruebas", "s", FAMILIES)
    with (
        mock.patch.object(tracking.MlflowTracker, "record_series", side_effect=OSError("caído")),
        pytest.raises(OSError),
    ):
        _run(t)


def _ledger_ids(eng: sa.Engine) -> set[str]:
    with eng.connect() as conn:
        return {str(x) for x in conn.execute(sa.select(trial_ledger.c.mlflow_run_id)).scalars()}


def test_backfill_old_runs_is_idempotent_and_marks_untagged_as_draft(tmp_path: Path) -> None:
    import mlflow

    from inversion.validation.backfill import backfill

    uri = f"file://{tmp_path}"
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment("fase0_referencia")
    for tags in ({}, {"git_dirty": "False", "git_diff_sha256": "d"}):
        with mlflow.start_run():
            mlflow.log_params({"estrategia": "60_40", "prueba": "x"})
            mlflow.set_tags(tags)
    eng = _engine()
    assert sum(backfill(eng, uri, "fase0_referencia").values()) == 2
    assert sum(backfill(eng, uri, "fase0_referencia").values()) == 0
    with eng.connect() as conn:
        drafts = sorted(conn.execute(sa.select(trial_ledger.c.borrador)).scalars())
    assert drafts == [False, True]
    assert count_trials(eng, "fase0_referencia") == 1


def test_the_draft_mark_covers_the_measurement_scripts() -> None:
    """Auditoría 2026-12-04: las reglas de adopción viven en scripts/; un cambio sin commitear ahí
    también marca el ensayo como borrador."""
    from inversion.backtest.results import TRACKED

    assert {"src", "config", "scripts", "migrations"} <= set(TRACKED)
