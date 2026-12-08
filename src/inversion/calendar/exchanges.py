"""Calendario de sesiones de XETRA y de la Bolsa de Madrid (auditoría 2026-12-04, hallazgo C1).

El circuito de envío no puede deducir las sesiones de los días que ya tienen precio: por la mañana
del día de envío aún no existe la barra de hoy, ni las de los días siguientes (el plazo GTD). Las
dos bolsas cierran, desde 2002, los días de cierre de TARGET (sábados, domingos, 1 de enero, Viernes
Santo, Lunes de Pascua, 1 de mayo, 25 y 26 de diciembre). XETRA cierra además el 24 y el 31 de
diciembre y Madrid abre media sesión: el calendario del sistema es el de Madrid (contiene al de
XETRA), como el del motor, que cuenta sesiones con cualquier barra. Contrastado con los días con
precio de los ETF del sistema en 2010-2026: ningún día con precio queda fuera salvo un precio del
oro el 25-12-2015 (anomalía de datos), y solo cuatro sesiones del calendario no tienen precio en
ninguna bolsa: el 24 y el 31 de diciembre de 2010 y de 2021, que se declaran cerrados abajo.
"""

from __future__ import annotations

from datetime import date, timedelta

from inversion.calendar.target import FIRST_SUPPORTED, UnsupportedCalendarDateError, target_holidays

# Cierres observados fuera de la regla (sin precio en ninguna de las dos bolsas).
CLOSED = frozenset({date(2010, 12, 24), date(2010, 12, 31), date(2021, 12, 24), date(2021, 12, 31)})


def is_session(day: date) -> bool:
    """¿Hay sesión en alguna de las dos bolsas (Madrid abre el 24 y el 31 de diciembre)?"""
    if day < FIRST_SUPPORTED:
        raise UnsupportedCalendarDateError(
            f"calendario de bolsas no implementado antes de 2002: {day}"
        )
    return day.weekday() < 5 and day not in target_holidays(day.year) and day not in CLOSED


def sessions_between(start: date, end: date) -> list[date]:
    """Sesiones en [start, end]."""
    out, d = [], start
    while d <= end:
        if is_session(d):
            out.append(d)
        d += timedelta(days=1)
    return out


# XETRA cierra además el 24 y el 31 de diciembre, en los que Madrid abre media sesión. Contrastado
# en la base (2026-12-08): ningún ETF de XETRA del sistema tiene precio esos días en 2010-2026;
# LYXIB (Madrid), sí.
XETRA_EXTRA_CLOSED = frozenset({(12, 24), (12, 31)})
EXCHANGES = ("XETRA", "MC")


def exchange_sessions(exchange: str, start: date, end: date) -> list[date]:
    """Sesiones de una bolsa en [start, end], según su calendario publicado (conocido de antemano:
    se puede usar en una decisión sin mirar al futuro, a diferencia de los días con precio)."""
    if exchange not in EXCHANGES:
        raise ValueError(f"bolsa sin calendario: {exchange}")
    days = sessions_between(start, end)
    if exchange == "XETRA":
        days = [d for d in days if (d.month, d.day) not in XETRA_EXTRA_CLOSED]
    return days


def nth_session_after(day: date, n: int) -> date:
    """La n-ésima sesión estrictamente posterior a `day` (n ≥ 1)."""
    if n < 1:
        raise ValueError("n debe ser >= 1")
    d, found = day, 0
    while found < n:
        d += timedelta(days=1)
        if is_session(d):
            found += 1
    return d


def sessions_since(start: date, end: date) -> int:
    """Sesiones en (start, end]: cuántas han pasado desde `start` hasta `end` incluido."""
    return len(sessions_between(start + timedelta(days=1), end)) if end > start else 0


def previous_session(day: date) -> date:
    """La última sesión ANTERIOR a `day` (estricta)."""
    d = day - timedelta(days=1)
    while not is_session(d):
        d -= timedelta(days=1)
    return d
