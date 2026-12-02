"""Manifiesto del almacén raw (tabla `raw_file`).

Cada descarga es una fila, aunque el contenido coincida con una anterior (el fichero se comparte
por hash). Así se puede reprocesar el raw en el mismo orden en que llegó y reconstruir
exactamente las mismas versiones bitemporales.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace

import sqlalchemy as sa

from inversion.db.schema import raw_file
from inversion.raw.store import RawIntegrityError, RawRef, RawStore


def register_raw_file(conn: sa.Connection, ref: RawRef) -> RawRef:
    """Inserta la descarga en el manifiesto y devuelve la referencia con su `raw_file_id`."""
    stmt = (
        raw_file.insert()
        .values(
            provider=ref.provider,
            dataset=ref.dataset,
            endpoint=ref.endpoint,
            params=ref.params,
            downloaded_at=ref.downloaded_at,
            sha256=ref.sha256,
            path=ref.path,
            size_bytes=ref.size_bytes,
            content_type=ref.content_type,
            http_status=ref.http_status,
            license=ref.license,
            compression=ref.compression,
        )
        .returning(raw_file.c.id)
    )
    new_id = conn.execute(stmt).scalar_one()
    return replace(ref, raw_file_id=int(new_id))


def _row_to_ref(row: sa.RowMapping) -> RawRef:
    return RawRef(
        provider=row["provider"],
        dataset=row["dataset"],
        endpoint=row["endpoint"],
        params=dict(row["params"] or {}),
        downloaded_at=row["downloaded_at"],
        sha256=row["sha256"],
        path=row["path"],
        size_bytes=row["size_bytes"],
        content_type=row["content_type"],
        http_status=row["http_status"],
        license=row["license"],
        compression=row["compression"],
        raw_file_id=row["id"],
    )


def iter_raw_files(
    conn: sa.Connection, *, provider: str | None = None, dataset: str | None = None
) -> Iterator[RawRef]:
    """Descargas en orden de llegada (`downloaded_at`, `id`)."""
    stmt = sa.select(raw_file)
    if provider is not None:
        stmt = stmt.where(raw_file.c.provider == provider)
    if dataset is not None:
        stmt = stmt.where(raw_file.c.dataset == dataset)
    stmt = stmt.order_by(raw_file.c.downloaded_at, raw_file.c.id)
    for row in conn.execute(stmt).mappings():
        yield _row_to_ref(row)


@dataclass(frozen=True)
class VerifyReport:
    checked: int
    problems: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.problems


def verify_raw(conn: sa.Connection, store: RawStore) -> VerifyReport:
    """Recalcula el hash de cada fichero del manifiesto; informa de alterados o perdidos."""
    problems: list[str] = []
    checked = 0
    seen: set[str] = set()
    for ref in iter_raw_files(conn):
        if ref.path in seen:
            continue
        seen.add(ref.path)
        checked += 1
        try:
            store.read(ref)
        except FileNotFoundError:
            problems.append(f"perdido: {ref.path}")
        except RawIntegrityError as exc:
            problems.append(str(exc))
    return VerifyReport(checked=checked, problems=tuple(problems))
