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


@dataclass(frozen=True)
class PeriodLagRule:
    """Estadísticas sin vintages: fin del periodo + `lag_days`, a una hora local.

    Solo se usa para la **carga histórica** (marcada `pit_aproximado`): el retraso es una cota
    conservadora de la fecha de publicación. En la ingesta diaria, el `known_at` de un dato
    nuevo es el instante en que se descargó por primera vez (ver `ingest.runner`).
    """

    lag_days: int
    local_time: time
    tz: str
    description: str = ""

    def known_at(self, period_end: date) -> datetime:
        return market_close_utc(
            period_end + timedelta(days=self.lag_days), self.local_time, self.tz
        )


MADRID = "Europe/Madrid"
EUROSTAT_HICP = PeriodLagRule(
    25,
    time(23, 0),
    FRANKFURT,
    description="IPCA definitivo: hacia el día 17-22 del mes siguiente; cota: fin de mes + 25 días",
)
EUROSTAT_UNEMPLOYMENT = PeriodLagRule(
    40,
    time(23, 0),
    FRANKFURT,
    description="paro mensual: hacia fin de mes + 30-35 días; cota: + 40 días",
)
EUROSTAT_GDP = PeriodLagRule(
    75,
    time(23, 0),
    FRANKFURT,
    description="PIB trimestral (namq_10_gdp): hacia fin de trimestre + 60-65 días; cota: + 75",
)
INE_CPI = PeriodLagRule(
    17,
    time(23, 0),
    MADRID,
    description="IPC definitivo: hacia el día 12-15 del mes siguiente; cota: fin de mes + 17 días",
)
PERIOD_LAG_RULES: dict[str, PeriodLagRule] = {
    "eurostat_hicp": EUROSTAT_HICP,
    "eurostat_unemployment": EUROSTAT_UNEMPLOYMENT,
    "eurostat_gdp": EUROSTAT_GDP,
    "ine_cpi": INE_CPI,
}


BDE_LETRAS_ISSUE = PublicationRule(
    time(23, 59),
    MADRID,
    timedelta(0),
    description="Letras: emisión a las 23:59 de Madrid; la subasta (y su resultado) es anterior",
)


# --- EODHD: bolsas, cierres y eventos corporativos (docs/plan_hito_0_3.md §11.3) -----------------


@dataclass(frozen=True)
class Exchange:
    """Bolsa: código EODHD, MIC, zona horaria y hora de cierre de la subasta (hora local)."""

    code: str
    mic: str
    tz: str
    close: time


EXCHANGES: dict[str, Exchange] = {
    e.code: e
    for e in (
        Exchange("XETRA", "XETR", "Europe/Berlin", time(17, 30)),
        Exchange("LSE", "XLON", "Europe/London", time(16, 35)),
        Exchange("MC", "XMAD", "Europe/Madrid", time(17, 35)),
        Exchange("PA", "XPAR", "Europe/Paris", time(17, 35)),
        Exchange("AS", "XAMS", "Europe/Amsterdam", time(17, 35)),
        Exchange("BR", "XBRU", "Europe/Brussels", time(17, 35)),
        Exchange("LS", "XLIS", "Europe/Lisbon", time(16, 35)),
        Exchange("SW", "XSWX", "Europe/Zurich", time(17, 30)),
        Exchange("US", "XNYS", "America/New_York", time(16, 0)),
        # Divisas y oro de EODHD: la barra diaria va de 00:00 a 23:59 UTC (sin bolsa ni MIC).
        Exchange("FX", "FX", "UTC", time(23, 59)),
    )
}
PRICE_MARGIN = timedelta(hours=3)
END_OF_DAY = time(23, 59)


def price_known_at(day: date, exchange: Exchange, margin: timedelta = PRICE_MARGIN) -> datetime:
    """Cierre diario: hora de cierre local de la bolsa + margen (por defecto, 3 h)."""
    return market_close_utc(day, exchange.close, exchange.tz) + margin


def corporate_action_known_at(
    ex_date: date, exchange: Exchange, announce_date: date | None = None
) -> datetime:
    """Dividendo o split: fin del día de anuncio si se conoce y es anterior al ex; si no, el
    inicio del día ex (00:00 local), que no permite actuar antes de que el precio lo descuente."""
    if announce_date is not None and announce_date < ex_date:
        return market_close_utc(announce_date, END_OF_DAY, exchange.tz)
    return market_close_utc(ex_date, time(0, 0), exchange.tz)


def delisting_known_at(last_trade: date, exchange: Exchange) -> datetime:
    """Exclusión de cotización: fin del siguiente día laborable tras la última negociación."""
    day = last_trade + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return market_close_utc(day, END_OF_DAY, exchange.tz)
