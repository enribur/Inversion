"""Datos de entrada del simulador (docs/plan_hito_1_2.md §1).

- Rentabilidades mensuales en EUR de las clases empalmadas, netas del lastre del ETF. España desde
  1991-10; antes, su hueco se rellena con la renta variable global (declarado).
- Tipo de la liquidez (€STR y sus predecesores) por mes, anual.
- Rentabilidades esperadas declaradas (ESTIMACIÓN): leídas de la base tal como se conocían en
  `as_of`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd
import polars as pl
import sqlalchemy as sa

from inversion.pit.api import PitReader
from inversion.splice.build import build_class, load_splice_config
from inversion.splice.report import blocked_sessions, instrument_ids
from inversion.splice.sources import eur_cash_monthly

CLASSES = ("rv", "es", "bonos", "oro", "mon")
SPLICE = {
    "rv": "renta_variable_global",
    "es": "renta_variable_espana",
    "bonos": "bonos_gobierno_3_7",
    "oro": "oro",
}
REFERENCE_SPREAD = 0.001  # liquidez de referencia = €STR − 0,1 pp (fondo monetario)
# Clase monetaria (hito 1.4): ETF del €STR (XEON, TER 0,10 %, índice €STR + 8,5 pb;
# docs/fuentes/instrumentos_1_4.md). Rentabilidad = tipo de la liquidez − 0,10 %: se ignoran los
# +8,5 pb del índice (prudente). Sin volatilidad propia ni recorrido diario (forma lineal).
MONEY = "mon"
MONEY_DRAG = 0.001


@dataclass(frozen=True)
class History:
    returns: pd.DataFrame  # meses × CLASSES, rentabilidad mensual en EUR, sin huecos
    cash_rate: pd.Series  # tipo anual de la liquidez por mes
    spain_filled: int  # meses de España rellenados con la renta variable global
    drag: dict[str, float]  # lastre anual de cada clase (TER + diferencias), de empalmes.yaml


def load_history(engine: sa.Engine, reader: PitReader, as_of: datetime) -> History:
    cfg = load_splice_config()
    symbols = [cfg.classes[n].instrument for n in SPLICE.values() if cfg.classes[n].instrument]
    with engine.connect() as conn:
        ids = instrument_ids(conn, [s for s in symbols if s])
        blocked = blocked_sessions(conn, list(ids.values()))
    cols = {}
    for key, name in SPLICE.items():
        sp = build_class(reader, as_of, name, cfg.classes[name], ids, blocked).spliced
        cols[key] = pd.Series(
            sp["ret"].to_numpy(), index=pd.to_datetime(sp["month"].to_list()), name=key
        )
    df = pd.DataFrame(cols).sort_index().dropna(subset=["rv", "bonos", "oro"])
    filled = int(df["es"].isna().sum())  # meses del periodo común sin dato de España
    df["es"] = df["es"].fillna(df["rv"])
    df = df.dropna()
    cash = eur_cash_monthly(reader, as_of)
    rate = pd.Series(
        (cash["ret"] * 12).to_numpy(), index=pd.to_datetime(cash["month"].to_list())
    ).reindex(df.index)
    if rate.isna().any():
        raise ValueError("faltan meses de liquidez en el periodo de las clases")
    drag = {k: cfg.classes[n].annual_drag for k, n in SPLICE.items()}
    df[MONEY] = rate / 12 - MONEY_DRAG / 12
    drag[MONEY] = MONEY_DRAG
    return History(df[list(CLASSES)], rate, filled, drag)


@dataclass(frozen=True)
class Expectations:
    """Rentabilidades compuestas anuales declaradas (ESTIMACIÓN, docs/plan_fase1.md §2.6)."""

    estr: float  # último €STR conocido en `as_of` (anual)
    bond_yield: float  # tipo a 5 años de la curva euro conocido en `as_of` (anual)
    premium: float  # prima de la renta variable sobre la liquidez de referencia

    def annual(self, drag: dict[str, float]) -> np.ndarray:
        ref = self.estr - REFERENCE_SPREAD
        gross = {"rv": ref + self.premium, "es": ref + self.premium, "bonos": self.bond_yield,
                 "oro": ref, MONEY: self.estr}  # fmt: skip
        return np.array([gross[k] - drag[k] for k in CLASSES])


def latest_rates(reader: PitReader, as_of: datetime) -> tuple[float, float]:
    """(€STR, tipo a 5 años de EA_ALL) más recientes conocidos en `as_of`, en tanto por uno."""
    estr = reader.read("risk_free_rate", as_of, filters={"rate_code": "ESTR"})
    curve = reader.read("yield_curve", as_of, filters={"curve_code": "EA_ALL", "tenor_months": 60})
    if estr.is_empty() or curve.is_empty():
        raise ValueError("sin €STR o sin curva a 5 años en la fecha del cálculo: me abstengo")
    e = estr.sort("valid_from").select(pl.col("rate_pct").last()).item()
    y = curve.sort("valid_from").select(pl.col("yield_pct").last()).item()
    return float(e) / 100, float(y) / 100
