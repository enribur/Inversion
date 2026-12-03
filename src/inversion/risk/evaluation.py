"""Evaluación y elección de los modelos de riesgo según config/preregistro_1_5.yaml."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from inversion.risk.backtests import (
    basel_zone,
    christoffersen_cc,
    fz0_loss,
    holm,
    kupiec,
    mcneil_frey,
    model_confidence_set,
    z2_acerbi_szekely,
)
from inversion.risk.models import ES_LEVEL


@dataclass(frozen=True)
class ModelEval:
    name: str
    pvalues: dict[str, float]  # test → p-valor
    rejected: dict[str, bool]  # test → rechazado por Holm
    exceptions: dict[float, int]  # nivel → excepciones
    expected: dict[float, float]  # nivel → excepciones esperadas
    fz0: float  # pérdida FZ0 media
    z2: float
    basel: dict[int, str] = field(default_factory=dict)  # año → zona (VaR 99 %)

    @property
    def passes(self) -> bool:
        return not any(self.rejected.values())


def evaluate(name: str, ret: np.ndarray, df: pd.DataFrame, pr: Mapping[str, Any]) -> ModelEval:
    loss = -ret
    pv: dict[str, float] = {}
    exc: dict[float, int] = {}
    exp: dict[float, float] = {}
    for t in pr["tests"]:
        lvl, key = float(t["nivel"]), f"{t['nombre']}_{t['nivel']}"
        var = df[f"var_{lvl}"].to_numpy()
        hits = loss > var
        exc[lvl], exp[lvl] = int(hits.sum()), len(hits) * (1 - lvl)
        if t["nombre"] == "kupiec":
            pv[key] = kupiec(hits, 1 - lvl)[1]
        elif t["nombre"] == "christoffersen_cc":
            pv[key] = christoffersen_cc(hits, 1 - lvl)[1]
        elif t["nombre"] == "mcneil_frey":
            b = pr["bootstrap"]
            pv[key] = mcneil_frey(loss, var, df[f"es_{lvl}"].to_numpy(), b["repeticiones"],
                                  b["semilla"])[1]  # fmt: skip
        else:
            raise ValueError(f"test desconocido: {t['nombre']}")
    names = list(pv)
    rej = dict(zip(names, holm([pv[n] for n in names], pr["alfa_familia"]), strict=True))
    v975, es975 = df[f"var_{ES_LEVEL}"].to_numpy(), df[f"es_{ES_LEVEL}"].to_numpy()
    fz = float(fz0_loss(ret, v975, es975, 1 - ES_LEVEL).mean())
    z2 = z2_acerbi_szekely(loss, v975, es975, 1 - ES_LEVEL)
    years = pd.DatetimeIndex(df.index).year.to_numpy()
    hits99 = loss > df["var_0.99"].to_numpy()
    basel = {int(y): basel_zone(int(hits99[years == y].sum())) for y in np.unique(years)
             if (years == y).sum() >= 200}  # fmt: skip
    return ModelEval(name, pv, rej, exc, exp, fz, z2, basel)


@dataclass(frozen=True)
class Choice:
    chosen: str | None  # None: ningún modelo pasa (la puerta 2 no se supera)
    passing: list[str]
    mcs: list[str]
    mcs_pvalues: dict[str, float]


def choose(
    evals: Mapping[str, ModelEval],
    ret: np.ndarray,
    forecasts: Mapping[str, pd.DataFrame],
    order: Sequence[str],
    pr: Mapping[str, Any],
) -> Choice:
    passing = [m for m in order if evals[m].passes]
    if not passing:
        return Choice(None, [], [], {})
    if len(passing) == 1:
        return Choice(passing[0], passing, passing, {passing[0]: 1.0})
    losses = np.column_stack([
        fz0_loss(ret, forecasts[m][f"var_{ES_LEVEL}"].to_numpy(),
                 forecasts[m][f"es_{ES_LEVEL}"].to_numpy(), 1 - ES_LEVEL)
        for m in passing
    ])  # fmt: skip
    c, b = pr["mcs"], pr["bootstrap"]
    res = model_confidence_set(losses, c["confianza"], c["bloque_medio"], b["repeticiones"],
                               b["semilla"])  # fmt: skip
    inside = [passing[i] for i in res.included]
    chosen = next(m for m in order if m in inside)
    return Choice(chosen, passing, inside, {passing[i]: p for i, p in res.pvalues.items()})
