"""Historia larga mensual, solo cálculo vectorizado (docs/plan_hito_0_8.md §2).

Convención: los pesos de un mes se deciden con las rentabilidades hasta el mes anterior y se aplican
a las del mes (decisión al cierre de mes, sin datos posteriores). Entre rebalanceos, los pesos
derivan con los precios. Rentabilidades de las clases ya netas del lastre de `config/empalmes.yaml`
(TER). Costes de negociación (hito 0.9): `COST_BP` por unidad negociada en cada clase, con las
tarifas de hoy aplicadas a todo el histórico (supuesto declarado: entre 1972 y 2000 negociar costaba
más; la historia larga mide el riesgo del inversor de hoy). Sin impuestos (la escala del IRPF
anterior a 2015 sería un supuesto).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from inversion.reference import rules

COLUMNS = ("rv", "bonos", "oro", "cash")
# Coste por unidad negociada (pb), fijo y declarado (docs/plan_hito_0_9.md §6). La liquidez no paga.
COST_BP = {"rv": 10.0, "bonos": 10.0, "oro": 20.0}
# (rentabilidades, índice del mes) → pesos; None = sin datos suficientes; {} = todo en liquidez
WeightFn = Callable[[pd.DataFrame, int], dict[str, float] | None]


@dataclass(frozen=True)
class MonthlyRun:
    name: str
    returns: pd.Series  # rentabilidad mensual de la cartera, bruta de costes de negociación
    weights: pd.DataFrame  # pesos al inicio de cada mes (tras rebalancear o derivar)
    turnover: float  # rotación anual media (Σ|Δpeso| / 2, liquidez incluida, sin la compra inicial)
    net_returns: pd.Series  # neta de costes de negociación (COST_BP), compra inicial incluida


def _fixed(weights: dict[str, float]) -> WeightFn:
    return lambda df, i: dict(weights)


def _risk_parity(df: pd.DataFrame, i: int) -> dict[str, float] | None:
    past = df.iloc[max(0, i - rules.RP_MONTHS) : i]
    if len(past) < rules.RP_MONTHS or past[list(rules.RISKY)].isna().any().any():
        return None
    rets = {k: [math.log1p(x) for x in past[k]] for k in rules.RISKY}
    return rules.inverse_volatility(rets, rules.RP_MONTHS) or None


def _trend(df: pd.DataFrame, i: int) -> dict[str, float] | None:
    past = df.iloc[max(0, i - rules.TREND_MONTHS) : i]
    if len(past) < rules.TREND_MONTHS or past[[*rules.RISKY, "cash"]].isna().any().any():
        return None
    growth = (1 + past).prod() - 1
    return rules.trend({k: float(growth[k]) for k in rules.RISKY}, float(growth["cash"]))


def _equal(df: pd.DataFrame, i: int) -> dict[str, float]:
    del df, i
    return {k: 1 / 3 for k in rules.RISKY}


STRATEGIES: dict[str, tuple[WeightFn, tuple[str, ...], bool]] = {
    # nombre: (pesos, columnas necesarias, rebalanceo solo en enero)
    "60_40": (_fixed(rules.SIXTY_FORTY), ("rv", "bonos"), False),
    "cartera_permanente": (_fixed(rules.PERMANENT), ("rv", "bonos", "oro", "cash"), True),
    "paridad_de_riesgo": (_risk_parity, rules.RISKY, False),
    "tendencia": (_trend, (*rules.RISKY, "cash"), False),
    # comparaciones (no son estrategias preregistradas)
    "solo_rv": (_fixed({"rv": 1.0}), ("rv",), False),
    "pesos_iguales": (_equal, rules.RISKY, False),
}


def run(df: pd.DataFrame, name: str) -> MonthlyRun:
    """`df`: rentabilidades mensuales con índice de meses y columnas `COLUMNS`."""
    fn, needed, annual = STRATEGIES[name]
    needed_cash = "cash" in needed or name in ("tendencia",)
    complete = df[list(needed)].notna().all(axis=1)
    df = df.loc[: complete[complete].index.max()]  # hasta el último mes con todos los datos
    rets, rows, turnover, start = [], [], 0.0, None
    net: list[tuple[pd.Timestamp, float]] = []
    current: dict[str, float] = {}
    for i, month in enumerate(df.index):
        row = df.iloc[i]
        if row[list(needed)].isna().any():
            if start is None:
                continue
            raise ValueError(f"{name}: hueco en {month} dentro del periodo")
        rebalance = start is None or not annual or month.month == 1
        if rebalance:
            decided = fn(df, i)
            if decided is None:
                if start is None:
                    continue  # todavía sin historia suficiente
                raise ValueError(f"{name}: sin datos para decidir en {month}")
            target = decided
            cost = sum(
                abs(target.get(k, 0) - current.get(k, 0)) * COST_BP[k] / 10_000 for k in rules.RISKY
            )
            if start is not None:  # la compra inicial no es rotación (auditoría 2026-12-02)
                legs = [abs(target.get(k, 0) - current.get(k, 0)) for k in rules.RISKY]
                cash_leg = abs(sum(current.values()) - sum(target.values()))  # pata de liquidez
                turnover += (sum(legs) + cash_leg) / 2
            current = target
            start = start or month
        else:
            cost = 0.0
        cash_w = 1 - sum(current.values())
        cash_r = float(row["cash"]) if not math.isnan(row["cash"]) else 0.0
        if cash_w > 1e-12 and math.isnan(row["cash"]) and needed_cash:
            raise ValueError(f"{name}: sin liquidez en {month}")
        r = sum(w * float(row[k]) for k, w in current.items()) + cash_w * cash_r
        rets.append((month, r))
        net.append((month, (1 + r) * (1 - cost) - 1))
        rows.append({"month": month, **{k: current.get(k, 0.0) for k in rules.RISKY}})
        current = {k: w * (1 + float(row[k])) / (1 + r) for k, w in current.items()}
    s = pd.Series(dict(rets), name=name)
    years = len(s) / 12
    return MonthlyRun(
        name,
        s,
        pd.DataFrame(rows).set_index("month"),
        turnover / years,
        pd.Series(dict(net), name=name),
    )


@dataclass(frozen=True)
class Summary:
    start: str
    end: str
    cagr: float
    vol: float
    max_dd: float
    sharpe: float
    worst_year: tuple[int, float]


def _growth(r: pd.Series) -> float:
    return float(np.prod(1 + r.to_numpy(dtype=float)))


def max_drawdown(r: pd.Series) -> float:
    nav = (1 + r).cumprod()
    return float((nav / nav.cummax() - 1).min())


def summary(r: pd.Series, cash: pd.Series) -> Summary:
    years = len(r) / 12
    cagr = _growth(r) ** (1 / years) - 1
    vol = float(r.std(ddof=0) * math.sqrt(12))
    excess = r - cash.reindex(r.index).fillna(0.0)
    sharpe = float(excess.mean() / excess.std(ddof=0) * math.sqrt(12)) if excess.std() > 0 else 0.0
    yearly = (1 + r).groupby(pd.DatetimeIndex(r.index).year).prod() - 1
    full = yearly[r.groupby(pd.DatetimeIndex(r.index).year).size() == 12]
    worst = (int(str(full.idxmin())), float(full.min())) if not full.empty else (0, 0.0)
    return Summary(
        r.index[0].strftime("%Y-%m"),
        r.index[-1].strftime("%Y-%m"),
        cagr,
        vol,
        max_drawdown(r),
        sharpe,
        worst,
    )


def window(r: pd.Series, start: str, end: str) -> pd.Series:
    return r[(r.index >= pd.Timestamp(start)) & (r.index <= pd.Timestamp(end))]


def year_return(r: pd.Series, year: int) -> float:
    y = r[pd.DatetimeIndex(r.index).year == year]
    return _growth(y) - 1


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def behaviour_checks(runs: dict[str, MonthlyRun], df: pd.DataFrame) -> list[Check]:
    """Comprobaciones preregistradas (plan §5): medibles y con las mismas series."""
    out = []
    sf, rv = runs["60_40"].returns, runs["solo_rv"].returns
    for a, b in (("2000-01", "2003-12"), ("2007-01", "2009-12")):
        dd_sf, dd_rv = max_drawdown(window(sf, a, b)), max_drawdown(window(rv, a, b))
        out.append(
            Check(
                f"60/40: caída máxima {a[:4]}-{b[:4]} menor que solo renta variable",
                dd_sf > dd_rv,
                f"{dd_sf:.1%} frente a {dd_rv:.1%}",
            )
        )
    r_rv, r_b = year_return(df["rv"].dropna(), 2022), year_return(df["bonos"].dropna(), 2022)
    out.append(
        Check(
            "60/40: en 2022 pierden las dos patas",
            r_rv < 0 and r_b < 0,
            f"renta variable {r_rv:.1%}, bonos {r_b:.1%}",
        )
    )
    pp = runs["cartera_permanente"].returns
    sf_c = sf.reindex(pp.index)
    vol_pp, vol_sf = pp.std(ddof=0), sf_c.std(ddof=0)
    dd_pp, dd_sf = max_drawdown(pp), max_drawdown(sf_c)
    out.append(
        Check(
            "Cartera permanente: volatilidad menor que el 60/40 (periodo común)",
            vol_pp < vol_sf,
            f"{vol_pp * math.sqrt(12):.1%} frente a {vol_sf * math.sqrt(12):.1%}",
        )
    )
    out.append(
        Check(
            "Cartera permanente: caída máxima menor que el 60/40 (periodo común)",
            dd_pp > dd_sf,
            f"{dd_pp:.1%} frente a {dd_sf:.1%}",
        )
    )
    w = runs["paridad_de_riesgo"].weights
    out.append(
        Check(
            "Paridad de riesgo: peso medio de bonos mayor que el de renta variable",
            w["bonos"].mean() > w["rv"].mean(),
            f"bonos {w['bonos'].mean():.0%}, renta variable {w['rv'].mean():.0%}",
        )
    )
    tw = runs["tendencia"].weights
    e06, e08 = (
        tw["rv"][pd.DatetimeIndex(tw.index).year == 2006].mean(),
        tw["rv"][pd.DatetimeIndex(tw.index).year == 2008].mean(),
    )
    out.append(
        Check(
            "Tendencia: exposición media a renta variable menor en 2008 que en 2006",
            e08 < e06,
            f"2008 {e08:.0%}, 2006 {e06:.0%}",
        )
    )
    tr = runs["tendencia"].returns
    eq = runs["pesos_iguales"].returns.reindex(tr.index)
    out.append(
        Check(
            "Tendencia: caída máxima menor que pesos iguales en las mismas clases",
            max_drawdown(tr) > max_drawdown(eq),
            f"{max_drawdown(tr):.1%} frente a {max_drawdown(eq):.1%}",
        )
    )
    return out
