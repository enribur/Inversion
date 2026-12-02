"""No-lookahead de la ingesta: ninguna regla de known_at adelanta un dato a su publicación."""

from __future__ import annotations

from calendar import monthrange
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from inversion.calendar.target import is_target_business_day
from inversion.ingest.known_at import (
    BDE_LETRAS_ISSUE,
    ECB_EONIA,
    ECB_ESTR,
    ECB_FX,
    ECB_YIELD_CURVE,
    EXCHANGES,
    PERIOD_LAG_RULES,
    PRICE_MARGIN,
    Exchange,
    PeriodLagRule,
    PublicationRule,
    corporate_action_known_at,
    delisting_known_at,
    price_known_at,
)
from inversion.providers.fred import daily_known_at
from inversion.providers.longhist import (
    AQR_RULE,
    FRENCH_RULE,
    JST_RELEASE,
    SHILLER_EARNINGS_RULE,
    SHILLER_PRICE_RULE,
)

FRA = ZoneInfo("Europe/Berlin")
DAYS = st.dates(min_value=date(2002, 1, 1), max_value=date(2040, 12, 31))
SAME_DAY = [(ECB_FX, time(16, 0)), (ECB_EONIA, time(19, 0))]
MADRID = ZoneInfo("Europe/Madrid")
NEXT_DAY = [(ECB_ESTR, time(8, 0)), (ECB_YIELD_CURVE, time(12, 0))]


@pytest.mark.parametrize(("rule", "official"), SAME_DAY)
@given(day=DAYS)
def test_same_day_rules_never_before_official_publication(
    rule: PublicationRule, official: time, day: date
) -> None:
    k = rule.known_at(day)
    assert k.tzinfo == UTC
    assert k >= datetime.combine(day, official, tzinfo=FRA)


@pytest.mark.parametrize(("rule", "official"), NEXT_DAY)
@given(day=DAYS)
def test_next_business_day_rules(rule: PublicationRule, official: time, day: date) -> None:
    local = rule.known_at(day).astimezone(FRA)
    assert local.date() > day
    assert is_target_business_day(local.date())
    assert local.time() >= official


def test_estr_examples_across_easter_and_dst() -> None:
    # Jueves Santo 2024 → se publica el martes 2 de abril (CEST, UTC+2): 08:00 + 1 h = 07:00 UTC.
    assert ECB_ESTR.known_at(date(2024, 3, 28)) == datetime(2024, 4, 2, 7, 0, tzinfo=UTC)
    # Viernes en invierno (CET, UTC+1) → lunes 08:00 + 1 h = 08:00 UTC.
    assert ECB_ESTR.known_at(date(2024, 1, 12)) == datetime(2024, 1, 15, 8, 0, tzinfo=UTC)


def test_fx_example() -> None:
    # 16:00 CET + 1 h = 16:00 UTC en invierno.
    assert ECB_FX.known_at(date(1999, 1, 4)) == datetime(1999, 1, 4, 16, 0, tzinfo=UTC)


@pytest.mark.parametrize("rule", list(PERIOD_LAG_RULES.values()))
@given(day=DAYS)
def test_period_lag_rules_after_period_end(rule: PeriodLagRule, day: date) -> None:
    # Ninguna estadística se conoce antes de que termine su periodo (y del retraso mínimo).
    k = rule.known_at(day)
    assert k.tzinfo == UTC
    assert k.date() > day
    assert (k.date() - day).days >= rule.lag_days - 1


@given(day=DAYS)
def test_bde_letras_known_at_end_of_issue_day(day: date) -> None:
    # La subasta es anterior a la emisión: el final del día de emisión es una cota segura.
    local = BDE_LETRAS_ISSUE.known_at(day).astimezone(MADRID)
    assert local.date() == day and local.time() == time(23, 59)


@given(day=st.dates(min_value=date(1960, 1, 1), max_value=date(2040, 12, 31)))
def test_fred_daily_known_at_after_observed_publication_lag(day: date) -> None:
    # Medido en ALFRED (DGS10, 2019-2026): todo dato diario se publica en ≤ 4 días hábiles.
    # La regla nunca adelanta un dato: known_at ≥ fin del 4.º día hábil, en St. Louis.
    local = daily_known_at(day).astimezone(ZoneInfo("America/Chicago"))
    weekdays = sum(
        1
        for i in range(1, (local.date() - day).days + 1)
        if (day + timedelta(days=i)).weekday() < 5
    )
    assert weekdays == 4 and local.time() == time(23, 59)
    assert local.date().weekday() < 5


EXCHANGE_LIST = list(EXCHANGES.values())


@pytest.mark.parametrize("exchange", EXCHANGE_LIST, ids=[e.code for e in EXCHANGE_LIST])
@given(day=DAYS)
def test_price_known_after_exchange_close(exchange: Exchange, day: date) -> None:
    # Ningún cierre se conoce antes de la hora de cierre local de su bolsa (y con margen).
    k = price_known_at(day, exchange)
    close = datetime.combine(day, exchange.close, tzinfo=ZoneInfo(exchange.tz))
    assert k.tzinfo == UTC
    assert k >= close + PRICE_MARGIN
    if exchange.code != "FX":  # FX: la barra cierra a medianoche UTC y se conoce al día siguiente
        assert k.astimezone(ZoneInfo(exchange.tz)).date() == day


@given(ex=DAYS, lag=st.integers(min_value=0, max_value=120))
def test_corporate_action_known_after_announcement_and_before_ex_open(ex: date, lag: int) -> None:
    mad = EXCHANGES["MC"]
    announce = ex - timedelta(days=lag)
    k = corporate_action_known_at(ex, mad, announce)
    local = k.astimezone(ZoneInfo(mad.tz))
    # Nunca antes de que acabe el día del anuncio; como muy tarde, al empezar el día ex.
    assert local.date() >= announce
    assert local <= datetime.combine(ex, time(0, 0), tzinfo=ZoneInfo(mad.tz))
    if lag > 0:
        assert local.time() == time(23, 59)
    no_announce = corporate_action_known_at(ex, mad).astimezone(ZoneInfo(mad.tz))
    assert no_announce == datetime.combine(ex, time(0, 0), tzinfo=ZoneInfo(mad.tz))


@given(day=DAYS)
def test_delisting_known_after_last_session(day: date) -> None:
    lse = EXCHANGES["LSE"]
    local = delisting_known_at(day, lse).astimezone(ZoneInfo(lse.tz))
    assert local.date() > day and local.date().weekday() < 5
    assert (local.date() - day).days <= 3


# --- Series largas (hito 0.4) ------------------------------------------------------------------

MONTH_ENDS = st.dates(min_value=date(1871, 1, 1), max_value=date(2040, 12, 1)).map(
    lambda d: date(d.year, d.month, monthrange(d.year, d.month)[1])
)


@given(end=MONTH_ENDS)
def test_long_history_rules_cover_observed_publication_lags(end: date) -> None:
    # Retrasos observados el 2026-12-02: French EE. UU. 26 días, internacional 19; AQR ≈ 185.
    assert FRENCH_RULE.known_at(end) >= datetime.combine(
        end + timedelta(days=26), time(23, 59), UTC
    ) - timedelta(hours=1)
    assert AQR_RULE.known_at(end).date() >= end + timedelta(days=185)
    # Shiller: el dividendo interpolado nunca antes que el precio del mismo mes.
    assert SHILLER_EARNINGS_RULE.known_at(end) > SHILLER_PRICE_RULE.known_at(end)
    assert SHILLER_PRICE_RULE.known_at(end).date() > end


@given(year=st.integers(min_value=1870, max_value=2030))
def test_jst_never_known_before_release_or_year_end(year: int) -> None:
    from inversion.providers.longhist import _year_end

    known = max(JST_RELEASE, _year_end(year))
    assert known >= JST_RELEASE
    assert known > datetime(year, 12, 31, tzinfo=UTC)


@given(day=DAYS)
def test_gold_bar_known_after_utc_midnight_rollover(day: date) -> None:
    # La barra diaria de divisas/oro de EODHD cierra hacia las 00:00 UTC del día siguiente.
    assert price_known_at(day, EXCHANGES["FX"]) > datetime.combine(
        day + timedelta(days=1), time(0, 0), UTC
    )
