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


# --- Auditoría 2026-12-02 ---------------------------------------------------------------------


def _feature(name: str, tables: dict[str, pl.DataFrame], as_of: datetime) -> float | None:
    from inversion.features import registry

    defn = registry()[name]
    return defn.fn(make_view(FramePitReader(tables), as_of, defn.inputs), 1)


def test_quarantine_rows_are_not_sessions(synthetic_tables: dict[str, pl.DataFrame]) -> None:
    """Las filas en cuarentena (relleno sin negociación) no cuentan como sesiones."""
    as_of = market_close_utc(DAYS[450], time(18), "Europe/Madrid")
    px = synthetic_tables["price_daily"]
    flagged = px.with_columns(
        pl.when((pl.col("instrument_id") == 1) & (pl.col("valid_from") > DAYS[300]))
        .then(pl.lit("cuarentena"))
        .otherwise(pl.col("quality_flag"))
        .alias("quality_flag")
    )
    tables = {**synthetic_tables, "price_daily": flagged}
    assert adjusted_closes(_view(tables, as_of), 1)["valid_from"].max() == DAYS[300]
    # El último precio válido tiene 150 sesiones de antigüedad: abstención.
    assert _feature("realized_vol_252d", tables, as_of) is None
    assert _feature("trailing_price_return_252d", tables, as_of) is None


def test_stale_prices_abstain(synthetic_tables: dict[str, pl.DataFrame]) -> None:
    """Un valor sin precios desde hace un año (deslistado) no tiene variables de tendencia."""
    fresh = market_close_utc(DAYS[450], time(18), "Europe/Madrid")
    assert _feature("realized_vol_252d", synthetic_tables, fresh) is not None
    px = synthetic_tables["price_daily"].filter(pl.col("valid_from") <= DAYS[450])
    tables = {**synthetic_tables, "price_daily": px}
    late = fresh + timedelta(days=60)
    assert _feature("realized_vol_252d", tables, late) is None
    assert _feature("trailing_price_return_252d", tables, late) is None


def test_scrip_dividend_is_adjusted(synthetic_tables: dict[str, pl.DataFrame]) -> None:
    """Las ampliaciones liberadas (scrip) se ajustan como el backtester: sin caída falsa."""
    ex = DAYS[420]
    px = synthetic_tables["price_daily"].with_columns(
        pl.when((pl.col("instrument_id") == 1) & (pl.col("valid_from") >= ex))
        .then(pl.col("close") * 23 / 24)
        .otherwise(pl.col("close"))
        .alias("close")
    )
    ca = synthetic_tables["corporate_action"]
    scrip = ca.head(1).with_columns(
        pl.lit(1).alias("instrument_id"),
        pl.lit(ex).alias("ex_date"),
        pl.lit("scrip").alias("action_type"),
        pl.lit(24 / 23).alias("ratio"),
        pl.lit(datetime.combine(ex, time(0), UTC)).alias("known_at"),
    )
    actions = pl.concat([ca, scrip.cast(dict(ca.schema))])
    tables = {**synthetic_tables, "price_daily": px, "corporate_action": actions}
    as_of = market_close_utc(DAYS[450], time(18), "Europe/Madrid")
    a = adjusted_closes(_view(tables, as_of), 1)
    b = adjusted_closes(_view(synthetic_tables, as_of), 1)
    jump = (
        a.filter(pl.col("valid_from") == ex)["adj_close"][0]
        / a.filter(pl.col("valid_from") == DAYS[419])["adj_close"][0]
    )
    ref = (
        b.filter(pl.col("valid_from") == ex)["adj_close"][0]
        / b.filter(pl.col("valid_from") == DAYS[419])["adj_close"][0]
    )
    assert jump == pytest.approx(ref)


def test_inflation_abstains_on_pit_aproximado() -> None:
    from datetime import date

    from inversion.features import registry

    def table(flag: str) -> pl.DataFrame:
        rows = []
        for n in range(24):
            y, m = divmod(2010 * 12 + n, 12)
            d = date(y, m + 1, 1)
            rows.append({
                "series_code": "HICP", "valid_from": d, "value": 100.0 + n, "unit": "I",
                "valid_to": None,
                "known_at": datetime.combine(d, time(0), UTC) + timedelta(days=45),
                "naturaleza": "hecho", "quality_flag": flag,
            })  # fmt: skip
        return pl.DataFrame(rows)

    defn = registry()["inflation_yoy_latest"]
    as_of = datetime(2012, 6, 1, tzinfo=UTC)
    ok = defn.fn(
        make_view(FramePitReader({"macro_observation": table("ok")}), as_of, defn.inputs), "HICP"
    )
    approx = defn.fn(
        make_view(
            FramePitReader({"macro_observation": table("pit_aproximado")}), as_of, defn.inputs
        ),
        "HICP",
    )
    assert ok is not None and approx is None
