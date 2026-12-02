"""Definiciones de Dagster: un asset por dataset de cada fuente y sus programaciones.

Cada asset ejecuta la ingesta incremental de su dataset (`inversion.ingest.runner`). Los assets
son independientes: si uno falla, los demás se materializan igual (docs/diseno.md §11.3).

Arranque local (fuera de Docker):
    uv run dagster dev -m inversion.orchestration.definitions

Sin `from __future__ import annotations`: Dagster lee las anotaciones en tiempo de ejecución.
"""

import os
from collections.abc import Sequence
from functools import cache

import dagster as dg
import sqlalchemy as sa

from inversion.core.config import data_dir
from inversion.ingest.runner import ingest_dataset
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


def _group(adapter: DatasetAdapter) -> str:
    if isinstance(adapter, EcbAdapter):
        return "ecb_fx" if adapter.kind == "fx" else "ecb_tipos_y_curvas"
    if adapter.provider == "fred":
        return "fred"
    return "macro"


def build_assets() -> list[dg.AssetsDefinition]:
    providers = load_providers_config()
    return [_asset_for(a, _group(a)) for s in SOURCES for a in adapters_for(s, providers)]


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
    ]
    paused = {"fred_diario"} if missing_key("fred") else set()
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
defs = dg.Definitions(
    assets=_assets,
    schedules=build_schedules(_assets),
    resources={"ingest": IngestResources()},
)
