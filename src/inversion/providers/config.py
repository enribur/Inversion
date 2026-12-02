"""Configuración de proveedores de datos (`config/providers.yaml`).

Las claves de API no se guardan en la configuración: solo el nombre de la variable de entorno.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import Field

from inversion.core.config import FrozenModel, _load_yaml, config_dir


class MissingApiKeyError(RuntimeError):
    """Falta la clave de API de un proveedor: el adaptador se abstiene."""


class ProviderConfig(FrozenModel):
    base_url: str
    license: str
    api_key_env: str | None = None
    secret_params: tuple[str, ...] = ()
    min_interval_s: float = Field(ge=0.0)
    timeout_s: float = Field(gt=0.0)
    max_retries: int = Field(ge=1)
    backoff_s: float = Field(ge=0.0)
    correction_window_days: int = Field(ge=0)

    def api_key(self) -> str:
        if self.api_key_env is None:
            raise MissingApiKeyError("este proveedor no usa clave de API")
        value = os.environ.get(self.api_key_env, "").strip()
        if not value:
            raise MissingApiKeyError(f"variable de entorno {self.api_key_env} vacía o no definida")
        return value


class ProvidersConfig(FrozenModel):
    user_agent: str
    providers: dict[str, ProviderConfig]

    def get(self, name: str) -> ProviderConfig:
        try:
            return self.providers[name]
        except KeyError as exc:
            raise KeyError(f"proveedor no configurado: {name}") from exc


def load_providers_config(path: Path | None = None) -> ProvidersConfig:
    return ProvidersConfig.model_validate(_load_yaml(path or config_dir() / "providers.yaml"))
