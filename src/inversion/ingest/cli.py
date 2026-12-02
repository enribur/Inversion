"""Ingesta manual por línea de comandos (Dagster la programa a partir del hito 0.3c).

uv run python -m inversion.ingest.cli ecb            # incremental (ecb, eurostat, ine, fred o all)
uv run python -m inversion.ingest.cli ecb --full     # carga completa desde el inicio
uv run python -m inversion.ingest.cli ecb --replay   # reproceso desde raw
uv run python -m inversion.ingest.cli verify-raw     # comprueba los hashes del raw
uv run python -m inversion.ingest.cli eodhd --stage listados   # EODHD por pasos (fuentes/eodhd.md)
uv run python -m inversion.ingest.cli eodhd --symbols EUNL.XETRA,SAN.MC --stage instrumentos
"""

from __future__ import annotations

import argparse
import os
import sys

import sqlalchemy as sa

from inversion.core.config import data_dir
from inversion.core.logging import configure_logging
from inversion.ingest.eodhd_job import STAGES, run_eodhd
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
    parser.add_argument("source", choices=[*SOURCES, "eodhd", "all", "verify-raw"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--replay", action="store_true")
    parser.add_argument("--stage", choices=STAGES, action="append", help="solo eodhd")
    parser.add_argument("--symbols", help="solo eodhd: símbolos separados por comas")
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
    if args.source == "eodhd":
        return _run_eodhd(args, providers, engine, store)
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


def _run_eodhd(
    args: argparse.Namespace, providers: ProvidersConfig, engine: sa.Engine, store: RawStore
) -> int:
    if not args.replay and (env := missing_key("eodhd", providers)):
        print(f"eodhd: se abstiene, falta la clave de API ({env} en .env)", file=sys.stderr)
        return 1
    cfg = providers.get("eodhd")
    symbols = args.symbols.split(",") if args.symbols else None
    with HttpClient(cfg, user_agent=providers.user_agent) as client:
        summary = run_eodhd(
            engine=engine,
            store=store,
            cfg=cfg,
            client=client,
            full=args.full,
            replay=args.replay,
            stages=args.stage or STAGES,
            symbols=symbols,
            progress=lambda msg: print(msg, flush=True),
        )
    for table, r in sorted(summary.totals.items()):
        print(
            f"   eodhd {table:>28}: recibidas {r.received:>9}  nuevas {r.inserted_new:>9}"
            f"  sin cambios {r.unchanged:>9}  correcciones {r.corrections:>6}"
        )
    print(f"   datasets: {summary.datasets}; sin moneda: {summary.skipped_no_currency}")
    if summary.derived:
        print(f"   historial de atributos: {summary.derived}")
    for f in summary.failures[:50]:
        print(f"ERROR {f}", file=sys.stderr)
    if len(summary.failures) > 50:
        print(f"... y {len(summary.failures) - 50} fallos más", file=sys.stderr)
    return 1 if summary.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
