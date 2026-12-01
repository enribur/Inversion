from __future__ import annotations

import polars as pl
import pytest

from inversion.testing.synthetic import make_tables


@pytest.fixture(scope="session")
def synthetic_tables() -> dict[str, pl.DataFrame]:
    return make_tables()
