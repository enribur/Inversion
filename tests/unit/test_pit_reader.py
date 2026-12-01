from datetime import UTC, date, datetime

import polars as pl
import pytest

from inversion.pit.api import (
    AmbiguousVersionError,
    FramePitReader,
    UndeclaredInputError,
    make_view,
)


def _fx(rows: list[tuple[str, date, float, datetime]]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "pair": [r[0] for r in rows],
            "valid_from": [r[1] for r in rows],
            "rate": [r[2] for r in rows],
            "known_at": [r[3] for r in rows],
            "valid_to": [None] * len(rows),
            "naturaleza": ["hecho"] * len(rows),
            "quality_flag": ["ok"] * len(rows),
        }
    )


D = date(2024, 3, 1)
T0 = datetime(2024, 3, 1, 15, tzinfo=UTC)
T1 = datetime(2024, 3, 10, 9, tzinfo=UTC)


def test_returns_latest_known_version_only() -> None:
    reader = FramePitReader(
        {"fx_rate_daily": _fx([("EURUSD", D, 1.08, T0), ("EURUSD", D, 1.09, T1)])}
    )
    before = reader.read("fx_rate_daily", datetime(2024, 3, 5, tzinfo=UTC))
    after = reader.read("fx_rate_daily", datetime(2024, 3, 11, tzinfo=UTC))
    assert before["rate"].to_list() == [1.08]
    assert after["rate"].to_list() == [1.09]


def test_excludes_unknown_facts() -> None:
    reader = FramePitReader({"fx_rate_daily": _fx([("EURUSD", D, 1.08, T0)])})
    assert reader.read("fx_rate_daily", datetime(2024, 3, 1, 14, tzinfo=UTC)).is_empty()


def test_ambiguous_versions_raise() -> None:
    reader = FramePitReader(
        {"fx_rate_daily": _fx([("EURUSD", D, 1.08, T0), ("EURUSD", D, 1.07, T0)])}
    )
    with pytest.raises(AmbiguousVersionError):
        reader.read("fx_rate_daily", T1)


def test_naive_as_of_rejected() -> None:
    reader = FramePitReader({"fx_rate_daily": _fx([("EURUSD", D, 1.08, T0)])})
    with pytest.raises(ValueError):
        reader.read("fx_rate_daily", datetime(2024, 3, 5))  # noqa: DTZ001


def test_filters_and_valid_range() -> None:
    rows = [("EURUSD", date(2024, 3, d), 1.0 + d / 100, T0.replace(day=d)) for d in range(1, 6)]
    rows.append(("EURGBP", D, 0.85, T0))
    reader = FramePitReader({"fx_rate_daily": _fx(rows)})
    out = reader.read(
        "fx_rate_daily",
        T1,
        filters={"pair": "EURUSD"},
        valid_from_min=date(2024, 3, 2),
        valid_from_max=date(2024, 3, 4),
    )
    assert out["valid_from"].to_list() == [date(2024, 3, d) for d in (2, 3, 4)]


def test_view_blocks_undeclared_tables() -> None:
    reader = FramePitReader({"fx_rate_daily": _fx([("EURUSD", D, 1.08, T0)])})
    view = make_view(reader, T1, ["price_daily"])
    with pytest.raises(UndeclaredInputError):
        view.read("fx_rate_daily")
