"""Regla de supervivencia del hito 1.5b (revisión 4 del plan; Grossman y Zhou, 1993).

La peor caída que habría sufrido la cartera en cualquier ventana histórica de `horizonte` meses
(S, con rentabilidades mensuales y reequilibrio mensual) tiene que caber en el colchón que queda
hasta la caída máxima del titular: 1 − (1 − caída_máxima) / (1 − caída actual). La cartera se
mueve por una escalera fija de mezclas, de la del titular hasta toda la liquidez en monetario;
cada día se busca el escalón más arriesgado que cabe y se avanza hacia él sin pasar del cambio
máximo por clase y mes. No usa ningún modelo de volatilidad.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
from numpy.typing import NDArray

Array = NDArray[np.float64]


def cushion(dd: float | Array, max_dd: float) -> float | Array:
    """Pérdida adicional que cabe antes de llegar a la caída máxima, desde la caída actual."""
    out: float | Array = 1.0 - (1.0 - max_dd) / (1.0 - np.asarray(dd))
    return out


def worst_drawdown(x: Array, w: Array, horizon: int) -> float:
    """Peor caída máxima (positiva) de la cartera de pesos w (reequilibrio mensual) en todas las
    ventanas de `horizonte` meses de las rentabilidades mensuales x (T, K)."""
    r = x @ w
    worst = 0.0
    for i in range(len(r)):
        lvl = np.concatenate([[1.0], np.cumprod(1.0 + r[i : i + horizon])])
        worst = max(worst, float((1.0 - lvl / np.maximum.accumulate(lvl)).max()))
    return worst


def _cap(d: dict[str, float], caps: Mapping[str, float], free: Sequence[str]) -> dict[str, float]:
    """Recorta cada clase a su tope y reparte lo sobrante entre las clases de `free` que no lo han
    alcanzado, en proporción a su peso (iterando hasta que nada pase de su tope)."""
    d = dict(d)
    for _ in range(len(d) + 1):
        excess = sum(max(0.0, d[k] - caps[k]) for k in d if k in caps)
        if excess <= 1e-12:
            return d
        for k in d:
            if k in caps and d[k] > caps[k]:
                d[k] = caps[k]
        room = [k for k in free if d[k] < caps.get(k, 1.0) - 1e-12]
        total = sum(d[k] for k in room)
        if not room or total <= 0:
            raise ValueError("los topes por clase no dejan sitio a la escalera")
        for k in room:
            d[k] += excess * d[k] / total
    raise ValueError("los topes por clase no convergen")


def ladder(
    base: dict[str, float], classes: Sequence[str], rv_steps: Sequence[float],
    keep_steps: Sequence[float], equity: Sequence[str] = ("rv", "es"), money: str = "mon",
    caps: Mapping[str, float] | None = None,
) -> list[Array]:  # fmt: skip
    """Escalera de mezclas, de la más arriesgada (la del titular) a toda en monetario.
    1) La renta variable total recorre `rv_steps` (mismo reparto interno); el resto, en las
    proporciones de la base, sin pasar del tope de cada clase (`caps`; lo sobrante va a las demás
    del resto). 2) Con la renta variable al último valor, la parte no monetaria del resto se
    conserva en las fracciones `keep_steps` y lo demás va al monetario (aquí sin tope: su límite de
    emergencia lo comprueba quien use la escalera)."""
    caps = dict(caps or {})
    eq_total = sum(base[k] for k in equity)
    rest = {k: v for k, v in base.items() if k not in equity}
    rest_total = sum(rest.values())
    out: list[Array] = []

    def vec(d: dict[str, float]) -> Array:
        return np.array([d.get(c, 0.0) for c in classes])

    for rv in rv_steps:
        r = _cap({k: v / rest_total * (1 - rv) for k, v in rest.items()}, caps, list(rest))
        d = {k: base[k] / eq_total * rv for k in equity} | r
        out.append(vec(d))
    last = dict(zip(classes, out[-1], strict=True))
    for f in keep_steps:
        d = {k: (v * f if k not in equity and k != money else v) for k, v in last.items()}
        d[money] = d.get(money, 0.0) + (1 - sum(d.values()))
        out.append(vec(d))
    return out


def check_ladder(steps: Sequence[Array], max_change: float) -> None:
    """Cada escalón tiene que poder alcanzarse desde el anterior dentro del cambio máximo mensual
    por clase; si no, la regla se quedaría clavada antes de llegar a la liquidez."""
    for i in range(len(steps) - 1):
        jump = float(np.abs(steps[i + 1] - steps[i]).max())
        if jump > max_change + 1e-12:
            raise ValueError(
                f"escalón {i}→{i + 1}: salto de {jump:.3f} > cambio máximo {max_change}"
            )


def survival_table(x: Array, steps: Sequence[Array], horizon: int) -> Array:
    return np.array([worst_drawdown(x, w, horizon) for w in steps])


def required_step(s: Array, dd: float, max_dd: float) -> int:
    """Primer escalón (el más arriesgado) cuya S cabe en el colchón; si ninguno, el último."""
    c = cushion(dd, max_dd)
    ok = np.flatnonzero(s <= c + 1e-12)
    return int(ok[0]) if len(ok) else len(s) - 1


def move(
    current: int, target: int, steps: Sequence[Array], used: Array, max_change: float
) -> tuple[int, Array]:
    """Avanza de `current` hacia `target` escalón a escalón mientras el cambio acumulado de cada
    clase en el mes (`used`) no pase de `max_change`."""
    used = used.copy()
    while current != target:
        nxt = current + (1 if target > current else -1)
        delta = np.abs(steps[nxt] - steps[current])
        if (used + delta > max_change + 1e-12).any():
            break
        used += delta
        current = nxt
    return current, used


def monthly_tables(
    rets: pd.DataFrame, steps: Sequence[Array], horizon: int, months: Iterable[pd.Period],
    table: Callable[[Array], Array] | None = None,
) -> dict[tuple[int, int], Array]:  # fmt: skip
    """Tabla S de cada mes de decisión con la historia mensual ANTERIOR a ese mes (punto en el
    tiempo): (año, mes) → S de cada escalón. `table(x)` calcula la tabla (por defecto, la peor
    caída histórica)."""
    idx = pd.DatetimeIndex(rets.index)
    fn = table or (lambda x: survival_table(x, steps, horizon))
    return {(p.year, p.month): fn(rets[idx < p.start_time].to_numpy()) for p in months}


def worst_drawdowns(x: Array, steps: Sequence[Array], horizon: int) -> Array:
    """Igual que `survival_table` (peor caída en ventanas de `horizon` meses, por escalón), pero
    vectorizado. Con T ≥ horizon basta con las ventanas completas: una ventana final más corta está
    contenida en la completa que termina en el mismo mes."""
    r = x @ np.asarray(steps).T  # (T, L)
    t = len(r)
    if t < horizon:
        return survival_table(x, steps, horizon)
    win = np.lib.stride_tricks.sliding_window_view(r, horizon, axis=0)  # (T-h+1, L, h)
    lvl = np.cumprod(1.0 + win, axis=2)
    lvl = np.concatenate([np.ones((*lvl.shape[:2], 1)), lvl], axis=2)
    dd = 1.0 - lvl / np.maximum.accumulate(lvl, axis=2)
    return np.asarray(dd.max(axis=(0, 2)))


def robust_table(
    x: Array, steps: Sequence[Array], horizon: int, replicas: int, block: tuple[int, int],
    seed: int, quantile: float = 0.95,
) -> Array:  # fmt: skip
    """Tabla S robusta (hito 1.5c): cuantil `quantile` de la peor caída en `horizon` meses sobre
    `replicas` historias remuestreadas por bloques (misma longitud que `x`). Estima lo que la
    historia pudo haber sido, sin modelo."""
    from inversion.simulation.bootstrap import block_indices

    idx = block_indices(len(x), replicas, len(x), block[0], block[1], seed)
    worst = np.array([worst_drawdowns(x[i], steps, horizon) for i in idx])  # (B, L)
    return np.asarray(np.quantile(worst, quantile, axis=0))
