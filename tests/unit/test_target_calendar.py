from __future__ import annotations

from datetime import date

import pytest

from inversion.calendar.target import (
    UnsupportedCalendarDateError,
    easter_sunday,
    is_target_business_day,
    next_target_business_day,
)


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2008, date(2008, 3, 23)),
        (2019, date(2019, 4, 21)),
        (2024, date(2024, 3, 31)),
        (2025, date(2025, 4, 20)),
        (2038, date(2038, 4, 25)),
    ],
)
def test_easter(year: int, expected: date) -> None:
    assert easter_sunday(year) == expected


@pytest.mark.parametrize(
    "day",
    [
        date(2024, 1, 1),
        date(2024, 3, 29),
        date(2024, 4, 1),
        date(2024, 5, 1),
        date(2024, 12, 25),
        date(2024, 12, 26),
        date(2024, 3, 30),
        date(2024, 3, 31),
    ],
)
def test_closing_days(day: date) -> None:
    assert not is_target_business_day(day)


def test_next_business_day_skips_easter() -> None:
    assert next_target_business_day(date(2024, 3, 28)) == date(2024, 4, 2)
    assert next_target_business_day(date(2024, 12, 24)) == date(2024, 12, 27)
    assert next_target_business_day(date(2024, 3, 28), 2) == date(2024, 4, 3)


def test_rejects_dates_before_2002() -> None:
    with pytest.raises(UnsupportedCalendarDateError):
        is_target_business_day(date(2001, 12, 31))
    with pytest.raises(UnsupportedCalendarDateError):
        next_target_business_day(date(2001, 12, 28))
