"""Variables del sistema. Importar este paquete registra todas las variables."""

from inversion.features import macro, prices  # noqa: F401
from inversion.features.registry import FeatureDef, compute, feature, registry

__all__ = ["FeatureDef", "compute", "feature", "registry"]
