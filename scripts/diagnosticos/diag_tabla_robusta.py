"""Diagnóstico de diseño del 1.5c (no es un ensayo): tabla S histórica frente a la robusta
(p95 del peor caso en historias remuestreadas), solo la tabla, sin evaluar la regla."""

from __future__ import annotations

import os
import sys
import time

import numpy as np
import sqlalchemy as sa
import yaml

sys.path.insert(0, "scripts")
import integracion_fase1 as IF  # noqa: E402
import operativa_fase1 as OP  # noqa: E402

from inversion.core.config import config_dir  # noqa: E402
from inversion.db.schema import metadata  # noqa: E402
from inversion.pit.api import SqlPitReader  # noqa: E402
from inversion.risk.survival import cushion, robust_table, survival_table  # noqa: E402
from inversion.simulation.inputs import CLASSES  # noqa: E402
from inversion.simulation.selection import load_prereg  # noqa: E402

engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
system = yaml.safe_load((config_dir() / "sistema_fase1.yaml").read_text(encoding="utf-8"))
pr14 = load_prereg(config_dir() / "preregistro_1_4.yaml")
st = OP.build_state(engine, SqlPitReader(engine, metadata), IF.source_as_of(engine), pr14)
x = st.history.returns[list(CLASSES)].to_numpy()
base = {k: float(v) for k, v in system["mezcla"].items()}
steps = IF.system_ladder(system, base)
hist = survival_table(x, steps, 36)
t0 = time.time()
for block in ((12, 24), (36, 36)):
    for q in (0.90, 0.95):
        rob = robust_table(x, steps, 36, 500, block, seed=1, quantile=q)
        print(f"bloque {block} q{q}: S0 {rob[0]:.3f} (hist {hist[0]:.3f}); "
              f"caída a la que deja el escalón 0: {1 - 0.75 / (1 - rob[0]):.3f} "
              f"(hist {1 - 0.75 / (1 - hist[0]):.3f}); S último {rob[-1]:.3f}")
print(f"{time.time() - t0:.0f} s; meses {len(x)}; colchón(0) = {cushion(0.0, 0.25):.3f}")
print("hist:", np.round(hist, 3))
print("rob 12-24 q95:", np.round(robust_table(x, steps, 36, 500, (12, 24), 1), 3))
