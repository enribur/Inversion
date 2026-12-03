"""El método del N efectivo del Deflated Sharpe queda congelado (decisión del titular, 2026-12-03):
cualquier cambio en su código rompe este test en vez de pasar en silencio."""

from __future__ import annotations

import hashlib
import importlib
import inspect

import yaml

from inversion.core.config import config_dir


def test_frozen_effective_trials_method_is_unchanged() -> None:
    pr = yaml.safe_load((config_dir() / "preregistro_fase2.yaml").read_text(encoding="utf-8"))
    frozen = pr["metodo_n_efectivo"]["funciones"]
    assert frozen
    for path, digest in frozen.items():
        module, name = path.rsplit(".", 1)
        src = inspect.getsource(getattr(importlib.import_module(module), name))
        assert hashlib.sha256(src.encode()).hexdigest() == digest, (
            f"{path} cambió: método congelado"
        )


def test_gate_family_is_declared_and_not_a_selection() -> None:
    fam = yaml.safe_load((config_dir() / "familias.yaml").read_text(encoding="utf-8"))
    pr = yaml.safe_load((config_dir() / "preregistro_fase2.yaml").read_text(encoding="utf-8"))
    assert fam["familias"][pr["familia"]]["seleccion"] is False
