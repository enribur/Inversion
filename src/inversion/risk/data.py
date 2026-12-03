"""Rentabilidades diarias totales en EUR de la cartera del modelo de riesgo (hito 1.5).

Rentabilidad del día t = (cierre_t + distribución con fecha ex en (t−1, t]) × splits / cierre_{t−1}
− 1, con los cierres de los días con barra válida. Calendario: el del instrumento de referencia
(Xetra); un día sin cierre en otro mercado da 0 y la variación se recoge el siguiente día con
cierre. El oro cambia de instrumento en la fecha del empalme (config/empalmes.yaml): antes 4GLD,
después 8PSG.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from inversion.backtest.market import Market

STALE_DAYS = 5  # cierres idénticos seguidos que se marcan como sospechosos
JUMP = 0.15  # |rentabilidad diaria| que se marca como salto anómalo


def total_returns(market: Market, iid: int, calendar: list[date]) -> pd.Series:
    """Rentabilidades totales del instrumento en las fechas de `calendar` (la primera, NaN)."""
    if market.info[iid].currency != "EUR":
        raise ValueError(f"instrumento {iid} no cotiza en EUR: añadir la conversión")
    out = np.full(len(calendar), np.nan)
    last_day: date | None = None
    last_close = np.nan
    for i, d in enumerate(calendar):
        bar = market.valid_bar(iid, d)
        if bar is None:
            out[i] = 0.0 if last_day is not None else np.nan
            continue
        if last_day is not None:
            ratio, amount, _, _ = market.events_between(iid, last_day, d)
            out[i] = (bar.close + amount) * ratio / last_close - 1.0
        last_day, last_close = d, bar.close
    return pd.Series(out, index=pd.to_datetime(calendar))


@dataclass(frozen=True)
class Quality:
    stale: dict[str, int]  # clase → días dentro de rachas de cierres idénticos (≥ STALE_DAYS)
    jumps: dict[str, list[str]]  # clase → fechas con |rentabilidad| > JUMP
    missing: dict[str, int]  # clase → días sin cierre propio (rentabilidad 0 por calendario)


def quality(returns: pd.DataFrame, own_bar: pd.DataFrame) -> Quality:
    stale, jumps, missing = {}, {}, {}
    for c in returns.columns:
        zero = (returns[c] == 0) & own_bar[c]
        runs = zero.groupby((~zero).cumsum()).transform("sum")
        stale[c] = int((runs >= STALE_DAYS).sum())
        jumps[c] = [str(d.date()) for d in returns.index[returns[c].abs() > JUMP]]
        missing[c] = int((~own_bar[c]).sum())
    return Quality(stale, jumps, missing)


def portfolio_returns(
    market: Market,
    ids: dict[str, int],
    switch: tuple[str, int, date] | None,
    calendar_iid: int,
    start: date,
    end: date,
) -> tuple[pd.DataFrame, Quality]:
    """(rentabilidades por clase, calidad). `switch` = (clase, instrumento nuevo, primer día con
    él): desde ese día la clase usa el instrumento nuevo (la rentabilidad del día del cambio ya es
    la del nuevo)."""
    cal = sorted(d for d in market.bars[calendar_iid] if start <= d <= end)
    cols, own = {}, {}
    for k, iid in ids.items():
        cols[k] = total_returns(market, iid, cal)
        own[k] = pd.Series([market.valid_bar(iid, d) is not None for d in cal],
                           index=pd.to_datetime(cal))  # fmt: skip
        if switch and switch[0] == k:
            new = total_returns(market, switch[1], cal)
            new_own = pd.Series([market.valid_bar(switch[1], d) is not None for d in cal],
                                index=pd.to_datetime(cal))  # fmt: skip
            after = cols[k].index >= pd.Timestamp(switch[2])
            cols[k] = cols[k].where(~after, new)
            own[k] = own[k].where(~after, new_own)
    df = pd.DataFrame(cols).dropna()
    own_df = pd.DataFrame(own).loc[df.index]
    return df, quality(df, own_df)
