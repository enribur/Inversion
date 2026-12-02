"""Diagnósticos previos al preregistro del hito 1.3 (familia `fase1_diagnostico`).

1. Diferencia entre la caída diaria y la medida a fin de mes en muchas crisis, con índices diarios
   largos (S&P 500 desde 1928, DAX desde 1980, EuroStoxx 50 neto desde 1987), para carteras de
   w de renta variable y (1 − w) de un activo sin rentabilidad, reequilibradas cada día. No es una
   mezcla candidata: aísla la parte de la caída que se pierde al mirar solo a fin de mes.
2. Peso de la comisión mínima en la caída del TWR del 60/40 ya visto (100 € iniciales).

Escribe docs/calidad/<fecha>_diagnostico_margen.md.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import polars as pl
import sqlalchemy as sa

from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.simulation import run as R
from inversion.simulation.inputs import Expectations, latest_rates, load_history
from inversion.simulation.policy import max_drawdown
from inversion.validation.tracking import MlflowTracker

INDICES = ("SP500", "DAX", "EUROSTOXX50_NETO")
WEIGHTS = (0.25, 0.4, 0.6, 1.0)
WINDOW_YEARS = 10
EPISODE_MIN = 0.20  # episodios con caída diaria de la renta variable de al menos el 20 %


def load_index(reader: SqlPitReader, code: str, as_of: datetime) -> pd.Series:
    df = reader.read("index_level_daily", as_of, filters={"index_code": code}).sort("valid_from")
    s = pd.Series(
        df["level"].cast(pl.Float64).to_numpy(), index=pd.to_datetime(df["valid_from"].to_list())
    )
    return s[s > 0]


def mix_index(level: pd.Series, w: float) -> pd.Series:
    r = level.pct_change().fillna(0.0)
    out: pd.Series = (1 + w * r).cumprod()
    return out


def mdd(s: pd.Series) -> float:
    return float((s / s.cummax() - 1).min())


def month_end(s: pd.Series) -> pd.Series:
    out: pd.Series = s.resample("ME").last().dropna()
    return out


def episodes(level: pd.Series) -> list[tuple[Any, Any, Any]]:
    """(pico, mínimo, recuperación) de cada caída diaria ≥ EPISODE_MIN de la renta variable."""
    out, peak_val, peak_day, trough_val, trough_day = [], level.iloc[0], level.index[0], None, None
    for day, x in level.items():
        if x >= peak_val:
            if trough_val is not None and trough_val / peak_val - 1 <= -EPISODE_MIN:
                out.append((peak_day, trough_day, day))
            peak_val, peak_day, trough_val, trough_day = x, day, None, None
        elif trough_val is None or x < trough_val:
            trough_val, trough_day = x, day
    if trough_val is not None and trough_val / peak_val - 1 <= -EPISODE_MIN:
        out.append((peak_day, trough_day, level.index[-1]))
    return out


def window_gaps(level: pd.Series, w: float) -> pd.DataFrame:
    """Por ventana de 10 años que empieza cada enero: caída diaria, a fin de mes y su cociente."""
    idx = mix_index(level, w)
    years = pd.DatetimeIndex(idx.index).year
    rows = []
    for year in range(int(years[0]) + 1, int(years[-1]) - WINDOW_YEARS + 2):
        win = idx[(years >= year) & (years < year + WINDOW_YEARS)]
        d, m = mdd(win), mdd(month_end(win))
        rows.append({"inicio": year, "diaria": d, "mensual": m, "dif": m - d,
                     "cociente": d / m if m < 0 else np.nan})  # fmt: skip
    return pd.DataFrame(rows)


def pct(x: float, d: int = 1) -> str:
    return f"{x * 100:.{d}f} %".replace(".", ",")


def main() -> Path:
    require_clean_tree()
    as_of = datetime.now(UTC)
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    tracker = MlflowTracker(
        os.environ["MLFLOW_TRACKING_URI"], engine, "fase1_diagnostico",
        f"as_of={as_of.isoformat(timespec='seconds')}",
    )  # fmt: skip
    lines = [
        f"# Diagnóstico del margen diario-mensual (previo al hito 1.3) — {as_of.date()}",
        "",
        "Generado por `scripts/diagnostico_margen.py` (familia `fase1_diagnostico`). Carteras de "
        "w de renta variable y (1 − w) de un activo sin rentabilidad, reequilibradas cada día: "
        "aíslan la parte de la caída que se pierde al medir solo a fin de mes. No son mezclas "
        "candidatas.",
        "",
    ]
    # 1a. Episodios.
    lines += [
        "## 1. Crisis una a una (caída de la renta variable sola)",
        "",
        "| Índice | Pico | Mínimo | Caída diaria | Caída a fin de mes | Diferencia | Cociente |",
        "|---|---|---|---|---|---|---|",
    ]
    metrics: dict[str, float] = {}
    levels = {c: load_index(reader, c, as_of) for c in INDICES}
    for code, level in levels.items():
        for peak, trough, rec in episodes(level):
            seg = level[peak:rec]
            d, m = mdd(seg), mdd(pd.concat([seg.iloc[:1], month_end(seg)]))
            lines.append(f"| {code} | {peak:%Y-%m-%d} | {trough:%Y-%m-%d} | {pct(d)} | {pct(m)} | "
                         f"{pct(m - d)} | {d / m:.2f} |")  # fmt: skip
    # 1b. Ventanas de 10 años por peso.
    lines += [
        "",
        "## 2. Ventanas de 10 años (una por año de inicio)",
        "",
        "Diferencia = caída a fin de mes − caída diaria (pp). Cociente = diaria / mensual.",
        "",
        "| Índice | Renta variable | Ventanas | Dif. mediana | Dif. p75 | Dif. p90 | Dif. máx. "
        "| Cociente mediano | Cociente p75 | Cociente p90 | Cociente máx. |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for code, level in levels.items():
        for w in WEIGHTS:
            g = window_gaps(level, w)
            q = g["dif"].quantile([0.5, 0.75, 0.9]).to_numpy()
            k = g["cociente"].quantile([0.5, 0.75, 0.9]).to_numpy()
            lines.append(
                f"| {code} | {pct(w, 0)} | {len(g)} | {pct(q[0])} | {pct(q[1])} | {pct(q[2])} | "
                f"{pct(g['dif'].max())} | {k[0]:.2f} | {k[1]:.2f} | {k[2]:.2f} | "
                f"{g['cociente'].max():.2f} |"
            )
            tag = f"{code}_{int(w * 100)}"
            metrics |= {f"dif_p50_{tag}": q[0], f"dif_p90_{tag}": q[2],
                        f"cociente_p50_{tag}": k[0], f"cociente_p90_{tag}": k[2]}  # fmt: skip
    sp = levels["SP500"]
    tracker.record_series(
        configuracion="diagnostico_margen_diario_mensual", variante=None,
        params={"indices": INDICES, "pesos": WEIGHTS, "ventana_anos": WINDOW_YEARS},
        metrics=metrics, returns=sp.pct_change().dropna(),
    )  # fmt: skip

    # 2. Comisión mínima en el TWR del 60/40 (ya visto).
    history = load_history(engine, reader, as_of)
    estr, bond = latest_rates(reader, as_of)
    annual = Expectations(estr, bond, 0.035).annual(history.drag)
    mix = R.Mix("60_40", {"rv": 0.6, "bonos": 0.4})
    hs = {"rv": 4.5, "es": 12.0, "bonos": 12.0, "oro": 4.5}  # informe del simulador, último año
    lines += [
        "",
        "## 3. La comisión mínima en la caída del TWR (60/40, prima 3,5 %, bloques 12-24)",
        "",
        "| Variante | P(caída > 25 %) sin margen | Caída mediana |",
        "|---|---|---|",
    ]
    for label, kw, skip in (
        ("comisión mínima 3 €, desde el mes 1", {}, 0),
        ("comisión mínima 3 €, desde el mes 13", {}, 12),
        ("sin comisión mínima (0,05 %), desde el mes 1", {"commission_min": 0.0}, 0),
    ):
        spec = R.base_spec(mix, hs, as_of.year, caps=None, group_caps=(), **kw)
        sim = R.simulate_mix(history, annual, estr, mix, spec)
        dd = max_drawdown(sim.twr[:, skip:])
        p, med = float((dd < -0.25).mean()), float(np.median(dd))
        lines.append(f"| {label} | {pct(p)} | {pct(med)} |")
        tracker.record_series(
            configuracion="diagnostico_comision_twr_60_40", variante=label,
            params={"prima": 0.035, "bloque": "12-24", "desde_mes": skip + 1, **kw},
            metrics={"p_caida_sin_margen": p, "caida_mediana": med},
            returns=pd.Series(dtype=float),
        )  # fmt: skip
    out = REPO_ROOT / "docs" / "calidad" / f"{as_of.date()}_diagnostico_margen.md"
    out.write_text("\n".join(lines) + "\n\n## 4. Notas\n\n")
    print(out)
    return out


if __name__ == "__main__":
    main()
