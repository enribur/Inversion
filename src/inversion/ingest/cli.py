"""Ingesta manual por línea de comandos (Dagster la programa a partir del hito 0.3c).

uv run python -m inversion.ingest.cli ecb            # incremental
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
from inversion.providers.config import load_providers_config
from inversion.providers.ecb import ecb_adapters
from inversion.providers.http import HttpClient, ProviderHTTPError
from inversion.raw.manifest import verify_raw
from inversion.raw.store import RawStore


def _engine() -> sa.Engine:
    url = os.environ.get("INVERSION_DATABASE_URL")
    if not url:
        raise SystemExit("Define INVERSION_DATABASE_URL")
    return sa.create_engine(url)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="inversion.ingest.cli")
    parser.add_argument("source", choices=["ecb", "verify-raw"])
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
    cfg = providers.get("ecb")
    failures = 0
    with HttpClient(cfg, user_agent=providers.user_agent) as client:
        for adapter in ecb_adapters(cfg.base_url):
            try:
                if args.replay:
                    result = replay_dataset(adapter, engine=engine, store=store)
                else:
                    result = ingest_dataset(
                        adapter,
                        engine=engine,
                        store=store,
                        client=client,
                        correction_window_days=cfg.correction_window_days,
                        license=cfg.license,
                        full=args.full,
                    )
            except ProviderHTTPError as exc:
                # Un dataset que falla no detiene los demás (docs/diseno.md §11.3).
                failures += 1
                print(f"ERROR {adapter.dataset}: {exc}", file=sys.stderr)
                continue
            print(
                f"{adapter.dataset:>14}: recibidas {result.received:>6}"
                f"  nuevas {result.inserted_new:>6}  sin cambios {result.unchanged:>6}"
                f"  correcciones {result.corrections:>4}"
            )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
