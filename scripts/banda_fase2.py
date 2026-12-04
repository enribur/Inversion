"""Hito 2.7c: la venta por límite exterior se dispara por encima del máximo + la banda
(config/preregistro_2_7c.yaml, venta_por_limite_con_banda).

Mide la corrección frente al sistema actual (con las correcciones del 2.7 y 2.7b), en el motor
(periodo completo y 75 arranques de 120
meses) y en el simulador del 1.3/1.4, y aplica la regla de adopción preregistrada. Familia
fase2_implementacion (no elige entre variantes: una sola corrección).

Uso:  uv run python scripts/banda_fase2.py           (cuenta: registra)
      uv run python scripts/banda_fase2.py --smoke   (prueba corta sin registro)
"""

from __future__ import annotations

import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import operativa_fase1 as OP
import pandas as pd
import puerta_fase2 as P
import yaml

from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT, config_dir
from inversion.risk.overlay import SurvivalWeights
from inversion.simulation import validate as V
from inversion.simulation.allocation import init, specs
from inversion.simulation.inputs import CLASSES
from inversion.simulation.operativa import Variant
from inversion.simulation.policy import SimLadder
from inversion.simulation.run import Mix
from inversion.simulation.selection import load_prereg
from inversion.validation.tracking import MlflowTracker

FLOOR = 500.0 / V.BAND  # ≈ 6.667 €: desde aquí rige el recorte y se mide


def worst_over_max(
    res: Any,
    market: Any,
    ids: dict[str, int],
    lc: dict[str, str],
    outer: dict[str, dict[str, float]],
) -> float:
    """Mayor exceso del peso real de una clase de risk_limits.yaml sobre su máximo, al cierre de
    cada sesión con compras y patrimonio ≥ 6.667 € (negativo: siempre por debajo)."""
    qty: dict[int, float] = defaultdict(float)
    by_day: dict[date, list[Any]] = defaultdict(list)
    for t in res.trades:
        by_day[t.day].append(t)
    inv = {v: k for k, v in ids.items()}
    worst = -1.0
    for rec in res.records:
        trades = by_day.get(rec.day, [])
        for t in trades:
            qty[t.iid] += t.side * t.qty
        if rec.nav < FLOOR or not any(t.side > 0 for t in trades):
            continue
        w: dict[str, float] = defaultdict(float)
        for i, x in qty.items():
            lv = market.last_valid(i, rec.day)
            if lv:
                eur = market.to_eur(lv[1], market.info[i].currency, rec.day)
                w[lc[inv[i]]] += x * eur / rec.nav
        for c, b in outer.items():
            if c in w:
                worst = max(worst, w[c] - float(b["max"]))
    return worst  # fmt: skip


def main(smoke: bool) -> Path:
    if not smoke:
        require_clean_tree()
    t0 = time.time()
    pre = yaml.safe_load((config_dir() / "preregistro_2_7.yaml").read_text(encoding="utf-8"))
    G = P.Gate(smoke)
    outer = yaml.safe_load((config_dir() / "risk_limits.yaml").read_text(encoding="utf-8"))[
        "outer_limits"
    ]
    lc = {c: G.system.limit_class[c].value for c in G.system.classes}
    full = (date(2024, 1, 2), date(2026, 11, 30)) if smoke else (date(2010, 10, 1),
                                                                  date(2026, 11, 30))  # fmt: skip

    def run(win: tuple[date, date], cap: bool, tag: str) -> Any:
        strat = SurvivalWeights(CLASSES, G.ids4, G.steps, G.daily, G.s_by_month, G.system.max_dd,
                                G.system.max_change, name=f"banda:{tag}")  # fmt: skip
        return V.engine_run(G.market, G.reader, G.ids4, Mix("sistema_fase1", G.base), G.tracker,
                            fractional=False, limits=True, tariff=G.system.tariff,
                            min_order=G.system.min_order_eur,
                            configuracion=f"banda_fase2:{'con' if cap else 'sin'}:{tag}",
                            window=win, strategy=strat, min_liquidity=G.system.min_cash,
                            spain_cap=True, class_cap=True, cap_band=cap)  # fmt: skip

    def summary(res: Any) -> dict[str, float]:
        idx = V.twr_series(res)
        return {"neto": float(res.after_tax_value), "twr": V.annualized(V.month_end(idx)),
                "caida": V.drawdown_of(idx),
                "exceso": worst_over_max(res, G.market, G.ids4, lc, outer),
                "operaciones": float(len(res.trades))}  # fmt: skip

    eng: dict[str, Any] = {}
    a, b = run(full, False, "completo"), run(full, True, "completo")
    eng["completo"] = (summary(a), summary(b))
    rows = []
    for win in P.windows(smoke):
        a, b = run(win, False, str(win[0])), run(win, True, str(win[0]))
        sa_, sb = summary(a), summary(b)
        rows.append({"win": win, "sin": sa_, "con": sb, "delta": sb["neto"] / sa_["neto"] - 1})
        print(win[0], f"Δ {rows[-1]['delta']:+.3%} exceso {sa_['exceso']:+.3f} → "
              f"{sb['exceso']:+.3f}", flush=True)  # fmt: skip
    deltas = np.array([r["delta"] for r in rows])
    # --- Simulador del 1.3/1.4 con el sistema ----------------------------------------------------
    pr14 = load_prereg(config_dir() / "preregistro_1_4.yaml")
    st = OP.build_state(G.db, G.reader, G.as_of, pr14)
    rv2 = pr14["revision_2"]["variante"]
    task0 = replace(OP.task_of(Variant("ibkr_fija", 500.0, "monetario"), pr14), name="sistema",
                    money=float(rv2["monetario"]),
                    min_liquidity=float(rv2["liquidez_minima_efectivo"]))  # fmt: skip
    mix, _risk, _w = specs(task0, st)
    if not np.allclose(mix.vector(), G.steps[0]):
        raise SystemExit(f"la mezcla del simulador no es la del sistema: {mix.vector()}")
    s_full = P.survival_table(G.rets.to_numpy(), G.steps, G.system.horizon)
    overlay = SimLadder(tuple(tuple(float(v) for v in w) for w in G.steps),
                        tuple(float(v) for v in s_full), G.system.max_dd,
                        G.system.max_change)  # fmt: skip
    t_sin = replace(task0, name="sistema_supervivencia_espana_maximos", risk_overlay=overlay,
                    spain_cap=True, class_cap=True)  # fmt: skip
    t_con = replace(t_sin, name="sistema_supervivencia_espana_maximos_banda", cap_band=True)
    with ProcessPoolExecutor(2, initializer=init, initargs=(st,)) as ex:
        (u0, h0, w0), (u1, h1, w1) = list(ex.map(OP._eval, [t_sin, t_con]))
    central = float(pr14["prima_central"])
    sim = {"sin": u0.wealth[central], "con": u1.wealth[central], "p_sin": max(u0.p.values()),
           "p_con": max(u1.p.values()), "w2_sin": w0, "w2_con": w1}  # fmt: skip
    # --- Regla de adopción ---------------------------------------------------------------------
    thr = float(pre["adopcion"]["umbral"])
    cost_eng = -float(deltas.mean())
    cost_sim = 1 - sim["con"] / sim["sin"]
    conds = {"coste en el motor ≤ 0,53 %": cost_eng <= thr + 1e-12,
             "coste en el simulador ≤ 0,53 %": cost_sim <= thr + 1e-12,
             "peor probabilidad no sube > 0,1 pp":
                 sim["p_con"] <= sim["p_sin"] + 0.001}  # fmt: skip
    adopted = all(conds.values())
    if not smoke:
        assert isinstance(G.tracker, MlflowTracker)
        for name, u, h in (("sin", u0, h0), ("con", u1, h1)):
            G.tracker.record_series(
                configuracion=f"banda_fase2_simulador:{name}", variante=None,
                params={"variante": name, "preregistro": "config/preregistro_2_7c.yaml"},
                metrics={"p_peor": max(u.p.values()), "patrimonio_neto_p50": u.wealth[central],
                         "coste_motor": cost_eng, "coste_simulador": cost_sim,
                         "adoptada": float(adopted)},
                returns=pd.Series(h, index=pd.DatetimeIndex(st.history.returns.index)),
                notes="simulador del 1.3/1.4 con el sistema; venta por límite con banda (2.7c)",
            )  # fmt: skip
    R = {
        "eng": eng,
        "full": full,
        "rows": rows,
        "deltas": deltas,
        "sim": sim,
        "conds": conds,
        "adopted": adopted,
        "as_of": G.as_of,
        "secs": time.time() - t0,
    }
    out_dir = Path(os.environ.get("SCRATCH", "/tmp")) if smoke else REPO_ROOT / "docs" / "calidad"
    out = out_dir / f"{datetime.now(UTC).date()}_banda_fase2{'_smoke' if smoke else ''}.md"
    out.write_text(render(R, smoke), encoding="utf-8")
    print(out)
    return out


def render(R: dict[str, Any], smoke: bool) -> str:
    L: list[str] = []
    a = L.append
    a(f"# Venta por límite con banda (2.7c) — {datetime.now(UTC).date()}")
    a("")
    if smoke:
        a("**PRUEBA (smoke): no registrada.**")
        a("")
    a("Frente al sistema actual (con las correcciones del 2.7 y del 2.7b).")
    a("")
    a(f"Preregistro `config/preregistro_2_7c.yaml`. Datos `as_of={R['as_of'].isoformat()}`. "
      f"Tiempo: {R['secs'] / 60:.0f} min.")  # fmt: skip
    a("")
    a("## Motor (sistema congelado, 4GLD, acciones enteras)")
    a("")
    s, c = R["eng"]["completo"]
    a(
        "| Caso | Neto tras IRPF | TWR | Caída | Peor exceso sobre el máximo tras una compra "
        "(≥ 6.667 €) | Operaciones |"
    )
    a("|---|---|---|---|---|---|")
    for name, m in (("Sin corrección", s), ("Con corrección", c)):
        a(f"| {name} ({R['full'][0]} → {R['full'][1]}) | {m['neto']:,.0f} € | {m['twr']:.2%} | "
          f"{m['caida']:.1%} | "
          f"{m['exceso']:+.1%} | {m['operaciones']:.0f} |".replace(",", "."))  # fmt: skip
    a("")
    d = R["deltas"]
    sm = [r["sin"]["exceso"] for r in R["rows"]]
    cm = [r["con"]["exceso"] for r in R["rows"]]
    a(f"**{len(d)} arranques de 120 meses:** Δ patrimonio neto media {d.mean():+.3%}, mediana "
      f"{np.median(d):+.3%}, p10 {np.percentile(d, 10):+.3%}, p90 {np.percentile(d, 90):+.3%}. "
      f"Peor exceso sobre el máximo tras una compra: sin corrección {max(sm):+.1%} (arranques "
      f"por encima del máximo: {sum(x > 1e-9 for x in sm)}; del máximo + 7,5 pp: "
      f"{sum(x > 0.075 for x in sm)}), con corrección {max(cm):+.1%} "
      f"({sum(x > 1e-9 for x in cm)}; {sum(x > 0.075 for x in cm)}).")  # fmt: skip
    a("")
    sim = R["sim"]
    a("## Simulador del 1.3/1.4")
    a("")
    a(
        f"Patrimonio neto mediano (prima central): {sim['sin']:,.0f} € sin corrección, "
        f"{sim['con']:,.0f} € con ella ({sim['con'] / sim['sin'] - 1:+.3%}). Peor probabilidad de "
        f"superar el límite de caída: {sim['p_sin']:.2%} → {sim['p_con']:.2%}.".replace(",", ".")
    )
    a("")
    a("## Regla de adopción")
    a("")
    for k, ok in R["conds"].items():
        a(f"- {'✔' if ok else '✘'} {k}")
    a("")
    a(f"**{'ADOPTADA' if R['adopted'] else 'NO ADOPTADA: decide el titular'}.**")
    return "\n".join(L)


if __name__ == "__main__":
    main("--smoke" in sys.argv)
