"""Reglas de `known_at` por fuente (docs/plan_hito_0_3.md §3).

Una regla traduce la fecha de referencia de un dato (`valid_from`) en el instante UTC en que pudo
conocerse públicamente. Las reglas son conservadoras: ante la duda, más tarde. Se aplican igual a
la carga histórica y a la ingesta diaria, para que el backtest y la operativa vean el mismo retraso.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal

from inversion.calendar.target import next_target_business_day
from inversion.core.timeutil import market_close_utc

Calendar = Literal["target"]
_NEXT_BUSINESS_DAY: dict[str, Callable[[date, int], date]] = {"target": next_target_business_day}


@dataclass(frozen=True)
class PublicationRule:
    """Publicación a una hora local fija, el mismo día o `business_days_after` días hábiles después.

    `margin` se suma a la hora oficial de publicación para cubrir retrasos y republicaciones.
    """

    local_time: time
    tz: str
    margin: timedelta
    business_days_after: int = 0
    calendar: Calendar = "target"
    description: str = ""

    def known_at(self, valid_from: date) -> datetime:
        day = valid_from
        if self.business_days_after > 0:
            day = _NEXT_BUSINESS_DAY[self.calendar](valid_from, self.business_days_after)
        return market_close_utc(day, self.local_time, self.tz) + self.margin


FRANKFURT = "Europe/Berlin"

# BCE. Horas oficiales de publicación según la documentación del BCE; margen de 1 h.
ECB_FX = PublicationRule(
    time(16, 0),
    FRANKFURT,
    timedelta(hours=1),
    description="tipos de referencia: concertación 14:15 CET, publicados hacia las 16:00 CET",
)
ECB_ESTR = PublicationRule(
    time(8, 0),
    FRANKFURT,
    timedelta(hours=1),
    business_days_after=1,
    description="€STR del día T: publicado a las 08:00 CET del siguiente día hábil TARGET",
)
ECB_EONIA = PublicationRule(
    time(19, 0),
    FRANKFURT,
    timedelta(hours=1),
    description="EONIA (metodología anterior a oct-2019): publicado hacia las 19:00 CET del día T",
)
ECB_YIELD_CURVE = PublicationRule(
    time(12, 0),
    FRANKFURT,
    timedelta(hours=1),
    business_days_after=1,
    description="curvas del área euro del día T: publicadas a las 12:00 CET del día hábil sig.",
)
