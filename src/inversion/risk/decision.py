"""Entradas diarias del Risk Engine para la regla de caída (hito 1.5b), punto en el tiempo.

La decisión del día d se toma al cierre de d con la previsión de d+1 (fila d+1 de las previsiones,
hecha solo con las filas ≤ d). Para decidir tras el último cierre, `pad_next_day` añade una fila
vacía: su previsión no usa su propio contenido (no-lookahead), así que da la previsión de mañana.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from inversion.risk.limits import (
    breach_probability,
    calibration_factor,
    degraded_flags,
    min_breach_scale,
    missing_runs,
    ratio_from_scales,
)
from inversion.risk.measures import realized_drawdown
from inversion.risk.models import Forecasts

Array = NDArray[np.float64]


@dataclass(frozen=True)
class RuleParams:
    max_dd: float = 0.25
    prob: float = 0.05
    horizon: int = 63
    n_paths: int = 5000
    seed: int = 20261204
    iters: int = 30
    smax: float = 20.0
    grid: tuple[float, ...] = tuple(round(1.0 + 0.05 * i, 2) for i in range(21))
    calib_dd: float = 0.05
    calib_every: int = 21
    min_starts: int = 36
    c0: float = 1.25
    vol_x: float = 1.5
    max_missing: int = 5
    basel_window: int = 250
    basel_red: int = 10
    kupiec_window: int = 0  # revisión 4: solo Basilea (el Kupiec diario daba falsas alarmas)
    alpha: float = 0.05
    window: int = 500

    @classmethod
    def from_prereg(cls, pr: Mapping[str, Any], fhs_window: int) -> RuleParams:
        g, c, f = pr["regla"], pr["correccion"], pr["fallos"]
        grid_spec = c["rejilla"]
        n = round((grid_spec["hasta"] - grid_spec["desde"]) / grid_spec["paso"])
        d = f["degradado"]
        return cls(
            max_dd=float(g["caida_maxima"]), prob=float(g["prob_maxima"]),
            horizon=int(g["horizonte"]), n_paths=int(g["trayectorias"]), seed=int(g["semilla"]),
            iters=int(g["bisecciones"]), smax=float(g["escala_maxima"]),
            grid=tuple(round(grid_spec["desde"] + i * grid_spec["paso"], 4) for i in range(n + 1)),
            calib_dd=float(c["caida_calibracion"]), calib_every=int(c["cada"]),
            min_starts=int(c["minimo_arranques"]), c0=float(c["c_inicial"]),
            vol_x=float(f["sin_dato_volatilidad_x"]),
            max_missing=int(f["sesiones_sin_dato_maximas"]),
            basel_window=int(d["basilea_roja"]["ventana"]),
            basel_red=int(d["basilea_roja"]["excepciones_99_minimas"]),
            kupiec_window=int(d["kupiec_975"]["ventana"]) if "kupiec_975" in d else 0,
            alpha=float(d["kupiec_975"]["alfa"]) if "kupiec_975" in d else 0.05,
            window=fhs_window,
        )  # fmt: skip


def pad_next_day(r: Array, dates: pd.DatetimeIndex) -> tuple[Array, pd.DatetimeIndex]:
    """Añade la sesión siguiente (laborable) con rentabilidad 0, que ninguna previsión usa."""
    nxt = dates[-1] + pd.offsets.BDay(1)
    padded: Array = np.vstack([r, np.zeros((1, r.shape[1]))])
    return padded, pd.DatetimeIndex([*dates, nxt])


@dataclass
class Context:
    """Lo que necesita cada decisión. `fc` se calcula con las rentabilidades rellenadas
    (`pad_next_day`): hay n_real filas reales y una más de previsión."""

    fc: Forecasts
    ret: Array  # (n_real,) rentabilidad diaria de la cartera de referencia (pesos objetivo)
    own: NDArray[np.bool_]  # (n_real, K) cierre usable
    levels: dict[float, Array]  # peso del oro → pesos de las clases
    base_w: Array
    p: RuleParams

    def __post_init__(self) -> None:
        n = len(self.ret)
        lvl = np.cumprod(1 + self.ret)
        peak = np.maximum.accumulate(np.maximum(lvl, 1.0))
        self.dd = 1 - lvl / peak  # caída al cierre de cada día
        self.runs = missing_runs(self.own)
        fc = self.fc
        e = fc.by_model["E_fhs_garch"]
        c = fc.by_model["C_ewma_t"]
        # Excepciones de los días con rentabilidad conocida (filas reales previstas).
        real = slice(0, n - fc.s0)
        loss = -fc.ret[real]
        h99 = loss > e["var_0.99"].to_numpy()[real]
        h975 = loss > e["var_0.975"].to_numpy()[real]
        flags = degraded_flags(h99, h975, self.p.basel_window, self.p.basel_red,
                               self.p.kupiec_window, self.p.alpha)  # fmt: skip
        self.degraded = np.zeros(n, dtype=bool)
        self.degraded[fc.s0 :] = flags
        self.prudent = np.maximum(
            1.0, (c["es_0.975"] / e["es_0.975"]).to_numpy()
        )  # por fila prevista (fila s0 + i)
        self.es = e["es_0.975"].to_numpy()

    def first_decision(self) -> int:
        return self.fc.s0 - 1

    def paths(self, d: int, w: Array) -> Array:
        """(N, H) trayectorias base (escala 1) para la decisión de d con pesos w."""
        f = d + 1
        sd = self.fc.garch_sd[f].copy()
        sd[~self.own[d]] *= self.p.vol_x
        z = self.fc.z_garch[f - self.p.window : f]
        rng = np.random.default_rng([self.p.seed, d])
        rows = rng.integers(0, len(z), size=(self.p.n_paths, self.p.horizon))
        out: Array = z[rows] @ (w * sd)
        return out


def calibration_start(ctx: Context, u: int) -> tuple[Array, bool, int]:
    """Arranque de calibración en la decisión u: escalas mínimas para una caída del 5 % en 63
    sesiones, resultado real y última fila que lo resuelve."""
    p = ctx.p
    x = ctx.paths(u, ctx.base_w)
    s = min_breach_scale(x, float(ctx.dd[u]), p.calib_dd, p.iters, p.smax)
    end = u + p.horizon
    real = end < len(ctx.ret) and realized_drawdown(ctx.ret[u + 1 : end + 1],
                                                    float(ctx.dd[u])) >= p.calib_dd  # fmt: skip
    return s, bool(real), end


def decision_row(ctx: Context, d: int, calib: Sequence[tuple[Array, bool, int]]) -> dict[str, Any]:
    """Todo lo que el Risk Engine sabe y decide al cierre del día d."""
    p = ctx.p
    resolved = [(s, y) for s, y, end in calib if end <= d]
    c = calibration_factor([s for s, _ in resolved], [y for _, y in resolved], p.grid,
                           p.min_starts, p.c0)  # fmt: skip
    f = d + 1
    factor = float(ctx.prudent[f - ctx.fc.s0]) if ctx.degraded[d] else 1.0
    row: dict[str, Any] = {"d": d, "c": c, "caida": float(ctx.dd[d]),
                           "degradado": bool(ctx.degraded[d]),
                           "sin_datos": bool(ctx.runs[d].max() > p.max_missing),
                           "es": float(ctx.es[f - ctx.fc.s0]),
                           "arranques": len(resolved)}  # fmt: skip
    for g, w in ctx.levels.items():
        s = min_breach_scale(ctx.paths(d, w), float(ctx.dd[d]), p.max_dd, p.iters, p.smax)
        row[f"ratio_{g}"] = ratio_from_scales(s, p.prob, c) * factor
        row[f"prob_{g}"] = breach_probability(s, c)
    return row


def sigma_star_table(ctx: Context, d: int, c: float, grid: Sequence[float]) -> dict[float, float]:
    """σ*(caída): volatilidad diaria de la cartera con la que la regla da ratio = 1 (para el
    simulador mensual), con las trayectorias de la decisión d y la corrección c."""
    x = ctx.paths(d, ctx.base_w)
    sigma = float(x.std())
    out = {}
    for g in grid:
        s = min_breach_scale(x, g, ctx.p.max_dd, ctx.p.iters, ctx.p.smax)
        ratio = ratio_from_scales(s, ctx.p.prob, c)
        out[float(g)] = sigma / ratio if ratio > 0 else float("inf")
    return out
