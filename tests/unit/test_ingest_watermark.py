"""La ventana incremental de la ingesta no parte de fechas futuras (tercera revisión independiente
2026-12-16, 5): un dividendo anunciado con fecha ex dentro de meses, o una fecha absurda del
proveedor, dejaba sin descargar los dividendos intermedios."""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace

import sqlalchemy as sa

from inversion.db.schema import metadata
from inversion.ingest.runner import last_valid_from

TODAY = date(2026, 12, 16)


def _db(days: list[date]) -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    t = metadata.tables["distribution"]
    t.create(eng)
    required = {c.name for c in t.columns if not c.nullable and c.server_default is None
                and not c.primary_key}  # fmt: skip
    with eng.begin() as conn:
        for i, d in enumerate(days, 1):
            row: dict[str, object] = {"id": i}
            for name in required:
                col = t.c[name]
                py = col.type.python_type
                row[name] = (d if py is date else datetime(2026, 12, 2, tzinfo=UTC)
                             if py is datetime else 1 if py is int else 0.0 if py is float
                             else "x")  # fmt: skip
            row |= {"instrument_id": 1, "valid_from": d, "naturaleza": "hecho"}
            conn.execute(t.insert().values(**row))
    return eng


ADAPTER = SimpleNamespace(table="distribution", watermark_filter=lambda: {"instrument_id": 1})


def test_future_ex_dates_do_not_move_the_incremental_window() -> None:
    eng = _db([date(2026, 6, 1), date(2026, 12, 8), date(2027, 3, 15), date(2701, 1, 26)])
    with eng.connect() as conn:
        assert last_valid_from(conn, ADAPTER, TODAY) == date(2026, 12, 8)  # type: ignore[arg-type]
