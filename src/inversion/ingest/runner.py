"""Ejecución de la ingesta de un dataset y reproceso desde raw.

Ingesta: última fecha cargada → petición (con ventana de correcciones) → raw + manifiesto →
transformación → carga bitemporal. El fichero raw y su fila de manifiesto se guardan aunque la
carga falle después, para poder reprocesar.

Reproceso: recorre el manifiesto del dataset en orden de llegada y vuelve a transformar y cargar.
Sobre una base vacía reconstruye exactamente las mismas versiones (criterio de cierre 4).

Fuentes sin vintages (`approximate_history = True`, p. ej., Eurostat o INE): mientras la serie
está vacía, la primera carga usa la regla conservadora del adaptador y queda `pit_aproximado`.
Después, un dato nuevo o corregido se conoce, como muy tarde, cuando se descarga: su `known_at`
es el instante de descarga (cota superior exacta) y la marca es `ok`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import polars as pl
import sqlalchemy as sa

from inversion.core.enums import QualityFlag
from inversion.core.logging import get_logger
from inversion.db.schema import metadata
from inversion.ingest.load import LoadResult, load_bitemporal, load_vintages
from inversion.ingest.periods import HISTORY_NOTE
from inversion.providers.base import DatasetAdapter, RawContext
from inversion.providers.http import HttpClient
from inversion.raw.manifest import iter_raw_files, register_raw_file
from inversion.raw.store import RawStore

log = get_logger(__name__)


def last_valid_from(conn: sa.Connection, adapter: DatasetAdapter,
                    today: date | None = None) -> date | None:  # fmt: skip
    """Último dato ya guardado, sin contar fechas futuras: un dividendo anunciado con fecha ex
    dentro de meses (o una fecha absurda del proveedor, como una del año 2701) dejaba la ventana
    incremental en el futuro y los dividendos intermedios no se descargaban nunca (tercera
    revisión independiente 2026-12-16, 5)."""
    table = metadata.tables[adapter.table]
    stmt = sa.select(sa.func.max(table.c.valid_from)).where(
        *[table.c[col] == value for col, value in adapter.watermark_filter().items()],
        table.c.valid_from <= (today or datetime.now(UTC).date()),
    )
    result = conn.execute(stmt).scalar_one_or_none()
    return result if isinstance(result, date) else None


def already_complete(engine: sa.Engine, adapter: DatasetAdapter, today: date) -> bool:
    """¿Es un dataset cerrado (`closed`, p. ej., la lista del ITF de un ejercicio terminado) que ya
    está cargado? No hace falta volver a descargarlo a diario: un corte de la fuente (archive.org,
    HTTP 503 el 2026-12-24) daba una alerta urgente sin que faltara ningún dato. Sin datos
    guardados se descarga siempre."""
    closed = getattr(adapter, "closed", None)
    if closed is None or not closed(today):
        return False
    with engine.connect() as conn:
        return last_valid_from(conn, adapter, today) is not None


def apply_history_mode(
    conn: sa.Connection, adapter: DatasetAdapter, df: pl.DataFrame, fetched_at: datetime
) -> pl.DataFrame:
    """Ajusta known_at y calidad en fuentes sin vintages cuando la serie ya tiene datos."""
    if df.is_empty() or not getattr(adapter, "approximate_history", False):
        return df
    if last_valid_from(conn, adapter) is None:
        return df  # carga histórica: regla conservadora y `pit_aproximado`
    approx = pl.col("quality_flag") == QualityFlag.PIT_APROXIMADO.value
    note = (
        pl.col("quality_note")
        .str.replace(f"; {HISTORY_NOTE}", "", literal=True)
        .str.replace(HISTORY_NOTE, "", literal=True)
    )
    return df.with_columns(
        pl.lit(fetched_at).cast(pl.Datetime("us", "UTC")).alias("known_at"),
        pl.when(approx)
        .then(pl.lit(QualityFlag.OK.value))
        .otherwise(pl.col("quality_flag"))
        .alias("quality_flag"),
        pl.when(note == "")
        .then(pl.lit(None, dtype=pl.String))
        .otherwise(note)
        .alias("quality_note"),
    )


def _load(
    conn: sa.Connection,
    adapter: DatasetAdapter,
    df: pl.DataFrame,
    fetched_at: datetime,
    raw_file_id: int | None,
) -> LoadResult:
    custom = getattr(adapter, "load", None)
    if custom is not None:
        # Datasets que no son una tabla bitemporal simple (p. ej., listas de símbolos → maestro).
        result: LoadResult = custom(conn, df, fetched_at=fetched_at, raw_file_id=raw_file_id)
        return result
    if getattr(adapter, "vintages", False):
        return load_vintages(
            conn, adapter.table, df, fetched_at=fetched_at, raw_file_id=raw_file_id
        )
    df = apply_history_mode(conn, adapter, df, fetched_at)
    return load_bitemporal(conn, adapter.table, df, fetched_at=fetched_at, raw_file_id=raw_file_id)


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
    if not full and getattr(adapter, "incremental", True):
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
        result = _load(conn, adapter, df, ref.downloaded_at, ref.raw_file_id)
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
            total = total + _load(conn, adapter, df, ref.downloaded_at, ref.raw_file_id)
    return total
