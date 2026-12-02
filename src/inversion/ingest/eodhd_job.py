"""Ingesta de EODHD en pasos (hito 0.3f; ver docs/fuentes/eodhd.md).

1. **Listados**: listas de símbolos (activos y deslistados) de cada bolsa → maestro de instrumentos.
2. **Instrumentos**: precios, dividendos y splits de cada instrumento del maestro. Sus adaptadores
   se construyen desde la base de datos (necesitan el `instrument_id`). En la ingesta diaria se
   saltan los deslistados que ya tienen precios: no van a cambiar.
3. **Historial de atributos**: versión histórica y de cierre (`derive_listing_history`).
4. **Índices**: niveles de los índices configurados.

Un dataset que falla no detiene los demás (docs/diseno.md §11.3): se cuenta y se informa.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Literal

import sqlalchemy as sa

from inversion.core.logging import get_logger
from inversion.db.schema import instrument_attribute_history, price_daily
from inversion.ingest.known_at import EXCHANGES
from inversion.ingest.listings import derive_listing_history, provider_instruments
from inversion.ingest.load import LoadResult
from inversion.ingest.runner import ingest_dataset, replay_dataset
from inversion.providers.base import DatasetAdapter
from inversion.providers.config import ProviderConfig
from inversion.providers.eodhd import (
    PROVIDER,
    EodhdDividendAdapter,
    EodhdPriceAdapter,
    EodhdSplitAdapter,
    index_adapters,
    listing_adapters,
)
from inversion.providers.http import HttpClient, ProviderHTTPError
from inversion.raw.store import RawStore

log = get_logger(__name__)
Stage = Literal["listados", "instrumentos", "indices"]
STAGES: tuple[Stage, ...] = ("listados", "instrumentos", "indices")
DEFAULT_WORKERS = 6  # con min_interval_s = 0,1: ≤ 600 llamadas/min (límite de EODHD: 1.000)


@dataclass
class EodhdSummary:
    datasets: int = 0
    failures: list[str] = field(default_factory=list)
    totals: dict[str, LoadResult] = field(default_factory=dict)
    skipped_no_currency: int = 0
    derived: dict[str, int] = field(default_factory=dict)

    def add(self, result: LoadResult) -> None:
        self.datasets += 1
        prev = self.totals.get(result.table)
        self.totals[result.table] = result if prev is None else prev + result


def instrument_adapters(
    conn: sa.Connection,
    base_url: str,
    api_key: str | None,
    *,
    full: bool,
    symbols: Sequence[str] | None = None,
) -> tuple[list[DatasetAdapter], int]:
    """Adaptadores de precios, dividendos y splits de los instrumentos del maestro."""
    known = provider_instruments(conn, PROVIDER)
    if symbols is not None:
        known = {s: i for s, i in known.items() if s in set(symbols)}
    a = instrument_attribute_history
    latest: dict[int, tuple[str | None, str | None]] = {}
    for iid, currency, status in conn.execute(
        sa.select(a.c.instrument_id, a.c.currency, a.c.listing_status)
        .where(a.c.source == PROVIDER, a.c.quality_flag == "ok")
        .order_by(a.c.known_at, a.c.id)
    ):
        latest[iid] = (currency, status)
    with_prices = set(
        conn.execute(
            sa.select(price_daily.c.instrument_id)
            .where(price_daily.c.source == PROVIDER)
            .distinct()
        ).scalars()
    )
    adapters: list[DatasetAdapter] = []
    no_currency = 0
    for symbol, iid in sorted(known.items()):
        currency, status = latest.get(iid, (None, None))
        if not full and status == "deslistado" and iid in with_prices:
            continue
        if not currency:
            no_currency += 1  # sin moneda no se puede guardar un precio: se abstiene
            continue
        exchange = EXCHANGES[symbol.rsplit(".", 1)[1]]
        adapters += [
            EodhdPriceAdapter(symbol, iid, exchange, currency, base_url, api_key),
            EodhdDividendAdapter(symbol, iid, exchange, currency, base_url, api_key),
            EodhdSplitAdapter(symbol, iid, exchange, base_url, api_key),
        ]
    return adapters, no_currency


def _api_key(cfg: ProviderConfig, replay: bool) -> str | None:
    return None if replay else cfg.api_key()


def run_eodhd(
    *,
    engine: sa.Engine,
    store: RawStore,
    cfg: ProviderConfig,
    client: HttpClient | None,
    full: bool = False,
    replay: bool = False,
    stages: Sequence[Stage] = STAGES,
    symbols: Sequence[str] | None = None,
    progress: Callable[[str], None] | None = None,
    workers: int = DEFAULT_WORKERS,
) -> EodhdSummary:
    """Ejecuta los pasos pedidos. `client` puede ser None solo en reproceso (`replay=True`)."""
    if not replay and client is None:
        raise ValueError("la ingesta necesita un cliente HTTP")
    key = _api_key(cfg, replay)
    summary = EodhdSummary()
    lock = threading.Lock()

    def run(adapter: DatasetAdapter) -> None:
        try:
            if replay:
                result = replay_dataset(adapter, engine=engine, store=store)
            else:
                assert client is not None
                result = ingest_dataset(
                    adapter,
                    engine=engine,
                    store=store,
                    client=client,
                    correction_window_days=cfg.correction_window_days,
                    license=cfg.license,
                    full=full,
                )
        except (ProviderHTTPError, ValueError) as exc:
            with lock:
                summary.failures.append(f"{adapter.dataset}: {exc}")
            log.warning(
                "dataset fallido", proveedor=PROVIDER, dataset=adapter.dataset, error=str(exc)
            )
            return
        with lock:
            summary.add(result)

    if "listados" in stages:
        for listing in listing_adapters(cfg.base_url, key):
            run(listing)
    if "instrumentos" in stages:
        with engine.connect() as conn:
            adapters, summary.skipped_no_currency = instrument_adapters(
                conn, cfg.base_url, key, full=full, symbols=symbols
            )
        # En paralelo: la espera de red domina. El cliente HTTP reparte los turnos entre hilos
        # (intervalo mínimo global) y cada carga se serializa por tabla con un bloqueo consultivo.
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for n, _ in enumerate(pool.map(run, adapters), start=1):
                if progress and n % 900 == 0:
                    progress(
                        f"instrumentos: {n}/{len(adapters)} datasets,"
                        f" {len(summary.failures)} fallos"
                    )
        with engine.begin() as conn:
            summary.derived = derive_listing_history(conn, PROVIDER)
    if "indices" in stages:
        for index in index_adapters(cfg.base_url, key):
            run(index)
    return summary
