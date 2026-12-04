"""Calendario de sesiones del circuito de envío (auditoría 2026-12-04, C1)."""

from __future__ import annotations

from datetime import date

import pytest

from inversion.calendar.exchanges import (
    is_session,
    nth_session_after,
    sessions_between,
    sessions_since,
)
from inversion.calendar.target import UnsupportedCalendarDateError


def test_closures_of_both_exchanges() -> None:
    for d in (date(2027, 1, 1), date(2027, 3, 26), date(2027, 3, 29), date(2027, 5, 1),
              date(2027, 12, 25), date(2027, 12, 26), date(2027, 1, 2)):  # fmt: skip
        assert not is_session(d), d
    assert is_session(date(2027, 12, 24))  # Madrid abre media sesión
    assert not is_session(date(2021, 12, 31))  # cierre observado (sin precios en ninguna bolsa)
    with pytest.raises(UnsupportedCalendarDateError):
        is_session(date(2001, 6, 1))


def test_counting_does_not_need_prices() -> None:
    # Jueves Santo 2027-03-25 → la quinta sesión salta el Viernes Santo y el Lunes de Pascua.
    assert nth_session_after(date(2027, 3, 25), 1) == date(2027, 3, 30)
    assert nth_session_after(date(2027, 3, 25), 5) == date(2027, 4, 5)
    assert sessions_since(date(2027, 3, 25), date(2027, 3, 30)) == 1
    assert sessions_since(date(2027, 3, 30), date(2027, 3, 30)) == 0
    assert len(sessions_between(date(2027, 3, 22), date(2027, 4, 2))) == 8
