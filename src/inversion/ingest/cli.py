"""Ingesta manual por línea de comandos (Dagster la programa a partir del hito 0.3c).

uv run python -m inversion.ingest.cli ecb            # incremental (ecb, eurostat, ine, fred o all)
uv run python -m inversion.ingest.cli ecb --full     # carga completa desde el inicio
uv run python -m inversion.ingest.cli ecb --replay   # reproceso desde raw
uv run python -m inversion.ingest.cli verify-raw     # comprueba los hashes del raw
"""

from __future__ import annotations

import argparse
import os
import sys

import sqlalchemy as sa

from inversion.core.config import data_dir
from inversion.core.logging import configure_logging
from inversion.ingest.runner import ingest_dataset, replay_dataset
from inversion.providers.config import ProvidersConfig, load_providers_config
from inversion.providers.http import HttpClient, ProviderHTTPError
from inversion.providers.registry import SOURCES, adapters_for, missing_key
from inversion.raw.manifest import verify_raw
from inversion.raw.store import RawStore


def _engine() -> sa.Engine:
    url = os.environ.get("INVERSION_DATABASE_URL")
    if not url:
        raise SystemExit("Define INVERSION_DATABASE_URL")
    return sa.create_engine(url)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="inversion.ingest.cli")
    parser.add_argument("source", choices=[*SOURCES, "all", "verify-raw"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true")
    args = parser.parse_args(argv)
    configure_logging(json=False)
    engine = _engine()
    store = RawStore(data_dir() / "raw")

    if args.source == "verify-raw":
        with engine.connect() as conn:
            report = verify_raw(conn, store)
        print(f"ficheros comprobados: {report.checked}; problemas: {len(report.problems)}")
        for p in report.problems:
            print(f"  {p}")
        return 0 if report.ok else 1

    providers = load_providers_config()
    failures = 0
    for source in SOURCES if args.source == "all" else (args.source,):
        failures += _run_source(
            source, providers, engine, store, full=args.full, replay=args.replay
        )
    return 1 if failures else 0


def _run_source(
    source: str,
    providers: ProvidersConfig,
    engine: sa.Engine,
    store: RawStore,
    *,
    full: bool,
    replay: bool,
) -> int:
    cfg = providers.get(source)
    failures = 0
    if not replay and (env := missing_key(source, providers)):
        # Sin clave no se descarga nada: abstención explícita, no un fallo silencioso.
        print(f"{source}: se abstiene, falta la clave de API ({env} en .env)", file=sys.stderr)
        return 1
    with HttpClient(cfg, user_agent=providers.user_agent) as client:
        for adapter in adapters_for(source, providers):
            try:
                if replay:
                    result = replay_dataset(adapter, engine=engine, store=store)
                else:
                    result = ingest_dataset(
                        adapter,
                        engine=engine,
                        store=store,
                        client=client,
                        correction_window_days=cfg.correction_window_days,
                        license=cfg.license,
                        full=full,
                    )
            except (ProviderHTTPError, ValueError) as exc:
                # Un dataset que falla no detiene los demás (docs/diseno.md §11.3).
                failures += 1
                print(f"ERROR {adapter.dataset}: {exc}", file=sys.stderr)
                continue
            print(
                f"{source:>8} {adapter.dataset:>14}: recibidas {result.received:>6}"
                f"  nuevas {result.inserted_new:>6}  sin cambios {result.unchanged:>6}"
                f"  correcciones {result.corrections:>4}"
            )
    return failures


if __name__ == "__main__":
    raise SystemExit(main())
