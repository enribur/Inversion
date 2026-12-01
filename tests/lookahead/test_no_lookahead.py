"""Test de no-lookahead generado para CADA variable registrada (CLAUDE.md)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from inversion.features import registry
from inversion.features.registry import FeatureDef
from inversion.pit.api import PitView
from inversion.pit.lookahead import check_feature
from inversion.testing.synthetic import entities_for, make_tables

TABLES = make_tables()
FEATURES = sorted(registry().values(), key=lambda d: d.name)
AS_OF = st.datetimes(
    min_value=datetime(2020, 6, 1),  # noqa: DTZ001
    max_value=datetime(2022, 6, 30),  # noqa: DTZ001
).map(lambda d: d.replace(tzinfo=UTC))


def test_registry_not_empty() -> None:
    assert FEATURES, "no hay variables registradas"


@pytest.mark.parametrize("defn", FEATURES, ids=lambda d: d.name)
@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(as_of=AS_OF)
def test_feature_has_no_lookahead(defn: FeatureDef, as_of: datetime) -> None:
    for entity in entities_for(defn.entity_kind):
        result = check_feature(defn, TABLES, as_of, entity)
        assert result.ok, result


def test_harness_detects_a_leaky_feature() -> None:
    """Meta-test: una variable que se salta la API PIT debe ser detectada."""

    def leaky(view: PitView, instrument_id: int) -> float | None:
        far_future = view.as_of + timedelta(days=3650)
        px = view.reader.read("price_daily", far_future, filters={"instrument_id": instrument_id})
        return float(px["close"].sum())

    defn = FeatureDef("leaky", leaky, frozenset({"price_daily"}), "instrument_id", "test")
    as_of = datetime(2021, 1, 4, tzinfo=UTC)
    assert not check_feature(defn, TABLES, as_of, 1).ok


def test_poisoning_changes_future_rows_only() -> None:
    from inversion.pit.lookahead import POISON_VALUE, poison

    as_of = datetime(2021, 1, 4, tzinfo=UTC)
    poisoned = poison(TABLES, as_of)["price_daily"]
    past = poisoned.filter(pl.col("known_at") <= as_of)
    future = poisoned.filter(pl.col("known_at") > as_of)
    assert (past["close"] != POISON_VALUE).all()
    assert (future["close"] == POISON_VALUE).all()
