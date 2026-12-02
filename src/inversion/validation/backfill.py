"""Vuelca al registro de ensayos los runs de MLflow anteriores al hito 0.9 (ejecución única).

`uv run python -m inversion.validation.backfill fase0_referencia`. Idempotente: salta los runs que
ya están en el registro. Configuración = parámetro `estrategia`; variante = parámetro `prueba`.
Un run sin etiqueta `git_dirty` es anterior a la auditoría y su `git_sha` no garantiza el código
ejecutado: se registra como borrador, con el hash del diff "desconocido".
"""

from __future__ import annotations

import os
import sys
from collections import Counter

import sqlalchemy as sa
from mlflow.entities import ViewType
from mlflow.tracking import MlflowClient

from inversion.db.schema import trial_ledger
from inversion.validation.tracking import load_families


def backfill(engine: sa.Engine, tracking_uri: str, familia: str) -> Counter[str]:
    if familia not in load_families():
        raise ValueError(f"familia {familia!r} no preregistrada")
    client = MlflowClient(tracking_uri)
    exp = client.get_experiment_by_name(familia)
    if exp is None:
        return Counter()
    runs = client.search_runs([exp.experiment_id], run_view_type=ViewType.ALL, max_results=50_000)
    with engine.begin() as conn:
        done = {
            str(x)
            for x in conn.execute(
                sa.select(trial_ledger.c.mlflow_run_id).where(trial_ledger.c.familia == familia)
            ).scalars()
        }
        rows, added = [], Counter[str]()
        for r in runs:
            if r.info.run_id in done:
                continue
            tags, params = r.data.tags, r.data.params
            known = "git_dirty" in tags
            rows.append(
                {
                    "familia": familia,
                    "configuracion": params.get("estrategia", r.info.run_name or "desconocida"),
                    "variante": params.get("prueba"),
                    "borrador": (tags["git_dirty"] == "True") if known else True,
                    "git_sha": tags.get("git_sha", "desconocido"),
                    "git_diff_sha256": tags.get("git_diff_sha256", "desconocido"),
                    "mlflow_run_id": r.info.run_id,
                    "datos": tags.get("datos", "desconocido"),
                }
            )
            added[rows[-1]["configuracion"]] += 1
        if rows:
            conn.execute(trial_ledger.insert(), rows)
    return added


def main() -> None:
    familia = sys.argv[1]
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    added = backfill(engine, os.environ["MLFLOW_TRACKING_URI"], familia)
    print(f"{familia}: {sum(added.values())} runs añadidos", dict(added))


if __name__ == "__main__":
    main()
