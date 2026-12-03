"""Entradas diarias de la regla de caída (1.5b): coherencia y no-lookahead."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from inversion.risk.decision import (
    Context,
    RuleParams,
    calibration_start,
    decision_row,
    pad_next_day,
    sigma_star_table,
)
from inversion.risk.models import Params, forecast_all

SMALL = Params(hs_window=100, fhs_window=100, lw_short=20, lw_long=150, garch_max=400,
               garch_min=200, t_min=100)  # fmt: skip
RULE = RuleParams(n_paths=400, horizon=21, iters=20, min_starts=3, calib_every=21,
                  basel_window=100, kupiec_window=100, window=100)  # fmt: skip


def _ctx(r: np.ndarray, own: np.ndarray) -> Context:
    dates = pd.bdate_range("2015-01-01", periods=len(r))
    rp, dp = pad_next_day(r, dates)
    w = np.array([0.4, 0.4, 0.2])
    fc = forecast_all(rp, np.tile(w, (len(rp), 1)), dp, SMALL)
    levels = {0.2: w, 0.0: np.array([0.4, 0.4, 0.0])}
    return Context(fc, r @ w, own, levels, w, RULE)


def _data(seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    r = rng.standard_t(5, (700, 3)) * np.array([0.012, 0.004, 0.009])
    own = np.ones_like(r, dtype=bool)
    return r, own


def _rows(ctx: Context, days: range) -> list[dict[str, object]]:
    starts = range(ctx.first_decision(), len(ctx.ret), RULE.calib_every)
    calib = [calibration_start(ctx, u) for u in starts]
    return [decision_row(ctx, d, calib) for d in days]


def test_rule_is_coherent() -> None:
    r, own = _data()
    ctx = _ctx(r, own)
    d = len(r) - 1  # decisión tras el último cierre: usa la fila rellenada
    row = _rows(ctx, range(d, d + 1))[0]
    # Menos oro, menos riesgo; probabilidad y ratio van juntos.
    assert row["ratio_0.0"] <= row["ratio_0.2"] + 1e-9
    assert (row["ratio_0.2"] > 1) == (row["prob_0.2"] > RULE.prob)
    table = sigma_star_table(ctx, d, row["c"], [0.0, 0.1, 0.2])
    assert table[0.0] > table[0.1] > table[0.2] > 0  # más caída, menos margen


def test_missing_data_raises_ratio_and_flags() -> None:
    r, own = _data()
    own2 = own.copy()
    own2[-8:, 0] = False  # 8 sesiones sin cierre de la clase 0
    r2 = r.copy()
    r2[-8:, 0] = 0.0
    a = _rows(_ctx(r2, own), range(len(r) - 1, len(r)))[0]
    b = _rows(_ctx(r2, own2), range(len(r) - 1, len(r)))[0]
    assert b["sin_datos"] and not a["sin_datos"]
    assert b["ratio_0.2"] > a["ratio_0.2"]


def test_no_lookahead_in_daily_decisions() -> None:
    r, own = _data(1)
    base = _ctx(r, own)
    c = 620
    r2 = r.copy()
    r2[c:] *= 4.0
    alt = _ctx(r2, own)
    days = range(base.first_decision(), c)
    for x, y in zip(_rows(base, days[-30:]), _rows(alt, days[-30:]), strict=True):
        assert x == pytest.approx(y)
