"""Datos de mercado para EJECUTAR y VALORAR (docs/plan_hito_0_6.md §1).

La estrategia nunca los ve: decide con una `PitView`. Aquí está el precio que de verdad hubo (la
última versión
conocida), porque una orden se llena al precio real del día, no al que se conocía al decidir.

Convenciones: precios sin ajustar en la divisa de cotización (GBX se pasa a GBP dividiendo entre
100); `fx` en
unidades de divisa por euro (BCE, último dato en o antes del día); `split` = títulos nuevos por
antiguo; una
sesión bloqueada por `quality_issue` existe (el instrumento cotiza) pero su precio no se usa.
"""

from __future__ import annotations

import bisect
import itertools
import math
import statistics
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass(frozen=True)
class Bar:
    open: float | None
    close: float
    volume: float


@dataclass(frozen=True)
class InstrumentInfo:
    instrument_id: int
    currency: str  # divisa de cotización ya normalizada (GBX → GBP)
    kind: str  # etf | accion
    exchange: str  # sufijo de EODHD: XETRA, MC, AS...
    isin: str | None = None
    # ISIN anteriores (config/isin_historico.yaml): (válido hasta, isin)
    isin_history: tuple[tuple[date, str], ...] = ()

    def isin_on(self, day: date) -> str | None:
        for valid_to, isin in sorted(self.isin_history):
            if day <= valid_to:
                return isin
        return self.isin


@dataclass
class Market:
    """Mercado en memoria. Se construye a mano en los tests o desde la base con `load_market`."""

    info: dict[int, InstrumentInfo]
    bars: dict[int, dict[date, Bar]]
    blocked: dict[int, set[date]] = field(default_factory=dict)
    splits: dict[int, dict[date, float]] = field(default_factory=dict)
    # distribución por título en la divisa indicada: (importe, divisa)
    distributions: dict[int, dict[date, tuple[float, str]]] = field(default_factory=dict)
    fx: dict[str, dict[date, float]] = field(
        default_factory=dict
    )  # divisa → {día: unidades por EUR}
    cash_rate_pct: dict[date, float] = field(default_factory=dict)  # €STR (EONIA antes de 2019-10)
    itf_lists: dict[int, frozenset[str]] = field(default_factory=dict)  # año → ISIN sujetos

    def __post_init__(self) -> None:
        self._dates = {i: sorted(b) for i, b in self.bars.items()}
        self._valid = {
            i: sorted(d for d in b if d not in self.blocked.get(i, set()))
            for i, b in self.bars.items()
        }
        self._fx_dates = {c: sorted(v) for c, v in self.fx.items()}
        self._rate_dates = sorted(self.cash_rate_pct)

    # --- Calendario ------------------------------------------------------------------------------

    def sessions(self, start: date, end: date) -> list[date]:
        """Días con al menos una fila de precio de cualquier instrumento, entre start y end."""
        days: set[date] = set()
        for ds in self._dates.values():
            days.update(d for d in ds if start <= d <= end)
        return sorted(days)

    # --- Precios ---------------------------------------------------------------------------------

    def valid_bar(self, iid: int, day: date) -> Bar | None:
        if day in self.blocked.get(iid, set()):
            return None
        return self.bars.get(iid, {}).get(day)

    def last_valid(self, iid: int, day: date) -> tuple[date, float] | None:
        ds = self._valid.get(iid, [])
        i = bisect.bisect_right(ds, day)
        if i == 0:
            return None
        d = ds[i - 1]
        return d, self.bars[iid][d].close

    def last_row(self, iid: int, day: date) -> date | None:
        """Último día con fila (válida o bloqueada): detecta que el instrumento dejó de cotizar."""
        ds = self._dates.get(iid, [])
        i = bisect.bisect_right(ds, day)
        return ds[i - 1] if i else None

    def first_valid(self, iid: int) -> date | None:
        ds = self._valid.get(iid, [])
        return ds[0] if ds else None

    def traded_value_median(self, iid: int, day: date, n: int = 60) -> float | None:
        """Mediana del negociado (precio × volumen, divisa local) de las n sesiones previas."""
        ds = self._valid.get(iid, [])
        i = bisect.bisect_left(ds, day)
        window = ds[max(0, i - n) : i]
        if len(window) < 10:
            return None
        return statistics.median(self.bars[iid][d].close * self.bars[iid][d].volume for d in window)

    def vol_ratio(self, iid: int, day: date, short: int = 20, long: int = 250) -> float | None:
        ds = self._valid.get(iid, [])
        i = bisect.bisect_left(ds, day)
        window = ds[max(0, i - long - 1) : i]
        splits = self.splits.get(iid, {})
        rets = []
        for d0, d1 in itertools.pairwise(window):
            a, b = self.bars[iid][d0].close, self.bars[iid][d1].close
            ratio = math.prod(r for d, r in splits.items() if d0 < d <= d1)  # sin saltos falsos
            if a > 0 and b > 0:
                rets.append(math.log(b * ratio / a))
        if len(rets) < long // 2 or len(rets) < short + 2:
            return None
        lv = statistics.pstdev(rets)
        sv = statistics.pstdev(rets[-short:])
        return sv / lv if lv > 0 else None

    def daily_vol(self, iid: int, day: date, n: int = 60) -> float | None:
        """Desviación típica de las rentabilidades logarítmicas de las n sesiones válidas previas
        (ajustadas por splits). Sin historia suficiente (< 20 rentabilidades), None."""
        ds = self._valid.get(iid, [])
        i = bisect.bisect_left(ds, day)
        window = ds[max(0, i - n - 1) : i]
        splits = self.splits.get(iid, {})
        rets = []
        for d0, d1 in itertools.pairwise(window):
            a, b = self.bars[iid][d0].close, self.bars[iid][d1].close
            ratio = math.prod(r for d, r in splits.items() if d0 < d <= d1)
            if a > 0 and b > 0:
                rets.append(math.log(b * ratio / a))
        return statistics.pstdev(rets) if len(rets) >= 20 else None

    # --- Eventos ---------------------------------------------------------------------------------

    def events_between(
        self, iid: int, after: date | None, upto: date
    ) -> tuple[float, float, str, date]:
        """Splits (producto), distribución por título y última fecha ex en (after, upto]."""
        ratio = 1.0
        for d, r in self.splits.get(iid, {}).items():
            if (after is None or d > after) and d <= upto:
                ratio *= r
        amount, ccy, ex_day = 0.0, self.info[iid].currency, upto
        for d, (a, c) in sorted(self.distributions.get(iid, {}).items()):
            if (after is None or d > after) and d <= upto:
                amount += a
                ccy, ex_day = c, d
        return ratio, amount, ccy, ex_day

    # --- Divisas y tipos -------------------------------------------------------------------------

    def fx_rate(self, ccy: str, day: date) -> float:
        """Unidades de `ccy` por euro el día `day` (último dato del BCE en o antes)."""
        if ccy == "EUR":
            return 1.0
        ds = self._fx_dates.get(ccy, [])
        i = bisect.bisect_right(ds, day)
        if i == 0:
            raise KeyError(f"sin tipo de cambio EUR/{ccy} en o antes de {day}")
        return self.fx[ccy][ds[i - 1]]

    def to_eur(self, amount: float, ccy: str, day: date) -> float:
        return amount / self.fx_rate(ccy, day)

    def cash_rate(self, day: date) -> float:
        i = bisect.bisect_right(self._rate_dates, day)
        return self.cash_rate_pct[self._rate_dates[i - 1]] / 100 if i else 0.0

    def itf_applies(self, iid: int, day: date) -> bool:
        """¿Paga el ITF una compra de `iid` en `day`? Una acción española (ISIN ES) en un año sin
        la lista de la AEAT no se supone exenta: se abstiene (auditoría 2026-12-04)."""
        info = self.info[iid]
        isin = info.isin_on(day)
        if isin is None:
            return False
        if day.year not in self.itf_lists and isin.startswith("ES"):
            raise ItfListMissing(f"sin la lista del ITF de la AEAT de {day.year} para {isin}: "
                                 "no se supone exenta (se abstiene)")  # fmt: skip
        return isin in self.itf_lists.get(day.year, frozenset())


class ItfListMissing(LookupError):
    """Falta la lista anual de la AEAT de sociedades sujetas al ITF: no se inventa la exención."""


def normalize_currency(ccy: str, value: float) -> tuple[str, float]:
    """GBX (peniques) → GBP."""
    if ccy == "GBX":
        return "GBP", value / 100
    return ccy, value


def build_bars(rows: Iterable[Mapping[Any, Any]]) -> tuple[dict[date, Bar], str]:
    """Filas de `price_daily` (una versión por día) → barras normalizadas y divisa."""
    out: dict[date, Bar] = {}
    currency = "EUR"
    for r in rows:
        raw_ccy = str(r["currency"])
        ccy, close = normalize_currency(raw_ccy, float(r["close"]))
        o = r.get("open")
        open_ = normalize_currency(raw_ccy, float(o))[1] if o not in (None, 0) else None
        out[r["valid_from"]] = Bar(open=open_, close=close, volume=float(r.get("volume") or 0))
        currency = ccy
    return out, currency
