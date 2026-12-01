from datetime import UTC, date, datetime, time

import pytest

from inversion.core.timeutil import NaiveDatetimeError, ensure_utc, market_close_utc


def test_ensure_utc_rejects_naive() -> None:
    with pytest.raises(NaiveDatetimeError):
        ensure_utc(datetime(2024, 1, 1))  # noqa: DTZ001


def test_market_close_madrid_summer_and_winter() -> None:
    assert market_close_utc(date(2024, 7, 1), time(17, 30), "Europe/Madrid") == datetime(
        2024, 7, 1, 15, 30, tzinfo=UTC
    )
    assert market_close_utc(date(2024, 1, 15), time(17, 30), "Europe/Madrid") == datetime(
        2024, 1, 15, 16, 30, tzinfo=UTC
    )
