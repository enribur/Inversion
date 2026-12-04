"""Gemelo del runtime con datos reales (Fase 2, revisión del 2.3; adelanto de la fidelidad del 2.7).

El runtime real (libro → caída real → Risk Engine → plan → ejecución), reiniciado cada día desde una
base de datos propia (SQLite en memoria: no toca el libro de producción), recorre la historia
2020-04 → 2026-11 con los instrumentos del sistema (8PSG) y la regla v4 con sus tablas mensuales. Se
compara operación a operación con el motor validado en la misma ventana.

Uso:  uv run python scripts/gemelo_fase2.py           (cuenta: el motor queda registrado)
      uv run python scripts/gemelo_fase2.py --smoke   (prueba: 2025-2026, sin registro)
"""

from __future__ import annotations

import os
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import integracion_fase1 as IF
import operativa_fase1 as OP
import pandas as pd
import riesgo_fase1 as RF
import sqlalchemy as sa
import yaml

from inversion.backtest.config import load_costs, load_tax
from inversion.backtest.data import symbol_ids
from inversion.backtest.engine import decision_as_of
from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT, config_dir
from inversion.db.schema import instrument, metadata, order_plan, portfolio_event, risk_decision
from inversion.pit.api import SqlPitReader
from inversion.portfolio.ledger import load, replay
from inversion.risk.overlay import SurvivalWeights
from inversion.risk.risk_engine import month_key
from inversion.risk.survival import monthly_tables
from inversion.risk.system import load_system
from inversion.runtime.daily import Context
from inversion.runtime.twin import run_twin
from inversion.simulation import validate as V
from inversion.simulation.inputs import CLASSES
from inversion.simulation.run import Mix
from inversion.simulation.selection import load_prereg
from inversion.validation.tracking import MlflowTracker, SinRegistro, Tracker

FAMILY = "fase2_implementacion"


def main(smoke: bool) -> Path:
    if not smoke:
        require_clean_tree()
    t0 = time.time()
    system = load_system()
    doc = yaml.safe_load((config_dir() / "sistema_fase1.yaml").read_text(encoding="utf-8"))
    pr14 = load_prereg(config_dir() / "preregistro_1_4.yaml")
    pr15 = yaml.safe_load((config_dir() / "preregistro_1_5.yaml").read_text(encoding="utf-8"))
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    as_of = IF.source_as_of(engine)
    base = {k: float(v) for k, v in doc["mezcla"].items()}
    st = OP.build_state(engine, reader, as_of, pr14)
    rets = st.history.returns[list(CLASSES)]
    steps = IF.system_ladder(doc, base)
    df, _q, _w, market, current, _sw = RF.load_data(engine, pr15)
    df = df[list(CLASSES)]
    daily = {ts.date(): row for ts, row in zip(pd.DatetimeIndex(df.index), df.to_numpy(),
                                                strict=True)}  # fmt: skip
    ids = {**{k: current[k] for k in CLASSES},
           "oro": symbol_ids(engine, ["8PSG.XETRA"])["8PSG.XETRA"]}  # fmt: skip
    win = (date(2025, 1, 2), date(2026, 11, 30)) if smoke else (date(2020, 4, 1),
                                                                date(2026, 11, 30))  # fmt: skip
    months = pd.period_range(f"{win[0]:%Y-%m}", "2026-11", freq="M")
    s_by_month = monthly_tables(rets, steps, system.horizon, months)
    tracker: Tracker | MlflowTracker
    if smoke:
        tracker = SinRegistro("prueba de humo del gemelo")
    else:
        tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY,
                                f"as_of={datetime.now(UTC).isoformat()}")  # fmt: skip
    strat = SurvivalWeights(CLASSES, ids, steps, daily, s_by_month, system.max_dd,
                            system.max_change, name="gemelo:motor")  # fmt: skip
    res = V.engine_run(market, reader, ids, Mix("sistema_fase1", base), tracker,
                       fractional=False, limits=True, tariff=system.tariff,
                       min_order=system.min_order_eur, configuracion="gemelo_fase2:motor",
                       window=win, strategy=strat, min_liquidity=system.min_cash,
                       spain_cap=system.spain_cap, class_cap=system.class_cap,
                       cap_band=system.cap_band)  # fmt: skip
    t_engine = time.time() - t0
    # Gemelo: base de datos propia en memoria.
    twin_db = sa.create_engine("sqlite://")
    for t in (instrument, portfolio_event, risk_decision, order_plan):
        t.create(twin_db)
    tables = {f"{y:04d}-{m:02d}": s for (y, m), s in s_by_month.items()}
    ctx = Context(market, reader, ids, load_costs(), load_tax(), tables)
    days = market.sessions(*win)
    outcomes = run_twin(twin_db, "gemelo", system, ctx, days, 100.0, 250.0)
    t_twin = time.time() - t0 - t_engine
    with twin_db.connect() as conn:
        evs = load(conn, "gemelo", decision_as_of(days[-1]))
    twin = sorted((e.valid_from, e.instrument_id, 1 if e.kind.value == "compra" else -1, e.qty)
                  for e in evs if e.kind.value in ("compra", "venta"))  # fmt: skip
    eng = sorted((t.day, t.iid, t.side, t.qty) for t in res.trades)
    state = replay(evs, load_tax())
    stats: dict[str, Any] = {
        "operaciones_motor": len(eng), "operaciones_gemelo": len(twin),
        "solo_motor": sorted(set(eng) - set(twin))[:10],
        "solo_gemelo": sorted(set(twin) - set(eng))[:10],
        "caja_motor": res.records[-1].cash, "caja_gemelo": state.cash,
        "irpf_motor": res.records[-1].taxes_paid, "irpf_gemelo": state.taxes_paid,
        "abstenciones": sum(1 for o in outcomes if o.decision.abstain),
        "planes_abstenidos": sum(1 for o in outcomes if o.plan is not None and o.plan.abstain),
        "escalones": sorted({o.decision.step for o in outcomes}),
        "caida_real_max": max(o.drawdown_prev for o in outcomes),
        "meses": len({month_key(d) for d in days}),
        "t_motor": t_engine, "t_gemelo": t_twin,
    }  # fmt: skip
    out_dir = Path(os.environ.get("SCRATCH", "/tmp")) if smoke else REPO_ROOT / "docs" / "calidad"
    today = datetime.now(UTC).date()
    out = out_dir / f"{today}_gemelo_fase2{'_smoke' if smoke else ''}.md"
    out.write_text(render(stats, win, as_of, smoke), encoding="utf-8")
    print(out)
    return out


def render(s: dict[str, Any], win: tuple[date, date], as_of: datetime, smoke: bool) -> str:
    same = s["solo_motor"] == [] and s["solo_gemelo"] == []
    L = [f"# Gemelo del runtime con datos reales — {datetime.now(UTC).date()}", ""]
    if smoke:
        L += ["**PRUEBA (smoke): no registrada.**", ""]
    L += [
        f"Ventana {win[0]} → {win[1]} ({s['meses']} meses), datos `as_of={as_of.isoformat()}`, "
        "sistema congelado (regla v4 con tablas mensuales, 8PSG), 100 € iniciales y 250 €/mes. "
        "El runtime real se reinicia cada día desde su base de datos.",
        "",
        "| | Motor validado | Gemelo (runtime real) |",
        "|---|---|---|",
        f"| Operaciones | {s['operaciones_motor']} | {s['operaciones_gemelo']} |",
        f"| Caja final | {s['caja_motor']:.2f} € | {s['caja_gemelo']:.2f} € |",
        f"| IRPF pagado | {s['irpf_motor']:.2f} € | {s['irpf_gemelo']:.2f} € |",
        f"| Tiempo | {s['t_motor']:.0f} s | {s['t_gemelo']:.0f} s |",
        "",
        f"**Operación a operación: {'idénticas' if same else 'DIFERENTES'}.**",
        "",
    ]
    if not same:
        L += [f"- Solo en el motor (primeras 10): {s['solo_motor']}",
              f"- Solo en el gemelo (primeras 10): {s['solo_gemelo']}", ""]  # fmt: skip
    L += [
        f"- Escalones usados por el Risk Engine: {s['escalones']}; caída real máxima al decidir: "
        f"{s['caida_real_max']:.1%}.",
        f"- Días con abstención del Risk Engine: {s['abstenciones']} (datos del día ausentes en "
        f"alguna bolsa); planes abstenidos: {s['planes_abstenidos']}.",
        "",
    ]
    return "\n".join(L)


if __name__ == "__main__":
    main("--smoke" in sys.argv)
