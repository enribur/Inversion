"""Preregistro 4.9 (config/preregistro_4_9.yaml): vender la renta variable tras un día de caída
fuerte frente a mantener. Una sola ejecución, registrada en MLflow y en el registro de ensayos.

Uso: uv run python scripts/caidas_fase4.py [--humo]   (--humo: sin registrar, para probar)
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import sqlalchemy as sa
import yaml

from inversion.core.config import config_dir
from inversion.validation.crash_rule import DAYS, arm_stats, rule_returns, stationary_bootstrap_p
from inversion.validation.overfit import deflated_sharpe
from inversion.validation.tracking import MlflowTracker, count_trials

PRE = yaml.safe_load((config_dir() / "preregistro_4_9.yaml").read_text(encoding="utf-8"))
OUT = Path("docs/calidad/2026-12-17_caidas_fase4.md")


def index_returns(eng: sa.Engine, code: str, first: str, last: str) -> pd.Series:
    """Última versión conocida de cada sesión (tabla bitemporal) y su rentabilidad diaria."""
    q = sa.text(
        "select distinct on (valid_from) valid_from, level from index_level_daily "
        "where index_code = :c order by valid_from, known_at desc"
    )
    with eng.connect() as c:
        rows = c.execute(q, {"c": code}).all()
    s = pd.Series({pd.Timestamp(d): float(v) for d, v in rows}).sort_index()
    r = s.pct_change().dropna()
    return r.loc[first:last]


def eur_cash(eng: sa.Engine, idx: pd.DatetimeIndex) -> pd.Series:
    """Liquidez en euros: DE_TAGESGELD hasta 1998, EONIA hasta 2019-09, €STR después; tipo anual
    en % convertido a diario y arrastrado hasta el siguiente dato conocido."""
    q = sa.text(
        "select distinct on (rate_code, valid_from) rate_code, valid_from, rate_pct "
        "from risk_free_rate where rate_code in ('DE_TAGESGELD','EONIA','ESTR') "
        "order by rate_code, valid_from, known_at desc"
    )
    with eng.connect() as c:
        rows = c.execute(q).all()
    by = {"DE_TAGESGELD": (date(1900, 1, 1), date(1998, 12, 31)),
          "EONIA": (date(1999, 1, 1), date(2019, 9, 30)),
          "ESTR": (date(2019, 10, 1), date(2100, 1, 1))}  # fmt: skip
    pts = {pd.Timestamp(d): float(v) for code, d, v in rows if by[code][0] <= d <= by[code][1]}
    rate = pd.Series(pts).sort_index()
    return (rate.reindex(rate.index.union(idx)).ffill().reindex(idx) / 100 / DAYS).fillna(0.0)


def run_variants(r: pd.Series, cash: pd.Series, cost: float) -> dict[str, tuple]:
    out = {}
    for name, v in PRE["variantes"].items():
        res, o = rule_returns(r, cash, float(v["x"]), int(v["k"]), cost)
        out[name] = (res, o, arm_stats(res, cash, o))
    return out


def main(argv: list[str]) -> int:
    smoke = "--humo" in argv
    eng = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    cost = float(PRE["regla"]["costes_pb_por_lado"]) / 1e4
    d, v, p = PRE["datos"]["descubrimiento"], PRE["datos"]["validacion"], PRE["datos"]["publicacion"]
    r_d = index_returns(eng, d["serie"], str(d["desde"]), str(d["hasta"]))
    c_d = pd.Series(0.0, index=r_d.index)
    r_v = index_returns(eng, v["serie"], str(v["desde"]), str(v["hasta"]))
    c_v = eur_cash(eng, pd.DatetimeIndex(r_v.index))
    r_p = index_returns(eng, p["serie"], str(p["desde"]), str(p["hasta"]))
    c_p = pd.Series(0.0, index=r_p.index)

    disc = run_variants(r_d, c_d, cost)
    hold_d = arm_stats(r_d, c_d)
    chosen = max(disc, key=lambda k: disc[k][2].sharpe)
    val = run_variants(r_v, c_v, cost)
    hold_v = arm_stats(r_v, c_v)
    pub = run_variants(r_p, c_p, cost)
    hold_p = arm_stats(r_p, c_p)

    res_v, _o, st_v = val[chosen]
    ex_rule = (res_v - c_v).to_numpy(float)
    ex_hold = (r_v - c_v).to_numpy(float)
    pval = stationary_bootstrap_p(ex_rule, ex_hold, block=60.0, reps=10_000, seed=20261217)
    diffs = {k: (val[k][0] - r_v).to_numpy(float) for k in val}
    sr_var = float(np.var([x.mean() / x.std(ddof=1) for x in diffs.values() if x.std() > 0], ddof=1))
    dsr = deflated_sharpe(diffs[chosen], n_trials=len(PRE["variantes"]), sharpe_variance=sr_var)
    conds = {
        "Sharpe mayor con p < 0,05": st_v.sharpe > hold_v.sharpe and pval < 0.05,
        "Deflated Sharpe de la diferencia > 0,95": dsr > 0.95,
        "CAGR no peor en más de 0,5 puntos": st_v.cagr >= hold_v.cagr - 0.005,
    }
    adopted = all(conds.values())

    if not smoke:
        tr = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], eng, PRE["familia"],
                           f"as_of={datetime.now(UTC).isoformat()}")  # fmt: skip
        for name in PRE["variantes"]:
            for label, runs, hold, cash in (("descubrimiento", disc, hold_d, c_d),
                                            ("validacion", val, hold_v, c_v),
                                            ("publicacion", pub, hold_p, c_p)):  # fmt: skip
                res, _o, st = runs[name]
                tr.record_series(
                    configuracion=name, variante=None if label == "descubrimiento" else label,
                    params={**PRE["variantes"][name], "tramo": label,
                            "preregistro": "config/preregistro_4_9.yaml", "elegida": chosen},
                    metrics={"cagr": st.cagr, "sharpe": st.sharpe, "max_dd": st.max_dd,
                             "fuera": st.out_share, "disparos": st.triggers,
                             "cagr_mantener": hold.cagr, "sharpe_mantener": hold.sharpe,
                             "max_dd_mantener": hold.max_dd,
                             **({"p_bootstrap": pval, "dsr": dsr, "adoptada": float(adopted)}
                                if label == "validacion" and name == chosen else {})},
                    returns=res - cash,
                    notes="rentabilidad en exceso de la liquidez; sin IRPF (sesgo a favor de la regla)",
                )  # fmt: skip
    trials = count_trials(eng, PRE["familia"])

    def row(name: str, st: object) -> str:
        return (f"| {name} | {st.cagr:+.2%} | {st.vol:.1%} | {st.sharpe:.3f} | {st.max_dd:.1%} | "  # type: ignore[attr-defined]
                f"{st.out_share:.1%} | {st.triggers} |")  # type: ignore[attr-defined]

    head = "| Brazo | CAGR | Volatilidad | Sharpe | Caída máxima | Tiempo fuera | Disparos |\n|---|---|---|---|---|---|---|"
    L = [f"# Preregistro 4.9: vender tras una caída fuerte frente a mantener ({date.today()})", "",
         "Hipótesis del titular, preregistrada en `config/preregistro_4_9.yaml` (commit 75dfc8b) antes de medir. "
         "Una sola ejecución." + (" **PRUEBA DE HUMO: sin registrar.**" if smoke else ""), "",
         f"**Resultado: {'SE CUMPLE el criterio (solo se propone una prueba en paper)' if adopted else 'NO se cumple: H0 se mantiene, el sistema sigue igual'}.**", "",
         f"Variante elegida en el descubrimiento: **{chosen}**. Ensayos de la familia registrados: {trials}.", ""]
    for title, runs, hold, rr in ((f"Descubrimiento: {d['serie']} {r_d.index[0].date()} a {r_d.index[-1].date()}, liquidez 0 %", disc, hold_d, r_d),
                                  (f"Validación (decide): {v['serie']} {r_v.index[0].date()} a {r_v.index[-1].date()}, liquidez en euros", val, hold_v, r_v),
                                  (f"Publicación (no decide): {p['serie']} {r_p.index[0].date()} a {r_p.index[-1].date()}, liquidez 0 %", pub, hold_p, r_p)):  # fmt: skip
        L += [f"## {title}", "", head, row("mantener", hold)]
        L += [row(k, runs[k][2]) for k in runs] + [""]
    L += ["## Criterio (validación, variante elegida)", "",
          f"- Sharpe regla {st_v.sharpe:.3f} frente a mantener {hold_v.sharpe:.3f}; p bootstrap estacionario = {pval:.4f}",
          f"- Deflated Sharpe de la diferencia (4 ensayos) = {dsr:.3f}",
          f"- CAGR regla {st_v.cagr:+.2%} frente a mantener {hold_v.cagr:+.2%}", ""]
    L += [f"- {k}: {'sí' if ok else 'NO'}" for k, ok in conds.items()]
    L += ["", "## Límites de la prueba", "",
          "- Sin IRPF: vender realiza plusvalías; en una cuenta real la regla saldría peor que aquí.",
          "- Solo la parte de renta variable (≈ 30 % de la cartera); el efecto en la cartera es ≈ 0,3 veces el de la tabla.",
          "- Ejecución al cierre del día siguiente con 15 pb por lado; con datos diarios no se puede probar una reacción "
          "dentro de la sesión.",
          "- El descubrimiento usa índice de precio sin dividendos y liquidez 0 %; la publicación, liquidez 0 % (en contra "
          "de la regla). Solo decide la validación en euros."]
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
