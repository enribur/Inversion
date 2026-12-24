"""Definiciones de Dagster: un asset por dataset de cada fuente y sus programaciones.

Cada asset ejecuta la ingesta incremental de su dataset (`inversion.ingest.runner`). Los assets
son independientes: si uno falla, los demás se materializan igual (docs/diseno.md §11.3).

Arranque local (fuera de Docker):
    uv run dagster dev -m inversion.orchestration.definitions

Sin `from __future__ import annotations`: Dagster lee las anotaciones en tiempo de ejecución.
"""

import os
from collections.abc import Sequence
from datetime import datetime
from functools import cache
from zoneinfo import ZoneInfo

import dagster as dg
import sqlalchemy as sa

from inversion.core.config import data_dir
from inversion.ingest.eodhd_job import run_eodhd
from inversion.ingest.runner import already_complete, ingest_dataset
from inversion.orchestration import operacion as OP
from inversion.providers.base import DatasetAdapter
from inversion.providers.config import load_providers_config
from inversion.providers.ecb import EcbAdapter
from inversion.providers.http import HttpClient
from inversion.providers.registry import SOURCES, adapters_for, missing_key
from inversion.raw.store import RawStore

TZ = "Europe/Madrid"


class IngestResources(dg.ConfigurableResource):  # type: ignore[type-arg]
    """Conexión a la base de datos y raíz del almacén raw, resueltas desde el entorno."""

    database_url_env: str = "INVERSION_DATABASE_URL"

    def engine(self) -> sa.Engine:
        return _engine(self.database_url_env)

    def store(self) -> RawStore:
        return RawStore(data_dir() / "raw")


@cache
def _engine(env_var: str) -> sa.Engine:
    url = os.environ.get(env_var)
    if not url:
        raise RuntimeError(f"Define {env_var}")
    return sa.create_engine(url, pool_pre_ping=True)


def _asset_for(adapter: DatasetAdapter, group: str) -> dg.AssetsDefinition:
    @dg.asset(
        name=adapter.dataset,
        key_prefix=[adapter.provider],
        group_name=group,
        description=f"{adapter.provider}/{adapter.dataset} → {adapter.table}",
        kinds={"postgres"},
    )
    def _ingest(context: dg.AssetExecutionContext, ingest: IngestResources) -> dg.MaterializeResult:  # type: ignore[type-arg]
        providers = load_providers_config()
        if env := missing_key(adapter.provider, providers):
            raise dg.Failure(f"{adapter.provider}: falta la clave de API ({env}); se abstiene")
        if already_complete(ingest.engine(), adapter, datetime.now(ZoneInfo(TZ)).date()):
            context.log.info(f"{adapter.dataset}: cerrado y ya cargado; no se descarga")
            return dg.MaterializeResult(metadata={"tabla": adapter.table, "omitido": True})
        cfg = providers.get(adapter.provider)
        with HttpClient(cfg, user_agent=providers.user_agent) as client:
            result = ingest_dataset(
                adapter,
                engine=ingest.engine(),
                store=ingest.store(),
                client=client,
                correction_window_days=cfg.correction_window_days,
                license=cfg.license,
            )
        if result.corrections:
            context.log.warning(f"{result.corrections} correcciones de la fuente registradas")
        return dg.MaterializeResult(
            metadata={
                "tabla": adapter.table,
                "recibidas": result.received,
                "nuevas": result.inserted_new,
                "sin_cambios": result.unchanged,
                "correcciones": result.corrections,
            }
        )

    return _ingest


@dg.asset(
    name="diario",
    key_prefix=["eodhd"],
    group_name="eodhd",
    description=(
        "EODHD: listas de símbolos → maestro, precios, dividendos y splits de cada instrumento,"
        " historial de atributos e índices (docs/fuentes/eodhd.md)"
    ),
    kinds={"postgres"},
)
def eodhd_diario(
    context: dg.AssetExecutionContext, ingest: IngestResources
) -> dg.MaterializeResult:  # type: ignore[type-arg]
    providers = load_providers_config()
    if env := missing_key("eodhd", providers):
        raise dg.Failure(f"eodhd: falta la clave de API ({env}); se abstiene")
    cfg = providers.get("eodhd")
    with HttpClient(cfg, user_agent=providers.user_agent) as client:
        summary = run_eodhd(
            engine=ingest.engine(),
            store=ingest.store(),
            cfg=cfg,
            client=client,
            progress=context.log.info,
        )
    for failure in summary.failures[:20]:
        context.log.warning(failure)
    metadata: dict[str, int] = {"datasets": summary.datasets, "fallos": len(summary.failures)}
    for table, r in summary.totals.items():
        metadata[f"{table}_nuevas"] = r.inserted_new
        metadata[f"{table}_correcciones"] = r.corrections
    if summary.datasets and len(summary.failures) > 0.05 * summary.datasets:
        raise dg.Failure(f"eodhd: {len(summary.failures)} de {summary.datasets} datasets fallidos")
    return dg.MaterializeResult(metadata=metadata)


LONG_HISTORY = frozenset({"french", "aqr", "shiller", "jst"})


def _group(adapter: DatasetAdapter) -> str:
    if isinstance(adapter, EcbAdapter):
        return "ecb_fx" if adapter.kind == "fx" else "ecb_tipos_y_curvas"
    if adapter.provider == "fred":
        return "fred"
    if adapter.provider in LONG_HISTORY:
        return "series_largas"
    return "macro"


def build_assets() -> list[dg.AssetsDefinition]:
    providers = load_providers_config()
    assets = [_asset_for(a, _group(a)) for s in SOURCES for a in adapters_for(s, providers)]
    return [*assets, eodhd_diario]


def build_schedules(assets: Sequence[dg.AssetsDefinition]) -> list[dg.ScheduleDefinition]:
    """Horarios en días laborables, tras la hora de publicación de cada fuente (con margen)."""
    del assets  # las selecciones van por grupo
    plan = [
        # Tipos de cambio del BCE: publicados hacia las 16:00 CET.
        ("ecb_fx_diario", "ecb_fx", "30 17 * * 1-5"),
        # €STR (08:00 CET) y curvas (12:00 CET) del día hábil anterior.
        ("ecb_tipos_y_curvas_diario", "ecb_tipos_y_curvas", "30 13 * * 1-5"),
        # Eurostat (11:00 CET) e INE (09:00): estadísticas publicadas esa mañana.
        ("macro_diario", "macro", "30 12 * * 1-5"),
        # FRED/ALFRED: publicaciones de EE. UU. (08:30-10:00 ET) del día anterior, a primera hora.
        ("fred_diario", "fred", "0 7 * * 2-6"),
        # EODHD: cierres europeos (17:30 CET) con margen; unas 2-3 h de descarga.
        ("eodhd_diario", "eodhd", "0 23 * * 1-5"),
        # Series largas (French, AQR, Shiller, JST): actualizaciones mensuales o más espaciadas.
        ("series_largas_semanal", "series_largas", "0 9 * * 6"),
    ]
    paused = {f"{src}_diario" for src in ("fred", "eodhd") if missing_key(src)}
    return [
        dg.ScheduleDefinition(
            name=name,
            target=dg.AssetSelection.groups(group),
            cron_schedule=cron,
            execution_timezone=TZ,
            default_status=dg.DefaultScheduleStatus.STOPPED
            if name in paused
            else dg.DefaultScheduleStatus.RUNNING,
        )
        for name, group, cron in plan
    ]


_assets = build_assets()
_jobs = OP.build_jobs()
defs = dg.Definitions(
    assets=_assets,
    jobs=_jobs,
    schedules=[*build_schedules(_assets), *OP.build_schedules(_jobs)],
    sensors=[OP.fallo_de_trabajo],
    resources={"ingest": IngestResources()},
)
