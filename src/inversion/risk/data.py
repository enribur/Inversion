"""Rentabilidades diarias totales en EUR de la cartera del modelo de riesgo (hito 1.5).

Rentabilidad del día t = (cierre_t + distribución con fecha ex en (t−1, t]) × splits / cierre_{t−1}
− 1, con los cierres de los días con barra válida. Calendario: el del instrumento de referencia
(Xetra); un día sin cierre en otro mercado da 0 y la variación se recoge el siguiente día con
cierre. El oro cambia de instrumento en la fecha del empalme (config/empalmes.yaml): antes 4GLD,
después 8PSG.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

import numpy as np
import pandas as pd

from inversion.backtest.market import Bar, Market

STALE_DAYS = 5  # cierres idénticos seguidos que se marcan como sospechosos
JUMP = 0.15  # |rentabilidad diaria| que se marca como salto anómalo


def usable_bar(market: Market, iid: int, day: date, quarantine: bool) -> Bar | None:
    """Barra válida del día. Con `quarantine`, también las filas en cuarentena por falta de
    negociación (volumen 0, relleno del proveedor): solo para la sensibilidad declarada."""
    bar = market.valid_bar(iid, day)
    if bar is None and quarantine:
        row = market.bars.get(iid, {}).get(day)
        if row is not None and row.volume == 0:
            return row
    return bar


def total_returns(
    market: Market, iid: int, calendar: list[date], quarantine: bool = False
) -> pd.Series:
    """Rentabilidades totales del instrumento en las fechas de `calendar` (la primera, NaN)."""
    if market.info[iid].currency != "EUR":
        raise ValueError(f"instrumento {iid} no cotiza en EUR: añadir la conversión")
    out = np.full(len(calendar), np.nan)
    last_day: date | None = None
    last_close = np.nan
    for i, d in enumerate(calendar):
        bar = usable_bar(market, iid, d, quarantine)
        if bar is None:
            out[i] = 0.0 if last_day is not None else np.nan
            continue
        if last_day is not None:
            ratio, amount, ccy, _ = market.events_between(iid, last_day, d)
            if amount and ccy != "EUR":
                raise ValueError(f"distribución en {ccy} del instrumento {iid}: añadir conversión")
            out[i] = (bar.close + amount) * ratio / last_close - 1.0
        last_day, last_close = d, bar.close
    return pd.Series(out, index=pd.to_datetime(calendar))


@dataclass(frozen=True)
class Quality:
    stale: dict[str, int]  # clase → días dentro de rachas de cierres idénticos (≥ STALE_DAYS)
    jumps: dict[str, list[str]]  # clase → fechas con |rentabilidad| > JUMP
    missing: dict[str, int]  # clase → días sin cierre usable (rentabilidad 0 por calendario)
    quarantine: dict[str, int]  # de ellos, días con fila en cuarentena (volumen 0)
    own: pd.DataFrame | None = None  # (día, clase) cierre usable ese día


def quality(returns: pd.DataFrame, own_bar: pd.DataFrame, has_row: pd.DataFrame) -> Quality:
    stale, jumps, missing, quarantine = {}, {}, {}, {}
    for c in returns.columns:
        zero = (returns[c] == 0) & own_bar[c]
        runs = zero.groupby((~zero).cumsum()).transform("sum")
        stale[c] = int((runs >= STALE_DAYS).sum())
        jumps[c] = [str(d.date()) for d in returns.index[returns[c].abs() > JUMP]]
        missing[c] = int((~own_bar[c]).sum())
        quarantine[c] = int((~own_bar[c] & has_row[c]).sum())
    return Quality(stale, jumps, missing, quarantine)


def portfolio_returns(
    market: Market,
    ids: dict[str, int],
    switch: tuple[str, int, date] | None,
    calendar_iid: int,
    start: date,
    end: date,
    quarantine: bool = False,
) -> tuple[pd.DataFrame, Quality]:
    """(rentabilidades por clase, calidad). `switch` = (clase, instrumento nuevo, primer día con
    él): desde ese día la clase usa el instrumento nuevo (la rentabilidad del día del cambio ya es
    la del nuevo)."""
    cal = sorted(d for d in market.bars[calendar_iid] if start <= d <= end)
    idx = pd.to_datetime(cal)

    def flags(iid: int) -> tuple[pd.Series, pd.Series]:
        own = [usable_bar(market, iid, d, quarantine) is not None for d in cal]
        row = [d in market.bars.get(iid, {}) for d in cal]
        return pd.Series(own, index=idx), pd.Series(row, index=idx)

    cols, own, rows = {}, {}, {}
    for k, iid in ids.items():
        cols[k] = total_returns(market, iid, cal, quarantine)
        own[k], rows[k] = flags(iid)
        if switch and switch[0] == k:
            new = total_returns(market, switch[1], cal, quarantine)
            new_own, new_row = flags(switch[1])
            after = cols[k].index >= pd.Timestamp(switch[2])
            cols[k] = cols[k].where(~after, new)
            own[k] = own[k].where(~after, new_own)
            rows[k] = rows[k].where(~after, new_row)
    df = pd.DataFrame(cols).dropna()
    own_df = pd.DataFrame(own).loc[df.index].astype(bool)
    q = quality(df, own_df, pd.DataFrame(rows).loc[df.index].astype(bool))
    return df, replace(q, own=own_df)
