"""Reconciliaciones del motor registradas en la familia `validacion_motor` (hito 0.9, §2).

Los runs originales de los hitos 0.6 y 0.7 no se registraron y no se pueden recuperar. Esto vuelve a
ejecutar, con el código de hoy y con registro:
- los casos calculados a mano del hito 0.6 (`tests/unit/test_backtest_cases.py`), un run con el
  número de casos que pasan;
- la reconciliación con vectorbt del hito 0.7 con datos reales (60/40, 2015-2026), un run con el
  CAGR de cada motor y la serie de rentabilidades diarias del motor.

`uv run python -m inversion.reference.reconcile`, con el código commiteado (si no, son borradores).
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import sqlalchemy as sa

from inversion.backtest.config import BacktestConfig, OrderPolicy, load_delisting, load_tax
from inversion.backtest.data import load_market, symbol_ids
from inversion.backtest.engine import FixedWeights, first_session_of_month, run_backtest
from inversion.backtest.market import Market
from inversion.backtest.synthetic import simple_costs
from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.validation.tracking import MlflowTracker

FAMILY = "validacion_motor"
TOLERANCE_PP = 0.1
START, END = date(2015, 1, 2), date(2026, 11, 30)
CAPITAL = 10_000.0


def vectorbt_nav(
    market: Market,
    weights: dict[int, float],
    start: date,
    end: date,
    init_cash: float = CAPITAL,
) -> pd.Series:
    """Misma estrategia en vectorbt: decisión en la primera sesión del mes, ejecución al cierre de
    la siguiente hasta los pesos objetivo, sin costes."""
    import vectorbt as vbt

    days = market.sessions(start, end)

    def last(i: int, d: date) -> float:
        lv = market.last_valid(i, d)
        return lv[1] if lv is not None else float("nan")

    close = pd.DataFrame(
        {i: [last(i, d) for d in days] for i in weights}, index=pd.DatetimeIndex(days)
    )
    size = pd.DataFrame(float("nan"), index=close.index, columns=close.columns)
    prev = None
    for n, d in enumerate(days):
        if first_session_of_month(d, prev) and n + 1 < len(days):
            for i, w in weights.items():
                size.at[close.index[n + 1], i] = w
        prev = d
    pf = vbt.Portfolio.from_orders(
        close,
        size=size,
        size_type="targetpercent",
        group_by=True,
        cash_sharing=True,
        call_seq="auto",
        init_cash=init_cash,
        fees=0.0,
        freq="1D",
    )
    value: pd.Series = pf.value()
    return value


def cagr(values: list[float], days: list[date]) -> float:
    years = (days[-1] - days[0]).days / 365.25
    return float((values[-1] / values[0]) ** (1 / years) - 1)


def reconcile_vectorbt(engine: sa.Engine, tracker: MlflowTracker) -> float:
    ids = symbol_ids(engine, ["EUNL.XETRA", "SXRP.XETRA"])
    market = load_market(engine, list(ids.values()), START, END)
    weights = {ids["EUNL.XETRA"]: 0.6, ids["SXRP.XETRA"]: 0.4}
    cfg = BacktestConfig(
        start=START,
        end=END,
        initial_capital=CAPITAL,
        monthly_contribution=0,
        order_policy=OrderPolicy.COMPLETO,
        rebalance_band=0.0,
        max_orders_per_rebalance=len(weights),
        fractional=True,
        costs=False,
        taxes=False,
    )
    ours = run_backtest(
        cfg, FixedWeights(weights), market, SqlPitReader(engine, metadata), simple_costs(),
        load_tax(), load_delisting(), tracker=tracker, configuracion="vectorbt_60_40_real",
        params={"tolerancia_pp": TOLERANCE_PP},
    )  # fmt: skip
    theirs = vectorbt_nav(market, weights, START, END)
    days = [r.day for r in ours.records]
    diff_pp = (cagr([r.nav for r in ours.records], days) - cagr(list(theirs.values), days)) * 100
    tracker.record_series(
        configuracion="vectorbt_60_40_real",
        variante="comparacion",
        params={"tolerancia_pp": TOLERANCE_PP, "inicio": START, "fin": END},
        metrics={"diferencia_cagr_pp": diff_pp, "pasa": float(abs(diff_pp) < TOLERANCE_PP)},
        returns=theirs.pct_change().dropna(),
        notes="serie: valor de la cartera en vectorbt",
    )
    return diff_pp


def hand_cases(tracker: MlflowTracker) -> tuple[int, int]:
    """Ejecuta los casos a mano con pytest y registra cuántos pasan."""
    import tempfile
    import xml.etree.ElementTree as ET

    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "casos.xml"
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:logging", "-p", "no:cacheprovider",
             "tests/unit/test_backtest_cases.py", f"--junit-xml={report}"],
            cwd=REPO_ROOT, capture_output=True, text=True, check=False,
        )  # fmt: skip
        root = ET.parse(report).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    assert suite is not None
    total = int(suite.get("tests", 0))
    failed = int(suite.get("failures", 0)) + int(suite.get("errors", 0))
    tracker.record_series(
        configuracion="casos_a_mano_0_6",
        variante=None,
        params={"fichero": "tests/unit/test_backtest_cases.py"},
        metrics={"casos": total, "fallan": failed, "pasa": float(failed == 0 and total > 0)},
        returns=pd.Series(dtype=float),
        notes=proc.stdout[-4000:] or "sin salida",
    )
    return total, failed


def main() -> None:
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    snapshot = f"as_of={datetime.now(UTC).isoformat(timespec='seconds')}"
    tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY, snapshot)
    total, failed = hand_cases(tracker)
    print(f"casos a mano: {total - failed}/{total} pasan")
    diff = reconcile_vectorbt(engine, tracker)
    print(f"vectorbt 60/40 real: diferencia de CAGR {diff:+.4f} pp (tolerancia {TOLERANCE_PP})")


if __name__ == "__main__":
    main()
