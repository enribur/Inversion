from datetime import UTC, datetime, time, timedelta

import polars as pl
import pytest

from inversion.core.timeutil import market_close_utc
from inversion.features.prices import adjusted_closes
from inversion.pit.api import FramePitReader, make_view
from inversion.testing.synthetic import START, business_days

DAYS = business_days(START, 600)


def _view(tables: dict[str, pl.DataFrame], as_of: datetime):  # type: ignore[no-untyped-def]
    return make_view(FramePitReader(tables), as_of, ["price_daily", "corporate_action"])


def test_split_known_before_as_of_is_applied(synthetic_tables: dict[str, pl.DataFrame]) -> None:
    as_of = market_close_utc(DAYS[450], time(18), "Europe/Madrid")
    px = adjusted_closes(_view(synthetic_tables, as_of), 1)
    ratio = (
        px.filter(pl.col("valid_from") == DAYS[400])["adj_close"][0]
        / px.filter(pl.col("valid_from") == DAYS[399])["adj_close"][0]
    )
    assert ratio == pytest.approx(1.0, abs=0.06)  # sin salto artificial del 50 %


def test_split_announced_late_is_not_applied_before_known(
    synthetic_tables: dict[str, pl.DataFrame],
) -> None:
    # El split del instrumento 2 (sesión 300) se conoce 5 días después de la fecha ex.
    as_of = market_close_utc(DAYS[301], time(18), "Europe/Madrid")
    px = adjusted_closes(_view(synthetic_tables, as_of), 2)
    jump = (
        px.filter(pl.col("valid_from") == DAYS[300])["adj_close"][0]
        / px.filter(pl.col("valid_from") == DAYS[299])["adj_close"][0]
    )
    assert jump < 0.5  # en esa fecha el mercado veía la caída bruta, no el ajuste

    later = as_of + timedelta(days=10)
    px_later = adjusted_closes(_view(synthetic_tables, later), 2)
    jump_later = (
        px_later.filter(pl.col("valid_from") == DAYS[300])["adj_close"][0]
        / (px_later.filter(pl.col("valid_from") == DAYS[299])["adj_close"][0])
    )
    assert jump_later == pytest.approx(1.0, abs=0.06)


def test_abstains_with_insufficient_history(synthetic_tables: dict[str, pl.DataFrame]) -> None:
    from inversion.features import registry

    defn = registry()["trailing_price_return_252d"]
    as_of = datetime.combine(DAYS[100], time(20), tzinfo=UTC)
    view = make_view(FramePitReader(synthetic_tables), as_of, defn.inputs)
    assert defn.fn(view, 1) is None
