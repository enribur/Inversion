"""Registro de adaptadores por fuente: lo usan la línea de comandos y Dagster."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from inversion.providers.aeat import aeat_adapters
from inversion.providers.base import DatasetAdapter
from inversion.providers.bde import bde_adapters
from inversion.providers.bundesbank import bundesbank_adapters
from inversion.providers.config import (
    MissingApiKeyError,
    ProviderConfig,
    ProvidersConfig,
    load_providers_config,
)
from inversion.providers.ecb import ecb_adapters
from inversion.providers.eurostat import eurostat_adapters
from inversion.providers.fred import fred_adapters
from inversion.providers.ine import ine_adapters
from inversion.providers.longhist import (
    AqrTsmomAdapter,
    JstAdapter,
    ShillerAdapter,
    french_adapters,
)


def _fred(cfg: ProviderConfig) -> Sequence[DatasetAdapter]:
    try:
        key: str | None = cfg.api_key()
    except MissingApiKeyError:
        key = None  # el reproceso desde raw no necesita clave; la ingesta la exige (missing_key)
    return fred_adapters(cfg.base_url, api_key=key)


_BUILDERS: dict[str, Callable[[ProviderConfig], Sequence[DatasetAdapter]]] = {
    "ecb": lambda cfg: ecb_adapters(cfg.base_url),
    "eurostat": lambda cfg: eurostat_adapters(cfg.base_url),
    "ine": lambda cfg: ine_adapters(cfg.base_url),
    "fred": _fred,
    "bde": lambda cfg: bde_adapters(cfg.base_url),
    "bundesbank": lambda cfg: bundesbank_adapters(cfg.base_url),
    "aeat": lambda cfg: aeat_adapters(),
    "french": lambda cfg: french_adapters(cfg.base_url),
    "aqr": lambda cfg: [AqrTsmomAdapter(cfg.base_url)],
    "shiller": lambda cfg: [ShillerAdapter(cfg.base_url)],
    "jst": lambda cfg: [JstAdapter(cfg.base_url)],
}
SOURCES: tuple[str, ...] = tuple(_BUILDERS)


def adapters_for(source: str, providers: ProvidersConfig | None = None) -> list[DatasetAdapter]:
    providers = providers or load_providers_config()
    return list(_BUILDERS[source](providers.get(source)))


def missing_key(source: str, providers: ProvidersConfig | None = None) -> str | None:
    """Nombre de la variable de entorno que falta para descargar de `source`, o None."""
    cfg = (providers or load_providers_config()).get(source)
    if cfg.api_key_env is None:
        return None
    try:
        cfg.api_key()
    except MissingApiKeyError:
        return cfg.api_key_env
    return None
