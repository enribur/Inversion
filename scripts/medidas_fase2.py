"""Medidas de la Fase 2 que pueden cambiar el diseño (docs/plan_fase2.md; preregistro_fase2.yaml,
`acciones_enteras`: se publica, no decide). Familia fase2_implementacion (seleccion: false).

1. Acciones enteras frente a fracciones en el motor, con el sistema completo (regla v4):
   - 2010-10 → 2026-11 con 4GLD (8PSG no existe antes de 2020-04);
   - 2020-04 → 2026-11 con 8PSG, el oro real del sistema (más caro por título).
   TWR, caída, patrimonio y desviación de los pesos reales frente al objetivo a fin de mes.
2. Caída de la cartera REAL (la que ve el motor, con deriva y efectivo) frente a la de referencia
   (SurvivalWeights) y meses en que la regla elegiría otro escalón; también en el control del 1.6
   (límite de control del 17 %, donde la regla actúa).

Uso:  uv run python scripts/medidas_fase2.py           (cuenta: registra en fase2_implementacion)
      uv run python scripts/medidas_fase2.py --smoke   (prueba sin registro)
"""

from __future__ import annotations

import os
import sys
import time
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import integracion_fase1 as IF
import numpy as np
import operativa_fase1 as OP
import pandas as pd
import riesgo_fase1 as RF
import sqlalchemy as sa
import yaml

from inversion.backtest.data import symbol_ids
from inversion.backtest.engine import BacktestResult, first_session_of_month
from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT, config_dir
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.risk.overlay import SurvivalWeights
from inversion.risk.survival import monthly_tables, required_step, survival_table
from inversion.simulation import validate as V
from inversion.simulation.inputs import CLASSES
from inversion.simulation.run import Mix
from inversion.simulation.selection import load_prereg
from inversion.validation.tracking import MlflowTracker, SinRegistro, Tracker

FAMILY = "fase2_implementacion"
pct, num = RF.pct, RF.num


def weights_path(res: BacktestResult, market: Any, ids: dict[str, int]) -> pd.DataFrame:
    """Pesos reales a fin de mes (títulos × cierre / patrimonio), por clase."""
    qty: dict[int, float] = defaultdict(float)
    by_day: dict[date, list[Any]] = defaultdict(list)
    for t in res.trades:
        by_day[t.day].append(t)
    inv = {v: k for k, v in ids.items()}
    rows = {}
    last: dict[int, float] = {}
    for rec in res.records:
        for t in by_day.get(rec.day, []):
            qty[t.iid] += t.side * t.qty
        for iid in inv:
            bar = market.bars.get(iid, {}).get(rec.day)
            if bar is not None:
                last[iid] = bar.close
        if rec.nav <= 0:
            continue
        w = {}
        for iid, q in qty.items():
            bar = market.bars.get(iid, {}).get(rec.day)
            if bar is not None:
                last[iid] = bar.close
            if abs(q) < 1e-12:
                continue
            if iid not in last:
                raise KeyError(f"sin precio conocido de {iid} el {rec.day}")
            # Último cierre conocido: un festivo solo en una bolsa no pone su peso a cero.
            w[inv[iid]] = q * last[iid] / rec.nav
        rows[pd.Timestamp(rec.day)] = w
    df = pd.DataFrame.from_dict(rows, orient="index").reindex(columns=list(CLASSES)).fillna(0.0)
    return df.resample("ME").last()


def step_at(strat: SurvivalWeights, day: date) -> int:
    """Escalón vigente al cierre de `day` según el registro de cambios de la estrategia."""
    step = 0
    for d, k, _dd in strat.log:
        if date.fromisoformat(d) <= day:
            step = k
    return step


def real_vs_reference(res: BacktestResult, strat: SurvivalWeights, s_by_month: dict[Any, Any],
                      max_dd: float) -> dict[str, float]:  # fmt: skip
    """Caída real (TWR del motor) frente a la de referencia en cada decisión mensual."""
    twr = V.twr_series(res)
    peak = twr.cummax()
    dd_real = 1 - twr / peak
    # Referencia: reproducimos la estrategia con las mismas rentabilidades diarias y su escalera.
    ref = SurvivalWeights(strat.classes, strat.ids, strat.steps, strat.daily_returns,
                          s_by_month, max_dd, strat.max_change, act=strat.act)  # fmt: skip
    diffs, mism, n = [], 0, 0
    prev: date | None = None
    for ts in twr.index:
        d = ts.date()
        dd_ref_prev = 1.0 - ref.level / ref.peak
        ref.is_rebalance_day(d, prev)
        if first_session_of_month(d, prev) and prev is not None:
            real_prev = float(dd_real.loc[pd.Timestamp(prev)])
            diffs.append(real_prev - dd_ref_prev)
            s = s_by_month.get((d.year, d.month))
            if s is not None:
                n += 1
                mism += required_step(s, real_prev, max_dd) != required_step(s, dd_ref_prev,
                                                                             max_dd)  # fmt: skip
        prev = d
    a = np.abs(np.asarray(diffs))
    return {"dif_media": float(a.mean()), "dif_p95": float(np.percentile(a, 95)),
            "dif_max": float(a.max()), "meses": float(n),
            "meses_distinto_escalon": float(mism)}  # fmt: skip


def main(smoke: bool) -> Path:
    if not smoke:
        require_clean_tree()
    system = yaml.safe_load((config_dir() / "sistema_fase1.yaml").read_text(encoding="utf-8"))
    pr14 = load_prereg(config_dir() / "preregistro_1_4.yaml")
    pr15 = yaml.safe_load((config_dir() / "preregistro_1_5.yaml").read_text(encoding="utf-8"))
    t0 = time.time()
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    as_of = IF.source_as_of(engine)
    rule = system["riesgo"]["regla_supervivencia"]
    max_dd, h, cap = float(system["riesgo"]["caida_maxima"]), int(rule["horizonte_meses"]), float(
        rule["cambio_maximo_mes"])  # fmt: skip
    base = {k: float(v) for k, v in system["mezcla"].items()}
    st = OP.build_state(engine, reader, as_of, pr14)
    rets = st.history.returns[list(CLASSES)]
    steps = IF.system_ladder(system, base)
    df, _q, _w, market, current, _sw = RF.load_data(engine, pr15)
    df = df[list(CLASSES)]
    daily = {ts.date(): row for ts, row in zip(pd.DatetimeIndex(df.index), df.to_numpy(),
                                                strict=True)}  # fmt: skip
    old_gold = {**{k: current[k] for k in CLASSES},
                "oro": symbol_ids(engine, ["4GLD.XETRA"])["4GLD.XETRA"]}  # fmt: skip
    new_gold = {**{k: current[k] for k in CLASSES},
                "oro": symbol_ids(engine, ["8PSG.XETRA"])["8PSG.XETRA"]}  # fmt: skip
    windows = {"2010-2026 (4GLD)": ((date(2010, 10, 1), date(2026, 11, 30)), old_gold),
               "2020-2026 (8PSG)": ((date(2020, 4, 1), date(2026, 11, 30)), new_gold)}  # fmt: skip
    s_by_month = monthly_tables(rets, steps, h, pd.period_range("2010-10", "2026-11", freq="M"))
    tracker: Tracker | MlflowTracker
    if smoke:
        tracker = SinRegistro("prueba de humo de las medidas de la Fase 2")
    else:
        tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY,
                                f"as_of={datetime.now(UTC).isoformat()}")  # fmt: skip

    def run(win: tuple[date, date], ids: dict[str, int], frac: bool, s_map: dict[Any, Any],
            dd_lim: float, tag: str) -> tuple[BacktestResult, SurvivalWeights]:  # fmt: skip
        strat = SurvivalWeights(CLASSES, ids, steps, daily, s_map, dd_lim, cap, name=tag)
        res = V.engine_run(market, reader, ids, Mix("sistema_fase1", base), tracker,
                           fractional=frac, limits=True, tariff="ibkr_fija", min_order=500.0,
                           configuracion=f"medidas_fase2:{tag}", window=win, strategy=strat,
                           min_liquidity=0.0)  # fmt: skip
        return res, strat

    shares: dict[str, dict[str, dict[str, float]]] = {}
    gaps: dict[str, dict[str, float]] = {}
    for wname, (win, ids) in windows.items():
        shares[wname] = {}
        for frac in (True, False):
            tag = f"{'fracciones' if frac else 'enteras'}:{wname}"
            res, strat = run(win, ids, frac, s_by_month, max_dd, tag)
            twr = V.twr_series(res)
            w = weights_path(res, market, ids)
            # Objetivo del escalón vigente cada mes (no siempre el escalón 0: si la regla actúa,
            # la desviación se mide frente a lo que el sistema quería).
            target = pd.DataFrame([steps[step_at(strat, ts.date())] for ts in w.index],
                                  index=w.index, columns=list(CLASSES))  # fmt: skip
            dev_all = (w - target).abs().sum(axis=1) / 2  # distancia de la mezcla al objetivo
            # El arranque (100 € y compras de 500 €: cada compra va a una sola clase) se separa del
            # régimen: la mezcla tarda en formarse. Régimen = desde el mes 25.
            dev, eq = dev_all.iloc[24:], (w["rv"] + w["es"]).iloc[24:]
            first_ok = dev_all[dev_all <= 0.05]
            months_to_mix = (int(np.flatnonzero(dev_all.to_numpy() <= 0.05)[0]) + 1
                             if len(first_ok) else -1)  # fmt: skip
            shares[wname]["fracciones" if frac else "enteras"] = {
                "twr": V.annualized(V.month_end(twr)), "caida": V.drawdown_of(twr),
                "neto": float(res.after_tax_value), "aportado": float(res.records[-1].contributed),
                "desv_media": float(dev.mean()), "desv_p95": float(dev.quantile(0.95)),
                "desv_max": float(dev.max()), "rv_min": float(eq.min()),
                "efectivo_medio": float(np.mean([r.cash / r.nav for r in res.records
                                                 if r.nav > 0])),
                "operaciones": float(len(res.trades)), "meses_hasta_mezcla": float(months_to_mix),
                "desv_arranque": float(dev_all.iloc[:24].mean()),
                "costes": float(sum(res.costs_breakdown.values())),
            }  # fmt: skip
            if frac and wname.startswith("2010"):
                gaps["sistema (regla 25 %)"] = real_vs_reference(res, strat, s_by_month, max_dd)
    # Control del 1.6: límite del 17 % y tabla S fija, donde la regla sí actúa.
    s_full = survival_table(rets.to_numpy(), steps, h)
    const = {k: s_full for k in s_by_month}
    win0, ids0 = windows["2010-2026 (4GLD)"]
    res, strat = run(win0, ids0, True, const, 0.17, "control_17")
    gaps["control (límite 17 %)"] = real_vs_reference(res, strat, const, 0.17)
    gaps["control (límite 17 %)"]["cambios_de_escalon"] = float(len(strat.log))

    out_dir = Path(os.environ.get("SCRATCH", "/tmp")) if smoke else REPO_ROOT / "docs" / "calidad"
    out = out_dir / f"{datetime.now(UTC).date()}_medidas_fase2{'_smoke' if smoke else ''}.md"
    out.write_text(render(shares, gaps, as_of, time.time() - t0, smoke), encoding="utf-8")
    print(out)
    return out


def render(shares: dict[str, Any], gaps: dict[str, Any], as_of: datetime, secs: float,
           smoke: bool) -> str:  # fmt: skip
    L: list[str] = []
    a = L.append
    a(f"# Medidas de la Fase 2: acciones enteras y caída real — {datetime.now(UTC).date()}")
    a("")
    if smoke:
        a("**PRUEBA (smoke): no registrada.**")
        a("")
    a(f"Datos `as_of={as_of.isoformat()}`; sistema congelado con la regla v4; tarifa fija de IBKR, "
      f"umbral de 500 € y aportaciones de la validación del 1.4. Tiempo: {secs / 60:.1f} "
      "min.")  # fmt: skip
    a("")
    a("## 1. Acciones enteras frente a fracciones")
    a("")
    a("| Ventana | Modo | TWR anual | Caída máx. | Neto tras IRPF | Desviación en régimen "
      "media / p95 / máx | RV mínima en régimen | Desviación media 1.os 24 meses | Meses hasta "
      "desviación ≤ 5 % | Efectivo medio | Operaciones | Costes |")  # fmt: skip
    a("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for wname, d in shares.items():
        for mode, m in d.items():
            a(f"| {wname} | {mode} | {pct(m['twr'], 2)} | {pct(m['caida'], 1)} | "
              f"{m['neto']:,.0f} € | {pct(m['desv_media'], 1)} / {pct(m['desv_p95'], 1)} / "
              f"{pct(m['desv_max'], 1)} | {pct(m['rv_min'], 1)} | {pct(m['desv_arranque'], 1)} | "
              f"{m['meses_hasta_mezcla']:.0f} | {pct(m['efectivo_medio'], 1)} | "
              f"{m['operaciones']:.0f} | {m['costes']:,.0f} € |".replace(",", "."))  # fmt: skip
    a("")
    a(
        "Desviación = ½ Σ |peso real − objetivo| a fin de mes: la fracción de la cartera que está "
        "donde no toca. Régimen = desde el mes 25 (el arranque con 100 € y compras de 500 € se "
        "muestra aparte)."
    )
    a("")
    a("## 2. Caída real frente a la de referencia en cada decisión mensual")
    a("")
    a("| Caso | |real − referencia| media / p95 / máx | Meses | Meses con otro escalón requerido |")
    a("|---|---|---|---|")
    for k, g in gaps.items():
        a(f"| {k} | {pct(g['dif_media'], 2)} / {pct(g['dif_p95'], 2)} / {pct(g['dif_max'], 2)} | "
          f"{g['meses']:.0f} | {g['meses_distinto_escalon']:.0f} |")  # fmt: skip
    a("")
    return "\n".join(L)


if __name__ == "__main__":
    main("--smoke" in sys.argv)
