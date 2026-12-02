"""Regresiones de la auditoría de la Fase 0 (2026-12-02) en los empalmes."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest

from inversion.pit.api import FramePitReader
from inversion.splice.core import month_end_values
from inversion.splice.sources import eur_cash_monthly, instrument_returns, zero_bond_returns

KNOWN = datetime(2000, 1, 1, tzinfo=UTC)


def _bt(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        [
            {**r, "known_at": KNOWN, "naturaleza": "hecho", "quality_flag": "ok", "valid_to": None}
            for r in rows
        ]
    )


def _bdays(a: date, b: date) -> list[date]:
    return [a + timedelta(n) for n in range((b - a).days + 1) if (a + timedelta(n)).weekday() < 5]


def test_month_without_month_end_data_is_not_closed() -> None:
    daily = pl.DataFrame(
        {"d": [date(2020, 1, 31), date(2020, 2, 20)], "v": [1.0, 2.0]}  # febrero acaba el 20
    )
    assert month_end_values(daily, "d", "v")["month"].to_list() == [date(2020, 1, 1)]


def test_zero_bond_includes_roll_down() -> None:
    """Curva estable con pendiente positiva: el bono rinde su tipo más el rodamiento."""
    rows = []
    for d in (date(2020, 1, 31), date(2020, 2, 28)):
        for tenor, y in ((12, 1.0), (24, 2.0), (36, 3.0)):
            rows.append({"curve_code": "X", "valid_from": d, "tenor_months": tenor, "yield_pct": y})
    out = zero_bond_returns(FramePitReader({"yield_curve": _bt(rows)}), KNOWN, "X", 24)
    y23 = 1.0 + (2.0 - 1.0) * 11 / 12
    expected = math.exp(-y23 / 100 * 23 / 12) / math.exp(-2.0 / 100 * 2) - 1
    assert out["ret"][0] == pytest.approx(expected)
    assert out["ret"][0] > 2.0 / 100 / 12 + 0.0005  # más que el tipo solo: rodamiento


def test_cash_excludes_current_month() -> None:
    rows = [
        {"rate_code": "ESTR", "valid_from": d, "rate_pct": 3.0}
        for d in (date(2026, 11, 27), date(2026, 12, 1))
    ]
    out = eur_cash_monthly(
        FramePitReader({"risk_free_rate": _bt(rows)}), datetime(2026, 12, 2, tzinfo=UTC)
    )
    assert out["month"].to_list() == [date(2026, 11, 1)]


def _prices(days: list[date], ccy: str = "EUR") -> pl.DataFrame:
    return _bt(
        [
            {
                "instrument_id": 1,
                "valid_from": d,
                "close": 100.0,
                "open": 100.0,
                "high": 100.0,
                "low": 100.0,
                "volume": 1.0,
                "currency": ccy,
            }
            for d in days
        ]
    )


def _divs(rows: list[tuple[date, float, str]]) -> pl.DataFrame:
    return _bt(
        [
            {
                "instrument_id": 1,
                "valid_from": d,
                "ex_date": d,
                "announce_date": None,
                "pay_date": None,
                "amount": a,
                "currency": c,
                "withholding_rate": None,
            }
            for d, a, c in rows
        ]
    )


def _empty_actions() -> pl.DataFrame:
    return pl.DataFrame(
        schema={"instrument_id": pl.Int64(), "valid_from": pl.Date(), "ex_date": pl.Date(),
                "action_type": pl.String(), "ratio": pl.Float64(), "detail": pl.String(),
                "known_at": pl.Datetime("us", "UTC"), "naturaleza": pl.String(),
                "quality_flag": pl.String(), "valid_to": pl.Date()}
    )  # fmt: skip


def test_gbp_distribution_on_gbx_prices_is_converted() -> None:
    days = _bdays(date(2020, 1, 1), date(2020, 3, 31))
    reader = FramePitReader(
        {
            "price_daily": _prices(days, "GBX"),
            "corporate_action": _empty_actions(),
            "distribution": _divs([(date(2020, 2, 14), 1.0, "GBP")]),  # 1 £ = 100 p sobre 100 p
        }
    )
    out = dict(instrument_returns(reader, KNOWN, 1).rows())
    assert out[date(2020, 2, 1)] == pytest.approx(1.0)


def test_distribution_in_other_currency_is_refused() -> None:
    days = _bdays(date(2020, 1, 1), date(2020, 3, 31))
    reader = FramePitReader(
        {
            "price_daily": _prices(days),
            "corporate_action": _empty_actions(),
            "distribution": _divs([(date(2020, 2, 14), 1.0, "USD")]),
        }
    )
    with pytest.raises(ValueError, match="falta convertir"):
        instrument_returns(reader, KNOWN, 1)


def test_distributing_fund_years_without_distributions_have_no_return() -> None:
    """Un ETF de distribución sin cupones registrados en un tramo: esos meses no son fiables."""
    days = _bdays(date(2018, 1, 1), date(2021, 12, 31))
    reader = FramePitReader(
        {
            "price_daily": _prices(days),
            "corporate_action": _empty_actions(),
            "distribution": _divs(
                [(date(2021, 2, 15), 1.0, "EUR"), (date(2021, 8, 16), 1.0, "EUR")]
            ),
        }
    )
    months = instrument_returns(reader, KNOWN, 1)["month"].to_list()
    assert date(2018, 6, 1) not in months and date(2019, 6, 1) not in months
    assert date(2020, 6, 1) in months and date(2021, 6, 1) in months


def test_split_and_scrip_same_day_multiply() -> None:
    days = _bdays(date(2020, 1, 1), date(2020, 3, 31))
    ex = date(2020, 2, 14)
    prices = _prices(days).with_columns(
        pl.when(pl.col("valid_from") >= ex).then(100.0 / 2 / 1.25).otherwise(100.0).alias("close")
    )
    actions = _bt(
        [
            {
                "instrument_id": 1,
                "valid_from": ex,
                "ex_date": ex,
                "action_type": t,
                "ratio": r,
                "detail": None,
            }
            for t, r in (("split", 2.0), ("scrip", 1.25))
        ]
    )
    reader = FramePitReader({"price_daily": prices, "corporate_action": actions})
    out = dict(instrument_returns(reader, KNOWN, 1).rows())
    assert out[date(2020, 2, 1)] == pytest.approx(0.0)
