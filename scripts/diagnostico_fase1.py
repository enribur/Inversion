"""Diagnósticos previos a la Fase 1 (familia `fase1_diagnostico`), solo sobre el 60/40 ya visto.

1. Caída máxima de la rentabilidad (TWR) frente a la caída del patrimonio en euros con 100 €
   iniciales y 250 €/mes, empezando en distintas fechas.
2. Deriva del peso de la renta variable con la política sin ventas (cada aportación al activo más
   alejado de su peso), objetivo 60/40, a 10 y 20 años.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pandas as pd
import sqlalchemy as sa

from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.reference import longrun
from inversion.reference.report import long_history_frame
from inversion.validation.tracking import MlflowTracker


def drawdowns(r: pd.Series, start: pd.Timestamp, months: int) -> tuple[float, float, float]:
    w = r[r.index >= start].iloc[:months]
    twr = (1 + w).cumprod()
    dd_twr = float((twr / twr.cummax() - 1).min())
    wealth, aport, ws, ap = 100.0, 100.0, [], []
    for x in w:
        wealth = wealth * (1 + x)
        ws.append(wealth)
        ap.append(aport)
        wealth += 250
        aport += 250
    s = pd.Series(ws)
    dd_eur = float((s / s.cummax() - 1).min())
    vs_aport = float(min(a / b - 1 for a, b in zip(ws, ap, strict=True)))
    return dd_twr, dd_eur, vs_aport


def drift(df: pd.DataFrame, start: pd.Timestamp, months: int) -> float:
    d = df[df.index >= start].iloc[:months]
    rv, bo = 60.0, 40.0
    peak = 0.6
    for i, (_, row) in enumerate(d.iterrows()):
        rv *= 1 + row["rv"]
        bo *= 1 + row["bonos"]
        if i >= 36:  # los primeros meses, con 100 € de partida, cada aportación desequilibra
            peak = max(peak, rv / (rv + bo))
        if rv / (rv + bo) < 0.6:
            rv += 250
        else:
            bo += 250
    return peak


def main() -> None:
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    as_of = datetime.now(UTC)
    df, _ = long_history_frame(engine, SqlPitReader(engine, metadata), as_of)
    r = longrun.run(df, "60_40").net_returns
    tracker = MlflowTracker(
        os.environ["MLFLOW_TRACKING_URI"], engine, "fase1_diagnostico",
        f"as_of={as_of.isoformat(timespec='seconds')}",
    )  # fmt: skip
    print("inicio | caída TWR | caída en euros | peor momento frente a lo aportado (10 años)")
    metrics: dict[str, float] = {}
    for s in ("1972-10-01", "1973-01-01", "1999-01-01", "2000-01-01", "2007-01-01", "2007-10-01"):
        a, b, c = drawdowns(r, pd.Timestamp(s), 120)
        print(f"{s[:7]} | {a:.1%} | {b:.1%} | {c:.1%}")
        metrics |= {f"dd_twr_{s[:7]}": a, f"dd_eur_{s[:7]}": b, f"vs_aport_{s[:7]}": c}
    full = drawdowns(r, r.index[0], len(r))
    print(f"historia completa {r.index[0]:%Y-%m} | {full[0]:.1%} | {full[1]:.1%} | {full[2]:.1%}")
    rv_df = df[["rv", "bonos"]].dropna()
    for months in (120, 240):
        peaks = [drift(rv_df, s, months) for s in rv_df.index[: len(rv_df) - months : 12]]
        m = max(peaks)
        print(f"deriva sin ventas a {months // 12} años: peso máximo de RV {m:.0%} (objetivo 60 %)")
        metrics[f"rv_max_{months // 12}a"] = m
    tracker.record_series(
        configuracion="diagnostico_60_40", variante=None,
        params={"estrategia": "60_40", "aportacion": 250, "inicial": 100},
        metrics=metrics, returns=r,
    )  # fmt: skip


if __name__ == "__main__":
    main()
