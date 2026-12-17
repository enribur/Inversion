"""Informe de empalmes (criterio de cierre del hito 0.4): `docs/calidad/<fecha>_empalmes.md`.

    uv run python -m inversion.splice.report [--as-of 2026-12-02]

Por clase: tramos y su naturaleza, solape con el instrumento (diferencia de seguimiento observada
frente al lastre supuesto, error de seguimiento, salto en el primer mes) y rentabilidad,
volatilidad y máxima caída **con y sin** el tramo empalmado.
"""

from __future__ import annotations

import argparse
import os
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import sqlalchemy as sa

from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.splice.build import ClassSplice, build_class, load_splice_config
from inversion.splice.core import Stats, overlap, stats


def instrument_ids(conn: sa.Connection, symbols: list[str]) -> dict[str, int]:
    rows = conn.execute(
        sa.text(
            "SELECT provider_symbol, instrument_id FROM instrument_identifier_map"
            " WHERE provider_symbol = ANY(:s)"
        ),
        {"s": symbols},
    ).all()
    return {str(s): int(i) for s, i in rows}


def blocked_sessions(conn: sa.Connection, ids: list[int]) -> dict[int, frozenset[date]]:
    """Sesiones con incidencias de `bloqueo` (controles de calidad, hito 0.5) por instrumento."""
    rows = conn.execute(
        sa.text(
            "SELECT entity, valid_from FROM quality_issue WHERE table_name = 'price_daily'"
            " AND severity = 'bloqueo' AND resolved_at IS NULL AND entity = ANY(:ids)"
        ),
        {"ids": [str(i) for i in ids]},
    ).all()
    out: dict[int, set[date]] = {}
    for entity, day in rows:
        out.setdefault(int(entity), set()).add(day)
    return {k: frozenset(v) for k, v in out.items()}


def _pct(x: float) -> str:
    return f"{x * 100:.2f} %".replace(".", ",")


def _stats_row(label: str, s: Stats | None) -> str:
    if s is None:
        return f"| {label} | — | — | — | — | — |"
    return (
        f"| {label} | {s.start:%Y-%m} → {s.end:%Y-%m} | {s.months} | {_pct(s.cagr)} |"
        f" {_pct(s.vol)} | {_pct(s.max_drawdown)} |"
    )


def _segments_table(c: ClassSplice) -> list[str]:
    out = ["| Tramo | Desde | Hasta | Meses | Naturaleza |", "|---|---|---|---:|---|"]
    if c.spliced.is_empty():
        return [*out, "| (sin datos) | | | | |"]
    groups = (
        c.spliced.group_by("segment", "naturaleza", maintain_order=True)
        .agg(pl.col("month").min().alias("a"), pl.col("month").max().alias("b"), pl.len())
        .sort("a")
    )
    for r in groups.iter_rows(named=True):
        out.append(
            f"| {r['segment']} | {r['a']:%Y-%m} | {r['b']:%Y-%m} | {r['len']} | {r['naturaleza']} |"
        )
    return out


def render_class(c: ClassSplice) -> list[str]:
    lines = [f"## {c.name.replace('_', ' ').capitalize()}", ""]
    lines.append(
        f"Instrumento candidato: **{c.spec.instrument or 'ninguno'}**"
        + (f" (primer mes completo {c.launch:%Y-%m})" if c.launch else "")
        + f". Lastre supuesto: {_pct(c.spec.annual_drag)} anual. {c.spec.rationale}."
    )
    lines += ["", *_segments_table(c), ""]
    ov = overlap(c.reference, c.instrument) if not c.instrument.is_empty() else None
    if ov:
        verdict = (
            "coherente"
            if abs(ov.tracking_difference + c.spec.annual_drag) <= 0.01
            else "**revisar el supuesto**"
        )
        lines += [
            f"Solape referencia ↔ instrumento: {ov.months} meses. Diferencia de seguimiento"
            f" observada {_pct(ov.tracking_difference)} anual frente a"
            f" {_pct(-c.spec.annual_drag)} supuesta"
            f" ({verdict}, tolerancia ±1 punto); error de seguimiento {_pct(ov.tracking_error)};"
            f" diferencia en el primer mes del instrumento {_pct(ov.first_month_gap)}.",
            "",
        ]
    elif c.spec.instrument:
        lines += ["Sin solape suficiente (≥ 12 meses) para comparar con el instrumento.", ""]
    lines += [
        "| Serie | Periodo | Meses | Rentabilidad anual | Volatilidad | Máxima caída |",
        "|---|---|---:|---:|---:|---:|",
        _stats_row("Con el tramo empalmado (serie completa)", stats(c.spliced)),
        _stats_row(
            "Sin el tramo empalmado (solo instrumento)",
            stats(c.spliced.filter(pl.col("quality_flag") == "ok")),
        ),
        _stats_row(
            "Solo el tramo empalmado",
            stats(c.spliced.filter(pl.col("quality_flag") == "empalmado")),
        ),
        "",
    ]
    return lines


HEADER = """# Informe de empalmes índice → instrumento ({date})

Generado por `inversion.splice.report` con los datos conocidos el {as_of} (lector PIT).
Rentabilidades mensuales en EUR, totales (con dividendos o cupones reinvertidos), antes de impuestos
y sin costes de negociación del inversor. El lastre de cada clase es un **supuesto fijo**
(`config/empalmes.yaml`); el solape solo sirve de control y **no** se usa para ajustarlo.

**Cómo leerlo**: todo resultado de backtest se dará con y sin el tramo empalmado. Un tramo con
naturaleza `estimacion` es una reconstrucción (bonos desde la curva, dividendos supuestos, series
de investigación); no debe usarse para validar señales de corto plazo.
"""


def render(splices: list[ClassSplice], as_of: datetime) -> str:
    body = [HEADER.format(date=as_of.date().isoformat(), as_of=as_of.isoformat(timespec="minutes"))]
    for c in splices:
        body.append("\n".join(render_class(c)))
    return "\n".join(body)


MANUAL_MARKER = "## Lectura (revisada a mano"


def manual_section(path: Path) -> str:
    """La lectura escrita a mano se conserva al regenerar el informe del mismo día."""
    if not path.exists():
        return ""
    text = path.read_text()
    idx = text.find(MANUAL_MARKER)
    return "\n" + text[idx:] if idx >= 0 else ""


def main(argv: list[str] | None = None) -> Path:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", help="fecha de conocimiento (ISO); por defecto, ahora")
    args = parser.parse_args(argv)
    as_of = (
        datetime.fromisoformat(args.as_of).replace(tzinfo=UTC) if args.as_of else datetime.now(UTC)
    )
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    cfg = load_splice_config()
    reader = SqlPitReader(engine, metadata)
    with engine.connect() as conn:
        ids = instrument_ids(conn, [c.instrument for c in cfg.classes.values() if c.instrument])
        blocked = blocked_sessions(conn, list(ids.values()))
    splices = [build_class(reader, as_of, n, spec, ids, blocked) for n, spec in cfg.classes.items()]
    out = REPO_ROOT / "docs" / "calidad" / f"{as_of.date().isoformat()}_empalmes.md"
    out.write_text(render(splices, as_of) + manual_section(out))
    print(out)
    return out


if __name__ == "__main__":
    main()
