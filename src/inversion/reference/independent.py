"""Cálculo diario independiente del motor (docs/plan_hito_0_8.md §3.1), reescrito tras la
auditoría del 2026-12-02.

Independencia: no importa `rules.py`, `Market`, la vista PIT ni el motor. Lee los cierres con su
propia consulta SQL (última versión, sin cuarentena ni sesiones bloqueadas) y aplica las reglas
desde el texto del plan, con pandas:

- Decisión el primer día de negociación del mes (del año, en la cartera permanente) con los
  cierres hasta ese día; ejecución al cierre de la siguiente sesión con precio válido de cada
  clase (la orden caduca a las 5 sesiones sin precio, como en el plan del motor).
- Paridad de riesgo: pesos ∝ 1/√Σr² de las rentabilidades logarítmicas del último año natural
  (cierre de referencia: el último en o antes de día − 365, como mucho 60 días antes; al menos 20
  rentabilidades). Si falta una clase, todo en liquidez.
- Tendencia: cada clase 1/3 si su rentabilidad del último año natural supera a la liquidez
  (media del tipo a un día publicado antes del día de decisión, × 365/365).
- Ventas antes que compras, y las compras limitadas a la liquidez disponible (sin
  apalancamiento).
- La liquidez rinde el tipo a un día de la sesión anterior, sin negativos.

Sin costes ni impuestos. Mide el motor y las reglas, no los datos.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import sqlalchemy as sa

CLASSES = ("rv", "bonos", "oro")
FIXED = {
    "60_40": {"rv": 0.6, "bonos": 0.4},
    "cartera_permanente": {"rv": 0.25, "bonos": 0.25, "oro": 0.25},
}
ANNUAL = {"cartera_permanente"}
YEAR = timedelta(days=365)
MAX_BASE_GAP = timedelta(days=60)
MIN_OBS = 20
EXPIRY_SESSIONS = 5
# Operación material para comparar fechas de ejecución: > 0,5 % del patrimonio. Fijado tras ver
# los datos (auditoría 2026-12-02): el motor invierte restos de liquidez de pocos euros.
MATERIAL = 0.005


def load_closes(
    conn: sa.Connection, ids: dict[str, int], start: date, end: date
) -> tuple[pd.DataFrame, pd.Series]:
    """Cierres válidos (columnas = clases, NaN = sin precio válido) y tipo a un día (%)."""
    cols = {}
    for k, iid in ids.items():
        rows = conn.execute(
            sa.text(
                """SELECT DISTINCT ON (valid_from) valid_from, close, quality_flag
                   FROM price_daily WHERE instrument_id = :i AND valid_from BETWEEN :a AND :b
                   ORDER BY valid_from, known_at DESC"""
            ),
            {"i": iid, "a": start, "b": end},
        ).all()
        blocked = {
            r[0]
            for r in conn.execute(
                sa.text(
                    "SELECT valid_from FROM quality_issue WHERE table_name = 'price_daily'"
                    " AND severity = 'bloqueo' AND entity = :e"
                ),
                {"e": str(iid)},
            ).all()
        }
        cols[k] = pd.Series(
            {d: float(c) for d, c, f in rows if f != "cuarentena" and d not in blocked},
            dtype=float,
        )
    closes = pd.DataFrame(cols).sort_index()
    rates = conn.execute(
        sa.text(
            """SELECT DISTINCT ON (valid_from) valid_from, rate_pct FROM risk_free_rate
               WHERE rate_code IN ('ESTR', 'EONIA')
               ORDER BY valid_from, (rate_code = 'ESTR') DESC, known_at DESC"""
        )
    ).all()
    return closes, pd.Series({d: float(r) for d, r in rates}, dtype=float).sort_index()


def _window(s: pd.Series, day: date) -> pd.Series:
    s = s.dropna()
    s = s[s.index <= day]
    start = day - YEAR
    base = s[s.index <= start]
    if base.empty or start - base.index[-1] > MAX_BASE_GAP:
        return s.iloc[0:0]
    out: pd.Series = pd.concat([base.iloc[-1:], s[s.index > start]])
    return out


def weights(name: str, closes: pd.DataFrame, rates: pd.Series, day: date) -> dict[str, float]:
    if name in FIXED:
        return dict(FIXED[name])
    if name == "paridad_de_riesgo":
        inv = {}
        for k in CLASSES:
            r = np.diff(np.log(_window(closes[k], day).to_numpy()))
            ss = float(np.sum(r * r))
            if len(r) < MIN_OBS or ss <= 0:
                return {}
            inv[k] = 1 / math.sqrt(ss)
        return {k: v / sum(inv.values()) for k, v in inv.items()}
    if name == "tendencia":
        past = rates[(rates.index >= day - YEAR) & (rates.index < day)]
        if len(past) < 365 // 2:
            return {}
        cash = past.mean() / 100
        out = {}
        for k in CLASSES:
            w = _window(closes[k], day)
            if len(w) >= 2 and w.iloc[-1] / w.iloc[0] - 1 > cash:
                out[k] = 1 / 3
        return out
    raise KeyError(name)


def run(
    closes: pd.DataFrame,
    rates: pd.Series,
    name: str,
    start: date,
    end: date,
    capital: float,
    delay: int = 1,
    lookahead: int = 0,
) -> tuple[pd.Series, dict[date, dict[str, float]], dict[date, date]]:
    """Patrimonio diario, pesos decididos y primera ejecución, por fecha de decisión.

    `delay` (sesiones entre decisión y ejecución) y `lookahead` (sesiones de datos futuros al
    decidir) solo existen para los tests de errores sembrados.
    """
    all_days: list[date] = list(closes.index)
    pos = {d: i for i, d in enumerate(all_days)}
    sessions = [d for d in all_days if start <= d <= end]
    vals = closes[list(CLASSES)].to_numpy(dtype=float)
    col = {k: j for j, k in enumerate(CLASSES)}
    cash, qty = capital, dict.fromkeys(CLASSES, 0.0)
    pending: dict[str, tuple[float, int, int]] = {}  # clase → (peso, sesiones esperando, retraso)
    last: dict[str, float] = {}
    nav_out: dict[date, float] = {}
    decided: dict[date, dict[str, float]] = {}
    executed: dict[date, date] = {}
    current: date | None = None
    prev: date | None = None
    rate_idx = rates.index
    for d in sessions:
        row = vals[pos[d]]
        for k in CLASSES:
            if not math.isnan(row[col[k]]):
                last[k] = float(row[col[k]])
        if prev is not None and cash > 0:
            known = rates[rate_idx <= prev]
            if not known.empty:
                cash += cash * max(float(known.iloc[-1]), 0.0) / 100 * (d - prev).days / 365
        nav = cash + sum(q * last.get(k, 0.0) for k, q in qty.items())
        ready = []
        for k in list(pending):
            w, waited, wait = pending[k]
            if wait > 0:
                pending[k] = (w, waited, wait - 1)
                continue
            if math.isnan(row[col[k]]):
                if waited + 1 >= EXPIRY_SESSIONS:
                    del pending[k]
                else:
                    pending[k] = (w, waited + 1, 0)
                continue
            ready.append((w * nav / last[k] - qty[k], k))
            del pending[k]
        # Ventas primero; las compras no usan más liquidez de la que hay (sin apalancamiento).
        for delta, k in sorted(ready):
            if delta > 0:
                delta = min(delta, max(cash, 0.0) / last[k])
            if current is not None and abs(delta) * last[k] > MATERIAL * nav:
                executed.setdefault(current, d)  # operaciones materiales, no restos de liquidez
            cash -= delta * last[k]
            qty[k] += delta
        nav_out[d] = cash + sum(q * last.get(k, 0.0) for k, q in qty.items())
        new_period = prev is None or (
            d.year != prev.year if name in ANNUAL else d.month != prev.month
        )
        if new_period:
            seen = all_days[min(pos[d] + lookahead, len(all_days) - 1)]
            new_w = weights(name, closes, rates, seen)
            decided[d] = new_w
            current = d
            pending = {k: (new_w.get(k, 0.0), 0, delay - 1) for k in CLASSES}
        prev = d
    return pd.Series(nav_out), decided, executed


def yearly_returns(nav: pd.Series) -> pd.Series:
    idx = pd.DatetimeIndex(nav.index)
    end = nav.groupby(idx.year).last()
    start = pd.concat([pd.Series({end.index[0]: float(nav.iloc[0])}), end.shift(1).dropna()])
    return end / start.reindex(end.index) - 1


def compare(
    engine_nav: pd.Series,
    engine_weights: dict[date, dict[str, float]],
    ind_nav: pd.Series,
    ind_weights: dict[date, dict[str, float]],
    engine_exec: dict[date, date] | None = None,
    ind_exec: dict[date, date] | None = None,
) -> tuple[float, int, int]:
    """(máxima diferencia anual en pp, decisiones con pesos o fecha de ejecución distintos,
    decisiones comparadas)."""
    ya, yb = yearly_returns(engine_nav), yearly_returns(ind_nav)
    common = ya.index.intersection(yb.index)
    max_pp = float((ya[common] - yb[common]).abs().max() * 100)
    keys = sorted(set(engine_weights) & set(ind_weights))
    differ = sum(
        1
        for d in keys
        if any(
            abs(engine_weights[d].get(k, 0.0) - ind_weights[d].get(k, 0.0)) > 1e-9 for k in CLASSES
        )
    )
    if engine_exec is not None and ind_exec is not None:
        differ += sum(
            1
            for d in keys
            if engine_exec.get(d) != ind_exec.get(d)  # también si solo opera uno
        )
    return max_pp, differ, len(keys)
