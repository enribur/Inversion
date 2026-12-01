"""Utilidades de tiempo.

Todos los instantes del sistema son conscientes de zona horaria y se guardan en UTC.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo


class NaiveDatetimeError(ValueError):
    """Se recibió un datetime sin zona horaria: ambiguo y prohibido en datos point-in-time."""


def ensure_utc(value: datetime) -> datetime:
    """Devuelve `value` en UTC. Rechaza datetimes sin zona horaria."""
    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        raise NaiveDatetimeError(f"datetime sin zona horaria: {value!r}")
    return value.astimezone(UTC)


def market_close_utc(day: date, close_local: time, tz: str) -> datetime:
    """Instante UTC del cierre de un mercado en un día dado (p. ej., 17:30 Europe/Madrid)."""
    return datetime.combine(day, close_local, tzinfo=ZoneInfo(tz)).astimezone(UTC)
