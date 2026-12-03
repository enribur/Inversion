"""Los siete modelos de VaR/ES del hito 1.5 (config/preregistro_1_5.yaml).

Entrada: rentabilidades diarias de los activos `r` (T, K), pesos vigentes cada día `w` (T, K) y el
índice del primer día previsto `s0`. Salida por modelo: VaR (95 %, 97,5 %, 99 %) y ES 97,5 % como
PÉRDIDAS positivas para cada día t ≥ s0, calculados solo con las filas < t.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from scipy import optimize, stats

from inversion.risk.dependence import ledoit_wolf_cov
from inversion.risk.volatility import Array, ewma_cov, gjr_garch_var

LEVELS = (0.95, 0.975, 0.99)
ES_LEVEL = 0.975
MODELS = (
    "A_historico", "B_ewma_normal", "C_ewma_t", "D_fhs_ewma", "E_fhs_garch",
    "F_ledoit_wolf_dos_ventanas", "G_combinado",
)  # fmt: skip


@dataclass(frozen=True)
class Params:
    lam: float = 0.94
    hs_window: int = 500
    fhs_window: int = 500
    lw_short: int = 63
    lw_long: int = 750
    garch_max: int = 2000
    garch_min: int = 500
    t_min: int = 500
    nu_min: float = 2.5


def empirical(losses: Array) -> dict[str, float]:
    """VaR por cuantil y ES como media de las pérdidas iguales o mayores que el VaR 97,5 %."""
    out = {f"var_{q}": float(np.quantile(losses, q)) for q in LEVELS}
    v = out[f"var_{ES_LEVEL}"]
    out[f"es_{ES_LEVEL}"] = float(losses[losses >= v].mean())
    return out


def fhs(z_win: Array, sd: Array, w: Array) -> dict[str, float]:
    """Histórica filtrada: residuos conjuntos de la ventana, reescalados a la volatilidad
    prevista."""
    return empirical(-(z_win @ (w * sd)))


def normal(sigma: float) -> dict[str, float]:
    out = {f"var_{q}": float(sigma * stats.norm.ppf(q)) for q in LEVELS}
    z = stats.norm.ppf(ES_LEVEL)
    out[f"es_{ES_LEVEL}"] = float(sigma * stats.norm.pdf(z) / (1 - ES_LEVEL))
    return out


def student(sigma: float, nu: float) -> dict[str, float]:
    """t de Student de varianza 1 escalada a `sigma`."""
    s = np.sqrt((nu - 2) / nu)
    out = {f"var_{q}": float(sigma * s * stats.t.ppf(q, nu)) for q in LEVELS}
    tq = stats.t.ppf(ES_LEVEL, nu)
    es = s * stats.t.pdf(tq, nu) / (1 - ES_LEVEL) * (nu + tq**2) / (nu - 1)
    out[f"es_{ES_LEVEL}"] = float(sigma * es)
    return out


def fit_nu(u: Array, nu_min: float) -> float:
    """Grados de libertad de una t de varianza 1 por máxima verosimilitud."""

    def nll(nu: float) -> float:
        s = np.sqrt((nu - 2) / nu)
        return float(-(stats.t.logpdf(u / s, nu) - np.log(s)).sum())

    return float(optimize.minimize_scalar(nll, bounds=(nu_min, 100.0), method="bounded").x)


def month_starts(dates: pd.DatetimeIndex) -> list[int]:
    m = dates.to_period("M")
    return [0] + [i for i in range(1, len(dates)) if m[i] != m[i - 1]]


@dataclass
class Forecasts:
    dates: pd.DatetimeIndex  # días previstos (t ≥ s0)
    ret: Array  # rentabilidad real de la cartera esos días
    by_model: dict[str, pd.DataFrame]
    garch_failed: dict[int, int]  # activo → reestimaciones sin convergencia
    nu: pd.Series  # grados de libertad vigentes (modelo C)
    s0: int  # fila de `r` del primer día previsto
    # Series completas (todas las filas de `r`), para las medidas por simulación FHS:
    z_ewma: Array  # residuos estandarizados con la volatilidad EWMA prevista
    ewma_sd: Array  # volatilidad EWMA prevista por activo
    z_garch: Array
    garch_sd: Array


def forecast_all(
    r: Array, w: Array, dates: pd.DatetimeIndex, p: Params = Params(), s0: int = 0
) -> Forecasts:
    """Previsiones de los siete modelos en la muestra común: desde el primer día en que todos
    tienen su ventana completa (o desde `s0` si es posterior)."""
    t_len, k = r.shape
    ret = (w * r).sum(axis=1)
    cov = ewma_cov(r, p.lam)
    refit = month_starts(dates)
    gvar = np.full((t_len, k), np.nan)
    failed = {}
    for j in range(k):
        gvar[:, j], failed[j] = gjr_garch_var(r[:, j], refit, p.garch_max, p.garch_min)
    ewma_sd = np.sqrt(np.einsum("tkk->tk", cov))
    z_ewma = r / ewma_sd
    z_garch = r / np.sqrt(gvar)
    sig_p = np.sqrt(np.einsum("tk,tkl,tl->t", w, cov, w))
    u = ret / sig_p  # rentabilidad de la cartera estandarizada por su sigma EWMA prevista
    s0 = max(s0, common_start(z_ewma, z_garch, p))
    refit_set = set(refit)
    rows: dict[str, list[dict[str, float]]] = {m: [] for m in MODELS}
    nu_now, nus = np.nan, []
    for t in range(s0, t_len):
        rows["A_historico"].append(empirical(-ret[t - p.hs_window : t]))
        rows["B_ewma_normal"].append(normal(float(sig_p[t])))
        if t in refit_set or np.isnan(nu_now):
            past = u[:t][np.isfinite(u[:t])]
            nu_now = fit_nu(past[-5000:], p.nu_min) if len(past) >= p.t_min else np.nan
        nus.append(nu_now)
        c = student(float(sig_p[t]), nu_now)
        rows["C_ewma_t"].append(c)
        win = slice(t - p.fhs_window, t)
        rows["D_fhs_ewma"].append(fhs(z_ewma[win], ewma_sd[t], w[t]))
        e = fhs(z_garch[win], np.sqrt(gvar[t]), w[t])
        rows["E_fhs_garch"].append(e)
        vs = float(w[t] @ ledoit_wolf_cov(r, t, p.lw_short) @ w[t])
        vl = float(w[t] @ ledoit_wolf_cov(r, t, p.lw_long) @ w[t])
        rows["F_ledoit_wolf_dos_ventanas"].append(normal(np.sqrt(max(vs, vl))))
        rows["G_combinado"].append({key: max(e[key], c[key]) for key in e})
    idx = dates[s0:]
    by_model = {m: pd.DataFrame(v, index=idx) for m, v in rows.items()}
    return Forecasts(idx, ret[s0:], by_model, failed, pd.Series(nus, index=idx), s0,
                     z_ewma, ewma_sd, z_garch, np.sqrt(gvar))  # fmt: skip


def common_start(z_ewma: Array, z_garch: Array, p: Params) -> int:
    """Primer día en que TODOS los modelos tienen su ventana completa con datos válidos."""

    def first_valid(z: Array) -> int:
        ok = np.isfinite(z).all(axis=1)
        if not ok.any():
            raise ValueError("sin datos válidos para la muestra común")
        return int(np.argmax(ok))

    e0, g0 = first_valid(z_ewma), first_valid(z_garch)
    need = max(p.lw_long, p.hs_window, e0 + p.fhs_window, g0 + p.fhs_window, e0 + p.t_min)
    if len(z_ewma) <= need:
        raise ValueError("no hay datos suficientes para la muestra común")
    return need


def stack(fc: Forecasts, models: Sequence[str], col: str) -> NDArray[np.float64]:
    return np.column_stack([fc.by_model[m][col].to_numpy() for m in models])
