"""Métricas del backtest y registro en MLflow (docs/plan_hito_0_6.md §1).

Con aportaciones, la evolución del patrimonio mezcla rentabilidad y dinero nuevo. Por eso:
- **TWR** (rentabilidad ponderada en el tiempo): valor de la participación; mide la estrategia.
- **MWR** (TIR de los flujos): mide lo que gana el inversor con su calendario de aportaciones.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import statistics
import subprocess
from datetime import date
from typing import Any

from inversion.backtest.engine import BacktestResult
from inversion.backtest.market import Market

TRADING_DAYS = 252


def xirr(flows: list[tuple[date, float]]) -> float | None:
    """TIR anual de flujos fechados (negativos = aportaciones), por bisección."""
    if not flows or all(v >= 0 for _, v in flows) or all(v <= 0 for _, v in flows):
        return None
    t0 = flows[0][0]

    def npv(r: float) -> float:
        return float(sum(v / (1 + r) ** ((d - t0).days / 365.25) for d, v in flows))

    lo, hi = -0.99, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid)
        if abs(f_mid) < 1e-10:
            return mid
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def metrics(result: BacktestResult, market: Market) -> dict[str, float]:
    recs = [r for r in result.records if r.units > 0]
    if len(recs) < 2:
        return {}
    uv = [r.unit_value for r in recs]
    days = (recs[-1].day - recs[0].day).days
    rets = [b / a - 1 for a, b in itertools.pairwise(uv) if a > 0]
    cash = [market.cash_rate(r.day) / TRADING_DAYS for r in recs[1:]]
    excess = [r - c for r, c in zip(rets, cash, strict=False)]
    peak, mdd = uv[0], 0.0
    for v in uv:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    vol = statistics.pstdev(rets) * math.sqrt(TRADING_DAYS) if len(rets) > 1 else 0.0
    sd_ex = statistics.pstdev(excess) if len(excess) > 1 else 0.0
    sharpe = statistics.fmean(excess) / sd_ex * math.sqrt(TRADING_DAYS) if sd_ex > 0 else 0.0
    end = recs[-1].day
    mwr = xirr([*result.flows, (end, result.final_nav)])
    mwr_after = xirr([*result.flows, (end, result.after_tax_value)])
    out = {
        "twr_anual": (uv[-1] / uv[0]) ** (365.25 / days) - 1 if days > 0 else 0.0,
        "volatilidad": vol,
        "sharpe": sharpe,
        "max_drawdown": mdd,
        "aportado": recs[-1].contributed,
        "retirado": recs[-1].withdrawn,
        "patrimonio_final": result.final_nav,
        "impuesto_latente": result.latent_tax,
        "valor_neto_liquidacion": result.after_tax_value,
        "impuestos_pagados": recs[-1].taxes_paid,
        "costes_totales": recs[-1].costs_paid,
        "operaciones": float(len(result.trades)),
        "vetos": float(len(result.vetoes)),
        "avisos": float(len(result.warnings)),
    }
    if mwr is not None:
        out["mwr_anual"] = mwr
    if mwr_after is not None:
        out["mwr_anual_neto_impuestos"] = mwr_after
    for k, v in result.costs_breakdown.items():
        out[f"coste_{k}"] = v
    return out


def git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "desconocido"


def git_dirty() -> tuple[bool, str]:
    """(¿hay cambios sin commitear en ficheros versionados?, sha256 del diff).

    Auditoría 2026-12-02: los 116 runs del hito 0.8 llevaban el sha del commit anterior al código
    que se ejecutó; sin esta marca no se distinguen versiones de código."""
    try:
        diff = subprocess.run(
            ["git", "diff", "HEAD", "--", "src", "config"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return True, "desconocido"
    return bool(diff.strip()), hashlib.sha256(diff.encode()).hexdigest()[:16]


def require_clean_tree() -> None:
    """Los experimentos que cuentan se ejecutan con el código commiteado."""
    dirty, _ = git_dirty()
    if dirty:
        raise RuntimeError(
            "hay cambios sin commitear: el experimento no sería trazable (commitea antes)"
        )


def log_to_mlflow(
    result: BacktestResult,
    market: Market,
    experiment: str,
    tracking_uri: str,
    data_snapshot: str,
    extra_params: dict[str, Any] | None = None,
) -> str:
    """Registra el backtest: cuenta como un intento para el Deflated Sharpe (CLAUDE.md)."""
    import mlflow  # import local: dependencia pesada, solo al registrar

    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(experiment)
    with mlflow.start_run(run_name=result.strategy) as run:
        params = {
            k: (v.value if hasattr(v, "value") else v)
            for k, v in result.config.model_dump().items()
        }
        mlflow.log_params({**params, **(extra_params or {}), "estrategia": result.strategy})
        mlflow.set_tags(
            {
                "git_sha": git_sha(),
                "git_dirty": str(git_dirty()[0]),
                "git_diff_sha256": git_dirty()[1],
                "datos": data_snapshot,
                "reglas_fiscales_supuestas": str(result.tax_rules_assumed),
            }
        )
        mlflow.log_metrics(metrics(result, market))
        mlflow.log_text("\n".join(result.warnings) or "sin avisos", "avisos.txt")
        return str(run.info.run_id)
