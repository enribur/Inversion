from __future__ import annotations

from datetime import date

from inversion.quality.coverage import (
    SeriesCoverage,
    _expected_periods,
    _expected_target_days,
    render_markdown,
)


def test_expected_target_days_skips_holidays() -> None:
    days = list(_expected_target_days(date(2024, 3, 27), date(2024, 4, 3)))
    assert days == [date(2024, 3, 27), date(2024, 3, 28), date(2024, 4, 2), date(2024, 4, 3)]


def test_expected_periods_monthly_and_quarterly() -> None:
    monthly = [date(2024, 11, 1), date(2025, 2, 1)]
    assert _expected_periods(monthly) == [
        date(2024, 11, 1),
        date(2024, 12, 1),
        date(2025, 1, 1),
        date(2025, 2, 1),
    ]
    quarterly = [date(2024, 7, 1), date(2025, 4, 1)]
    assert _expected_periods(quarterly) == [
        date(2024, 7, 1),
        date(2024, 10, 1),
        date(2025, 1, 1),
        date(2025, 4, 1),
    ]


def test_render_lists_gaps() -> None:
    item = SeriesCoverage(
        "fx_rate_daily",
        "EURUSD",
        "ecb",
        date(2024, 1, 2),
        date(2024, 1, 5),
        3,
        4,
        {"ok": 4},
        (date(2024, 1, 4),),
    )
    text = render_markdown([item], generated=date(2026, 12, 2))
    assert (
        "| ecb | fx_rate_daily | EURUSD | 2024-01-02 | 2024-01-05 | 3 | 4 | ok: 4 | 1 "
        "| 2024-01-04 |" in text
    )


def test_render_listings_section() -> None:
    from inversion.quality.coverage import ListingCoverage, render_listings

    row = ListingCoverage(
        "MC", "accion", "deslistado", 4, 3, date(1991, 1, 2), date(2002, 1, 2), 1000, 50, 2, 1, 3
    )
    text = "\n".join(render_listings([row]))
    assert "| MC | accion | deslistado | 4 | 3 | 75 |" in text
    assert "| 5.0 |" in text
    assert render_listings([]) == []


def test_is_daily() -> None:
    from inversion.quality.coverage import is_daily

    assert is_daily([date(2026, 1, d) for d in range(1, 20)])
    assert not is_daily([date(2026, m, 1) for m in range(1, 13)])
