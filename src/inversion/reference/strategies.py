"""Estrategias de referencia para el motor diario: deciden solo con su vista PIT."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from inversion.backtest.engine import first_session_of_month
from inversion.pit.api import PitView
from inversion.reference import rules

PRICE = "price_daily"
RATES = "risk_free_rate"
CASH_CODES = ["EONIA", "ESTR"]
QUARANTINE = "cuarentena"


def _points(view: PitView, ids: dict[str, int], day: date) -> dict[str, list[tuple[date, float]]]:
    """Cierres con negociación conocidos al decidir, en la ventana de un año (más margen)."""
    df = view.read(
        PRICE,
        filters={"instrument_id": list(ids.values())},
        valid_from_min=day - timedelta(days=rules.WINDOW_DAYS + rules.MAX_BASE_GAP_DAYS + 5),
        valid_from_max=day,
    )
    out: dict[str, list[tuple[date, float]]] = {}
    for name, iid in ids.items():
        sub = df.filter(df["instrument_id"] == iid).sort("valid_from")
        if "quality_flag" in sub.columns:  # sin negociación: el precio no se usa
            sub = sub.filter(sub["quality_flag"].fill_null("") != QUARANTINE)
        out[name] = [
            (d, float(c))
            for d, c in zip(sub["valid_from"], sub["close"], strict=True)
            if c is not None
        ]
    return out


def cash_return(view: PitView, day: date, days: int = 365) -> float | None:
    """Rentabilidad simple de la liquidez en los últimos `days` días: media del tipo × días/365."""
    df = view.read(
        RATES,
        filters={"rate_code": CASH_CODES},
        valid_from_min=day - timedelta(days=days),
        valid_from_max=day,
    )
    if df.height < days // 2:  # menos de medio año de datos: abstención
        return None
    return float(df["rate_pct"].cast(float).mean()) / 100 * days / 365  # type: ignore[arg-type]


@dataclass
class Fixed:
    """Pesos fijos por clase; rebalanceo mensual o anual."""

    ids: dict[str, int]
    weights: dict[str, float]
    name: str
    annual: bool = False
    tables: frozenset[str] = frozenset({PRICE})

    def is_rebalance_day(self, day: date, prev: date | None) -> bool:
        if self.annual:
            return prev is None or day.year != prev.year
        return first_session_of_month(day, prev)

    def target_weights(self, view: PitView, day: date) -> dict[int, float]:
        del view, day
        return {self.ids[k]: w for k, w in self.weights.items()}


@dataclass
class RiskParity:
    ids: dict[str, int]
    name: str = "paridad_de_riesgo"
    tables: frozenset[str] = frozenset({PRICE})

    def is_rebalance_day(self, day: date, prev: date | None) -> bool:
        return first_session_of_month(day, prev)

    def target_weights(self, view: PitView, day: date) -> dict[int, float]:
        pts = _points(view, self.ids, day)
        windows = {k: rules.year_window(v, day) for k, v in pts.items()}
        rets = {k: rules.log_returns([c for _, c in w]) for k, w in windows.items()}
        w = rules.inverse_realized_vol(rets, rules.MIN_DAILY_OBS)
        return {self.ids[k]: x for k, x in w.items()}


@dataclass
class Trend:
    ids: dict[str, int]
    name: str = "tendencia"
    tables: frozenset[str] = field(default_factory=lambda: frozenset({PRICE, RATES}))

    def is_rebalance_day(self, day: date, prev: date | None) -> bool:
        return first_session_of_month(day, prev)

    def target_weights(self, view: PitView, day: date) -> dict[int, float]:
        pts = _points(view, self.ids, day)
        trailing = {k: rules.trailing_return(rules.year_window(v, day)) for k, v in pts.items()}
        w = rules.trend(trailing, cash_return(view, day))
        return {self.ids[k]: x for k, x in w.items()}


def all_strategies(ids: dict[str, int]) -> list[Fixed | RiskParity | Trend]:
    return [
        Fixed(ids, rules.SIXTY_FORTY, "60_40"),
        Fixed(ids, rules.PERMANENT, "cartera_permanente", annual=True),
        RiskParity(ids),
        Trend(ids),
    ]
