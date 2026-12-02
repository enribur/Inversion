"""Registro obligatorio de ensayos (hito 0.9, docs/plan_hito_0_9.md §1-2).

`run_backtest` exige un `Tracker`. Hay dos:

- `MlflowTracker`: registra el run en MLflow (parámetros, etiquetas de git, métricas, avisos y la
  serie de rentabilidades diarias) y añade una fila al registro de ensayos (`trial_ledger`, solo
  altas).
  Si MLflow o el registro fallan, la ejecución falla: nada se ejecuta sin registrar.
- `SinRegistro(motivo)`: solo para tests y depuración (un test de la CI lo prohíbe en `src/`).

Unidad de ensayo: una **configuración** que se evalúa para elegirla. Las variantes de sensibilidad
(costes ×2, con o sin IRPF) se registran con `variante` y no suman intentos. Con el código sin
commitear el ensayo es `borrador`: cuenta en el contador, pero no puede ser el resultado oficial.
"""

from __future__ import annotations

import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import pandas as pd
import sqlalchemy as sa
import yaml

from inversion.core.config import config_dir
from inversion.db.schema import trial_ledger

if TYPE_CHECKING:
    from inversion.backtest.engine import BacktestResult
    from inversion.backtest.market import Market


class Tracker(Protocol):
    def record(
        self,
        result: BacktestResult,
        market: Market,
        *,
        configuracion: str,
        variante: str | None,
        params: Mapping[str, Any],
    ) -> str | None: ...


@dataclass(frozen=True)
class Family:
    name: str
    hito: str
    descripcion: str
    seleccion: bool


def load_families(path: Path | None = None) -> dict[str, Family]:
    data = yaml.safe_load((path or config_dir() / "familias.yaml").read_text(encoding="utf-8"))
    return {
        name: Family(name, str(v["hito"]), str(v["descripcion"]), bool(v["seleccion"]))
        for name, v in data["familias"].items()
    }


@dataclass
class SinRegistro:
    """Ejecución sin registro: solo tests y depuración. Deja un aviso en el resultado."""

    motivo: str

    def record(
        self,
        result: BacktestResult,
        market: Market,
        *,
        configuracion: str,
        variante: str | None,
        params: Mapping[str, Any],
    ) -> str | None:
        del market, configuracion, variante, params
        result.warnings.append(f"ejecución sin registro de ensayo: {self.motivo}")
        return None

    def record_series(
        self,
        *,
        configuracion: str,
        variante: str | None,
        params: Mapping[str, Any],
        metrics: Mapping[str, float],
        returns: pd.Series,
        notes: str = "",
        extra_tags: Mapping[str, str] | None = None,
    ) -> str | None:
        """Sin registro: no devuelve identificador (quien llama lo deja como aviso)."""
        del configuracion, variante, params, metrics, returns, notes, extra_tags
        return None


class MlflowTracker:
    def __init__(
        self,
        tracking_uri: str,
        engine: sa.Engine,
        familia: str,
        data_snapshot: str,
        families: Mapping[str, Family] | None = None,
    ) -> None:
        known = families if families is not None else load_families()
        if familia not in known:
            raise ValueError(
                f"familia {familia!r} no preregistrada en config/familias.yaml: ensayo rechazado"
            )
        self.tracking_uri = tracking_uri
        self.engine = engine
        self.familia = familia
        self.data_snapshot = data_snapshot

    def record(
        self,
        result: BacktestResult,
        market: Market,
        *,
        configuracion: str,
        variante: str | None,
        params: Mapping[str, Any],
    ) -> str | None:
        from inversion.backtest.results import metrics

        config = {
            k: (v.value if hasattr(v, "value") else v)
            for k, v in result.config.model_dump().items()
        }
        returns = pd.Series(
            [r.unit_value for r in result.records], index=[r.day for r in result.records]
        ).pct_change()
        return self.record_series(
            configuracion=configuracion,
            variante=variante,
            params={**config, **params, "estrategia": result.strategy},
            metrics=metrics(result, market),
            returns=returns.dropna(),
            notes="\n".join(result.warnings) or "sin avisos",
            extra_tags={"reglas_fiscales_supuestas": str(result.tax_rules_assumed)},
        )

    def record_series(
        self,
        *,
        configuracion: str,
        variante: str | None,
        params: Mapping[str, Any],
        metrics: Mapping[str, float],
        returns: pd.Series,
        notes: str = "",
        extra_tags: Mapping[str, str] | None = None,
    ) -> str:
        """Registra cualquier ensayo con su serie de rentabilidades (también los no diarios)."""
        import mlflow  # import local: dependencia pesada, solo al registrar

        from inversion.backtest.results import git_dirty, git_sha

        dirty, diff_sha = git_dirty()
        sha = git_sha()
        mlflow.set_tracking_uri(self.tracking_uri)
        mlflow.set_experiment(self.familia)
        name = configuracion if variante is None else f"{configuracion} [{variante}]"
        with mlflow.start_run(run_name=name) as run:
            mlflow.log_params({k: str(v)[:500] for k, v in params.items()})
            mlflow.set_tags(
                {
                    "familia": self.familia,
                    "configuracion": configuracion,
                    "variante": variante or "",
                    "borrador": str(dirty),
                    "git_sha": sha,
                    "git_dirty": str(dirty),
                    "git_diff_sha256": diff_sha,
                    "datos": self.data_snapshot,
                    **(extra_tags or {}),
                }
            )
            mlflow.log_metrics({k: float(v) for k, v in metrics.items()})
            mlflow.log_text(notes or "sin avisos", "avisos.txt")
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "rentabilidades.parquet"
                frame = pd.DataFrame({"fecha": pd.to_datetime(returns.index), "r": returns.values})
                frame.to_parquet(path, index=False)
                mlflow.log_artifact(str(path))
            run_id = str(run.info.run_id)
        with self.engine.begin() as conn:
            conn.execute(
                trial_ledger.insert().values(
                    familia=self.familia,
                    configuracion=configuracion,
                    variante=variante,
                    borrador=dirty,
                    git_sha=sha,
                    git_diff_sha256=diff_sha,
                    mlflow_run_id=run_id,
                    datos=self.data_snapshot,
                )
            )
        return run_id


def count_trials(engine: sa.Engine, familia: str) -> int:
    """Configuraciones distintas ensayadas en la familia, borradores incluidos."""
    with engine.connect() as conn:
        value = conn.execute(
            sa.select(sa.func.count(sa.distinct(trial_ledger.c.configuracion))).where(
                trial_ledger.c.familia == familia
            )
        ).scalar_one()
    return int(value)


def ledger_vs_mlflow(
    engine: sa.Engine, tracking_uri: str, familia: str
) -> tuple[set[str], set[str]]:
    """(runs en MLflow que faltan en el registro, runs del registro que faltan en MLflow).

    Cuenta también los runs borrados en MLflow: un borrado no debe hacer desaparecer un intento.
    """
    from mlflow.entities import ViewType
    from mlflow.tracking import MlflowClient

    client = MlflowClient(tracking_uri)
    exp = client.get_experiment_by_name(familia)
    in_mlflow: set[str] = set()
    if exp is not None:
        token = None
        while True:
            page = client.search_runs(
                [exp.experiment_id], run_view_type=ViewType.ALL, max_results=1000, page_token=token
            )
            in_mlflow |= {r.info.run_id for r in page}
            token = page.token
            if not token:
                break
    with engine.connect() as conn:
        in_ledger = {
            str(r)
            for r in conn.execute(
                sa.select(trial_ledger.c.mlflow_run_id).where(
                    trial_ledger.c.familia == familia, trial_ledger.c.mlflow_run_id.is_not(None)
                )
            ).scalars()
        }
    return in_mlflow - in_ledger, in_ledger - in_mlflow
