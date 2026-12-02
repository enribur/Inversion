"""Calendario TARGET (días hábiles del Eurosistema), usado en las reglas de `known_at` del BCE.

Días de cierre desde 2002: sábados, domingos, 1 de enero, Viernes Santo, Lunes de Pascua,
1 de mayo, 25 y 26 de diciembre. Antes de 2002 el calendario tuvo días de cierre adicionales
(p. ej., 31 de diciembre de 1999-2001): las funciones rechazan esas fechas en lugar de arriesgar
un día hábil falso, que adelantaría un `known_at` (lookahead).
"""

from __future__ import annotations

from datetime import date, timedelta

FIRST_SUPPORTED = date(2002, 1, 1)


class UnsupportedCalendarDateError(ValueError):
    """Fecha anterior a la que cubre el calendario implementado."""


def easter_sunday(year: int) -> date:
    """Domingo de Pascua (algoritmo anónimo gregoriano)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def target_holidays(year: int) -> frozenset[date]:
    if year < FIRST_SUPPORTED.year:
        raise UnsupportedCalendarDateError(
            f"calendario TARGET no implementado antes de 2002: {year}"
        )
    easter = easter_sunday(year)
    return frozenset(
        {
            date(year, 1, 1),
            easter - timedelta(days=2),
            easter + timedelta(days=1),
            date(year, 5, 1),
            date(year, 12, 25),
            date(year, 12, 26),
        }
    )


def is_target_business_day(day: date) -> bool:
    if day < FIRST_SUPPORTED:
        raise UnsupportedCalendarDateError(
            f"calendario TARGET no implementado antes de 2002: {day}"
        )
    return day.weekday() < 5 and day not in target_holidays(day.year)


def next_target_business_day(day: date, n: int = 1) -> date:
    """El n-ésimo día hábil TARGET estrictamente posterior a `day`."""
    if n < 1:
        raise ValueError("n debe ser >= 1")
    current = day
    found = 0
    while found < n:
        current += timedelta(days=1)
        if is_target_business_day(current):
            found += 1
    return current
