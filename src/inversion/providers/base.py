"""Interfaz común de los adaptadores de datos (docs/plan_hito_0_3.md §2).

Un adaptador describe **un dataset** de una fuente (p. ej., el tipo de cambio EUR/USD del BCE) y
separa dos responsabilidades, que se testean por separado:

- `request(since)`: qué pedir (URL, parámetros, extensión del fichero raw). Sin red.
- `transform(content, ctx)`: función pura de los bytes raw a filas de la tabla destino, con
  `known_at`, `naturaleza` y `quality_flag` ya aplicados. Sin red ni base de datos.

El tipo de dato (precios, tipos de cambio, curvas, macro...) lo determina `table`. La descarga, el
guardado en raw, el manifiesto y la carga son comunes (`inversion.ingest.runner`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

import polars as pl


@dataclass(frozen=True)
class Request:
    url: str
    params: dict[str, str] = field(default_factory=dict)
    ext: str = "json"


@dataclass(frozen=True)
class RawContext:
    """Contexto de una descarga concreta, disponible al transformar."""

    downloaded_at: datetime
    raw_file_id: int | None


class DatasetAdapter(Protocol):
    @property
    def provider(self) -> str: ...

    @property
    def dataset(self) -> str: ...

    @property
    def table(self) -> str: ...

    def request(self, since: date | None) -> Request: ...

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame: ...

    def watermark_filter(self) -> dict[str, object]:
        """Filtro de entidad para calcular la última fecha cargada (ingesta incremental)."""
        ...
