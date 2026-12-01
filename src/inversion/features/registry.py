"""Registro de variables (features).

Cada variable declara sus tablas de entrada y recibe una `PitView` ligada a la fecha de
decisión. Los tests de no-lookahead se generan automáticamente para cada variable registrada
(tests/lookahead). Una variable que devuelve `None` se abstiene (datos insuficientes).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from inversion.pit.api import PitView
from inversion.pit.specs import get_spec

FeatureFn = Callable[[PitView, Any], float | None]


@dataclass(frozen=True)
class FeatureDef:
    name: str
    fn: FeatureFn
    inputs: frozenset[str]
    entity_kind: str
    description: str


_REGISTRY: dict[str, FeatureDef] = {}


def feature(
    name: str, *, inputs: tuple[str, ...], entity_kind: str, description: str
) -> Callable[[FeatureFn], FeatureFn]:
    """Decorador que registra una variable. `inputs` debe listar todas las tablas que lee."""
    for table in inputs:
        get_spec(table)  # falla si la tabla no tiene especificación PIT

    def decorator(fn: FeatureFn) -> FeatureFn:
        if name in _REGISTRY:
            raise ValueError(f"variable duplicada: {name}")
        _REGISTRY[name] = FeatureDef(name, fn, frozenset(inputs), entity_kind, description)
        return fn

    return decorator


def registry() -> dict[str, FeatureDef]:
    return dict(_REGISTRY)


def compute(defn: FeatureDef, view: PitView, entity: Any) -> float | None:
    if view.allowed_tables != defn.inputs:
        raise ValueError(f"la vista no corresponde a los inputs declarados de {defn.name}")
    return defn.fn(view, entity)
