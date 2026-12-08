"""Recorrido diario de cada clase dentro de cada mes histórico (docs/plan_hito_1_3.md §3).

Para cada mes y clase se guarda la FORMA del recorrido diario respecto al cierre del mes anterior:
`dev_d = ln(nivel_d / base) − frac_d · ln(nivel_fin / base)`, con `frac_d = d / n` (n = sesiones
del mes). Al simular un mes con rentabilidad r, el recorrido es `ln(1 + r) · frac_d + dev_d`: un
puente que conserva la forma histórica y termina exactamente en la rentabilidad simulada.

Fuentes (de la más fiel a la sustituta), solo con datos conocidos en `as_of`:
- renta variable global: EUNL; antes, 60 % S&P 500 (en EUR desde 1999) + 40 % Europa (EuroStoxx 50
  neto desde 1987, DAX desde 1980); antes de 1980, el S&P 500;
- España: IBEX 35; antes, la forma de la renta variable global (sus rentabilidades también lo son);
- bonos: SXRP; de 2004-09 a su llegada, el tipo a 5 años de la curva euro × duración; antes, lineal;
- oro: 4GLD; de 1999 a su llegada, el oro en USD pasado a EUR; antes, el fixing de Fráncfort (DEM).
Sin datos (o menos de 10 sesiones): forma lineal (dev = 0), declarado.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime

import numpy as np
import pandas as pd
import polars as pl

from inversion.backtest.market import Market
from inversion.pit.api import PitReader
from inversion.simulation.inputs import CLASSES

DAYS = 23  # máximo de sesiones en un mes
MIN_SESSIONS = 10
EQUITY_US_SHARE = 0.6
BOND_DURATION = 4.5  # duración modificada aproximada de los bonos euro 3-7 años
LINEAR = "lineal"


@dataclass(frozen=True)
class Shapes:
    dev: np.ndarray  # (T, DAYS, K) desviación logarítmica respecto a la recta del mes
    frac: np.ndarray  # (T, DAYS, K) fracción del mes transcurrida (1 tras la última sesión)
    source: np.ndarray  # (T, K) fuente usada (texto), para declararla en el informe

    @staticmethod
    def linear(months: int, k: int = len(CLASSES)) -> Shapes:
        frac = np.broadcast_to(np.linspace(1 / DAYS, 1.0, DAYS)[None, :, None], (months, DAYS, k))
        return Shapes(
            np.zeros((months, DAYS, k)), frac.copy(), np.full((months, k), LINEAR, dtype=object)
        )


Parts = list[tuple[float, pd.Series]]  # componentes ponderados de una fuente


def _month_rel(level: pd.Series, month: pd.Timestamp) -> pd.Series | None:
    """Niveles del mes relativos al último cierre anterior; None sin datos suficientes."""
    before = level[level.index < month]
    inside = level[(level.index >= month) & (level.index < month + pd.offsets.MonthBegin(1))]
    if before.empty or len(inside) < MIN_SESSIONS or (month - before.index[-1]).days > 7:
        return None
    out: pd.Series = inside / before.iloc[-1]
    return out


def month_shape(parts: Parts, month: pd.Timestamp) -> tuple[np.ndarray, np.ndarray] | None:
    """(dev, frac) de un mes. Con varios componentes, la cartera se reequilibra al inicio del mes
    (cada uno relativo a su propio cierre anterior) y se alinean en la unión de días."""
    rels = [(w, _month_rel(level, month)) for w, level in parts]
    if any(r is None for _, r in rels):
        return None
    frame = pd.concat([r for _, r in rels], axis=1).sort_index().ffill().fillna(1.0)
    combo = sum(w * frame.iloc[:, i].to_numpy() for i, (w, _) in enumerate(rels))
    logrel = np.log(np.asarray(combo, dtype=float))[:DAYS]
    n = len(logrel)
    frac = np.ones(DAYS)
    frac[:n] = np.arange(1, n + 1) / n
    dev = np.zeros(DAYS)
    dev[:n] = logrel - frac[:n] * logrel[-1]
    return dev, frac


def _series(df: pl.DataFrame, col: str) -> pd.Series:
    if df.is_empty():
        return pd.Series(dtype=float)
    df = df.sort("valid_from")
    s = pd.Series(
        df[col].cast(pl.Float64).to_numpy(), index=pd.to_datetime(df["valid_from"].to_list())
    )
    return s[s > 0] if col != "yield_pct" else s


def _index(reader: PitReader, code: str, as_of: datetime) -> pd.Series:
    return _series(reader.read("index_level_daily", as_of, filters={"index_code": code}), "level")


def _etf(market: Market, iid: int, as_of: datetime) -> pd.Series:
    """Cierres ajustados por splits (los anteriores a cada split se dividen por su ratio). Solo los
    splits dentro de la serie: uno posterior a su último día solo reescalaría todos los niveles
    por una constante, pero con información futura (auditoría 2026-12-08, D3)."""
    days = sorted(d for d in market.bars.get(iid, {}) if d < as_of.date())
    days = [d for d in days if market.valid_bar(iid, d) is not None]
    if not days:
        return pd.Series(dtype=float)
    closes = np.array([market.bars[iid][d].close for d in days])
    factor = np.ones(len(days))
    for split_day, ratio in market.splits.get(iid, {}).items():
        if split_day > days[-1]:
            continue
        factor[[d < split_day for d in days]] /= ratio
    return pd.Series(closes * factor, index=pd.to_datetime(days))


def daily_sources(
    reader: PitReader, as_of: datetime, market: Market, etf_ids: Mapping[str, int]
) -> dict[str, list[tuple[str, pd.Timestamp, Parts]]]:
    """Por clase, fuentes por orden de preferencia: (nombre, primer mes completo, niveles en EUR
    o en una divisa fija, que basta para la forma)."""
    eurusd = _series(reader.read("fx_rate_daily", as_of, filters={"pair": "EURUSD"}), "rate")
    sp = _index(reader, "SP500", as_of)
    sp_eur = pd.concat(
        [sp[sp.index < "1999-01-01"],
         (sp / eurusd.reindex(sp.index).ffill()).dropna()[lambda s: s.index >= "1999-01-01"]]
    )  # fmt: skip
    dax, stoxx = _index(reader, "DAX", as_of), _index(reader, "EUROSTOXX50_NETO", as_of)
    # Europa: DAX hasta que hay EuroStoxx 50 neto (sin empalmar niveles: la forma de cada mes
    # sale de un solo índice).
    eu = dax[dax.index < stoxx.index[0]] if not stoxx.empty else dax
    usd_gold = _index(reader, "ORO_USD", as_of)
    gold_eur = (usd_gold / eurusd.reindex(usd_gold.index).ffill()).dropna()
    curve = reader.read("yield_curve", as_of, filters={"curve_code": "EA_ALL", "tenor_months": 60})
    y = _series(curve, "yield_pct")
    bond_from_yield = np.exp(-BOND_DURATION * (y - y.iloc[0]) / 100) if not y.empty else y

    def etf(k: str) -> pd.Series:
        return _etf(market, etf_ids[k], as_of) if k in etf_ids else pd.Series(dtype=float)

    def first_full(s: pd.Series) -> pd.Timestamp:
        if s.empty:
            return pd.Timestamp.max
        return pd.Timestamp(s.index[0] + pd.offsets.MonthBegin(1)).normalize()

    us, rest = EQUITY_US_SHARE, 1 - EQUITY_US_SHARE
    sources: dict[str, list[tuple[str, Parts]]] = {
        "rv": [("EUNL", [(1.0, etf("rv"))]),
               ("60 % S&P 500 + 40 % EuroStoxx 50", [(us, sp_eur), (rest, stoxx)]),
               ("60 % S&P 500 + 40 % DAX", [(us, sp_eur), (rest, eu)]),
               ("S&P 500", [(1.0, sp_eur)])],
        "es": [("IBEX 35", [(1.0, _index(reader, "IBEX35", as_of))])],
        "bonos": [("SXRP", [(1.0, etf("bonos"))]),
                  ("curva euro 5 años", [(1.0, bond_from_yield)])],
        "oro": [("4GLD", [(1.0, etf("oro"))]), ("oro USD en EUR", [(1.0, gold_eur)]),
                ("fixing Fráncfort DEM", [(1.0, _index(reader, "ORO_FRANKFURT_DEM", as_of))])],
    }  # fmt: skip
    return {
        k: [(n, max(first_full(s) for _, s in parts), parts) for n, parts in v]
        for k, v in sources.items()
    }


def build_shapes(
    months: pd.DatetimeIndex,
    sources: Mapping[str, list[tuple[str, pd.Timestamp, Parts]]],
) -> Shapes:
    """Formas de cada mes y clase con la fuente preferida disponible ese mes."""
    out = Shapes.linear(len(months))
    dev, frac, src = out.dev.copy(), out.frac.copy(), out.source.copy()
    for j, k in enumerate(CLASSES):
        for t, month in enumerate(months):
            for name, start, parts in sources.get(k, []):
                if month < start:
                    continue
                got = month_shape(parts, month)
                if got is not None:
                    dev[t, :, j], frac[t, :, j] = got
                    src[t, j] = name
                    break
    # España sin dato propio: la forma de la renta variable global (como sus rentabilidades).
    es, rv = CLASSES.index("es"), CLASSES.index("rv")
    missing = src[:, es] == LINEAR
    dev[missing, :, es], frac[missing, :, es] = dev[missing, :, rv], frac[missing, :, rv]
    src[missing, es] = [f"como RV: {x}" for x in src[missing, rv]]
    return Shapes(dev, frac, src)


def coverage(shapes: Shapes, months: pd.DatetimeIndex) -> pd.DataFrame:
    """Meses por clase y fuente (para el informe)."""
    rows = []
    for j, k in enumerate(CLASSES):
        vals, counts = np.unique(shapes.source[:, j], return_counts=True)
        for v, c in zip(vals, counts, strict=True):
            sel = shapes.source[:, j] == v
            rows.append({"clase": k, "fuente": str(v), "meses": int(c),
                         "desde": months[sel].min(), "hasta": months[sel].max()})  # fmt: skip
    return pd.DataFrame(rows)


def first_month(day: date) -> pd.Timestamp:
    return pd.Timestamp(day.year, day.month, 1)
