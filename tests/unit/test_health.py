"""Salud de la máquina (hito 3.0): umbrales de disco y aviso de MLflow caído, una vez."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import sqlalchemy as sa

from inversion.db import schema as S
from inversion.ops import health as HL

GB = HL.GB


@pytest.mark.parametrize(
    ("total", "free", "level"),
    [(1000 * GB, 500 * GB, None), (1000 * GB, 100 * GB, "aviso"), (100 * GB, 15 * GB, "aviso"),
     (1000 * GB, 40 * GB, "urgente"), (60 * GB, 4 * GB, "urgente"), (0, 0, "urgente")],
)  # fmt: skip
def test_disk_levels(total: int, free: int, level: str | None) -> None:
    assert HL.Disk("d", "/", total, free).level == level


def test_unmounted_disks_are_skipped() -> None:
    def usage(path: str) -> tuple[int, int, int]:
        if path == "/x":
            raise FileNotFoundError(path)
        return (100 * GB, 50 * GB, 50 * GB)

    assert [d.label for d in HL.measure([("a", "/x"), ("b", "/y")], usage)] == ["b"]


def test_backup_disk_only_when_configured() -> None:
    assert [lb for lb, _ in HL.default_disks({})] == ["disco del Mac (datos)", "disco de Docker"]
    last = HL.default_disks({"INVERSION_BACKUP_DIR": "/Volumes/c"})[-1]
    assert last == ("disco de copias", "/Volumes/c")


def test_alerts_once_per_problem() -> None:
    eng = sa.create_engine("sqlite://")

    @sa.event.listens_for(eng, "connect")
    def _fns(dbapi_conn, _rec):  # type: ignore[no-untyped-def]
        dbapi_conn.create_function("pg_database_size", 1, lambda _n: 2 * GB)
        dbapi_conn.create_function("current_database", 0, lambda: "x")

    S.alert.create(eng)
    now = datetime(2026, 12, 18, 5, tzinfo=UTC)
    disks = [HL.Disk("disco de copias", "/c", 1000 * GB, 30 * GB), HL.Disk("Mac", "/", 1000 * GB,
                                                                          600 * GB)]  # fmt: skip
    text = HL.check(eng, now, disks, mlflow=lambda: False)
    HL.check(eng, now, disks, mlflow=lambda: False)
    assert "MLflow: NO responde" in text and "base de datos: 2.0 GB" in text
    with eng.connect() as conn:
        rows = conn.execute(sa.select(S.alert.c.level, S.alert.c.kind)).all()
    assert sorted(rows) == [("aviso", "servicio_caido"), ("urgente", "disco")]
