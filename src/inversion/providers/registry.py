"""Registro de adaptadores por fuente: lo usan la línea de comandos y Dagster."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from inversion.providers.base import DatasetAdapter
from inversion.providers.config import ProvidersConfig, load_providers_config
from inversion.providers.ecb import ecb_adapters
from inversion.providers.eurostat import eurostat_adapters
from inversion.providers.ine import ine_adapters

_BUILDERS: dict[str, Callable[[str], Sequence[DatasetAdapter]]] = {
    "ecb": ecb_adapters,
    "eurostat": eurostat_adapters,
    "ine": ine_adapters,
}
SOURCES: tuple[str, ...] = tuple(_BUILDERS)


def adapters_for(source: str, providers: ProvidersConfig | None = None) -> list[DatasetAdapter]:
    providers = providers or load_providers_config()
    return list(_BUILDERS[source](providers.get(source).base_url))
