"""Variables macroeconómicas con vintages.

Se usa el dato disponible en la fecha de decisión, no el revisado después.
"""

from __future__ import annotations

from inversion.features.registry import feature
from inversion.pit.api import PitView


@feature(
    "inflation_yoy_latest",
    inputs=("macro_observation",),
    entity_kind="series_code",
    description="Variación interanual del último índice de precios publicado en la fecha.",
)
def inflation_yoy_latest(view: PitView, series_code: str) -> float | None:
    obs = view.read("macro_observation", filters={"series_code": series_code}).sort("valid_from")
    if obs.height < 13:
        return None
    last = obs.row(-1, named=True)
    prev = obs.filter(obs["valid_from"] == _months_back(last["valid_from"], 12))
    if prev.is_empty():
        return None
    base = prev["value"][0]
    if base is None or base <= 0:
        return None
    return float(last["value"] / base - 1.0)


def _months_back(d: object, months: int) -> object:
    from datetime import date

    assert isinstance(d, date)
    y, m = divmod(d.year * 12 + (d.month - 1) - months, 12)
    return date(y, m + 1, 1)
