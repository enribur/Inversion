"""Un solo proceso a la vez con la cuenta paper (auditoría 2026-12-08, O2): el bloqueo consultivo
de PostgreSQL impide que dos envíos coincidan."""

from __future__ import annotations

import os

import pytest
import sqlalchemy as sa

from inversion.runtime.ibkr_paper import exclusive

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]


def test_a_second_process_does_not_get_the_paper_account_while_the_first_holds_it() -> None:
    assert URL
    a, b = sa.create_engine(URL), sa.create_engine(URL)
    try:
        with exclusive(a) as first:
            assert first
            with exclusive(b) as second:
                assert not second  # otro proceso (otra conexión): espera su turno
        with exclusive(b) as again:
            assert again  # liberado al terminar el primero
    finally:
        a.dispose()
        b.dispose()
