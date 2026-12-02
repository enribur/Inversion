"""Ejecución de la ingesta de un dataset y reproceso desde raw.

Ingesta: última fecha cargada → petición (con ventana de correcciones) → raw + manifiesto →
transformación → carga bitemporal. El fichero raw y su fila de manifiesto se guardan aunque la
carga falle después, para poder reprocesar.

Reproceso: recorre el manifiesto del dataset en orden de llegada y vuelve a transformar y cargar.
Sobre una base vacía reconstruye exactamente las mismas versiones (criterio de cierre 4).
"""

from __future__ import annotations

from datetime import date, timedelta

import sqlalchemy as sa

from inversion.core.logging import get_logger
from inversion.db.schema import metadata
from inversion.ingest.load import LoadResult, load_bitemporal
from inversion.providers.base import DatasetAdapter, RawContext
from inversion.providers.http import HttpClient
from inversion.raw.manifest import iter_raw_files, register_raw_file
from inversion.raw.store import RawStore

log = get_logger(__name__)


def last_valid_from(conn: sa.Connection, adapter: DatasetAdapter) -> date | None:
    table = metadata.tables[adapter.table]
    stmt = sa.select(sa.func.max(table.c.valid_from)).where(
        *[table.c[col] == value for col, value in adapter.watermark_filter().items()]
    )
    result = conn.execute(stmt).scalar_one_or_none()
    return result if isinstance(result, date) else None


def ingest_dataset(
    adapter: DatasetAdapter,
    *,
    engine: sa.Engine,
    store: RawStore,
    client: HttpClient,
    correction_window_days: int,
    license: str | None,
    full: bool = False,
) -> LoadResult:
    """Ingesta incremental (o completa con `full=True`) de un dataset."""
    since: date | None = None
    if not full:
        with engine.connect() as conn:
            last = last_valid_from(conn, adapter)
        if last is not None:
            since = last - timedelta(days=correction_window_days)
    req = adapter.request(since)
    resp = client.get(req.url, req.params)
    ref = store.put(
        resp.content,
        provider=adapter.provider,
        dataset=adapter.dataset,
        ext=req.ext,
        endpoint=resp.url,
        params=resp.params,
        downloaded_at=resp.fetched_at,
        content_type=resp.content_type,
        http_status=resp.status,
        license=license,
    )
    with engine.begin() as conn:
        ref = register_raw_file(conn, ref)
    with engine.begin() as conn:
        df = adapter.transform(resp.content, RawContext(ref.downloaded_at, ref.raw_file_id))
        result = load_bitemporal(
            conn, adapter.table, df, fetched_at=ref.downloaded_at, raw_file_id=ref.raw_file_id
        )
    log.info(
        "ingesta",
        proveedor=adapter.provider,
        dataset=adapter.dataset,
        desde=str(since),
        recibidas=result.received,
        nuevas=result.inserted_new,
        sin_cambios=result.unchanged,
        correcciones=result.corrections,
    )
    return result


def replay_dataset(adapter: DatasetAdapter, *, engine: sa.Engine, store: RawStore) -> LoadResult:
    """Vuelve a cargar todo el raw del dataset, en orden de llegada."""
    total = LoadResult(adapter.table, 0, 0, 0, 0)
    with engine.connect() as conn:
        refs = list(iter_raw_files(conn, provider=adapter.provider, dataset=adapter.dataset))
    for ref in refs:
        content = store.read(ref)
        with engine.begin() as conn:
            df = adapter.transform(content, RawContext(ref.downloaded_at, ref.raw_file_id))
            total = total + load_bitemporal(
                conn, adapter.table, df, fetched_at=ref.downloaded_at, raw_file_id=ref.raw_file_id
            )
    return total
