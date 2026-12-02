"""Informe de cobertura preliminar por fuente (docs/plan_hito_0_3.md §0, criterio 6).

Para cada serie: primera y última fecha, filas, versiones (correcciones), marcas de calidad y
huecos frente al calendario esperado (días hábiles TARGET para series diarias del BCE; meses o
trimestres para estadísticas). El informe de calidad completo es del hito 0.5.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

import sqlalchemy as sa

from inversion.calendar.target import FIRST_SUPPORTED, is_target_business_day

# (tabla, columna de entidad, frecuencia esperada)
SERIES_TABLES: tuple[tuple[str, str, str], ...] = (
    ("fx_rate_daily", "pair", "target"),
    ("risk_free_rate", "rate_code", "target"),
    ("yield_curve", "curve_code", "target"),
    ("macro_observation", "series_code", "periodo"),
)
MAX_GAPS_LISTED = 5
# Fuentes cuyas fechas no siguen un calendario regular (p. ej., emisiones de Letras).
IRREGULAR_SOURCES = frozenset({"bde"})


@dataclass(frozen=True)
class SeriesCoverage:
    table: str
    entity: str
    source: str
    first: date
    last: date
    periods: int
    rows: int
    flags: dict[str, int]
    missing: tuple[date, ...]


def _expected_target_days(first: date, last: date) -> Iterable[date]:
    d = first
    while d <= last:
        # Antes de 2002 solo se descartan fines de semana (el calendario TARGET de esos años no
        # está implementado): sus festivos aparecen como huecos, y se avisa en el informe.
        ok = d.weekday() < 5 if d < FIRST_SUPPORTED else is_target_business_day(d)
        if ok:
            yield d
        d += timedelta(days=1)


def _expected_periods(dates: list[date]) -> list[date]:
    if len(dates) < 2:
        return dates
    months = sorted({(d.year, d.month) for d in dates})
    step = 3 if all(m % 3 == 1 for _, m in months) else 1
    out: list[date] = []
    y, m = dates[0].year, dates[0].month
    while (y, m) <= (dates[-1].year, dates[-1].month):
        out.append(date(y, m, 1))
        y, m = divmod(y * 12 + m - 1 + step, 12)
        m += 1
    return out


def collect(conn: sa.Connection) -> list[SeriesCoverage]:
    result: list[SeriesCoverage] = []
    for table, col, freq in SERIES_TABLES:
        rows = conn.execute(
            sa.text(
                f"SELECT {col} AS entity, source, valid_from, count(*) AS versions, "
                f"array_agg(quality_flag) AS flags FROM {table} "
                f"GROUP BY {col}, source, valid_from ORDER BY {col}, valid_from"
            )
        ).mappings()
        grouped: dict[tuple[str, str], list[sa.RowMapping]] = {}
        for r in rows:
            grouped.setdefault((r["entity"], r["source"]), []).append(r)
        for (entity, source), items in grouped.items():
            dates = sorted({r["valid_from"] for r in items})
            flags: dict[str, int] = {}
            for r in items:
                for f in r["flags"]:
                    flags[f] = flags.get(f, 0) + 1
            if source in IRREGULAR_SOURCES:
                expected = dates  # emisiones sin calendario fijo: no se calculan huecos
            elif freq == "target":
                expected = list(_expected_target_days(dates[0], dates[-1]))
            else:
                expected = _expected_periods(dates)
            present = set(dates)
            missing = tuple(d for d in expected if d not in present)
            result.append(
                SeriesCoverage(
                    table=table,
                    entity=str(entity),
                    source=str(source),
                    first=dates[0],
                    last=dates[-1],
                    periods=len(dates),
                    rows=sum(int(r["versions"]) for r in items),
                    flags=flags,
                    missing=missing,
                )
            )
    return result


def render_markdown(items: list[SeriesCoverage], *, generated: date) -> str:
    lines = [
        f"# Informe de cobertura preliminar — {generated.isoformat()}",
        "",
        "Generado con `uv run python -m inversion.quality.report`. Versiones = filas / fechas "
        "(> 1 indica correcciones registradas). Huecos frente a los días hábiles TARGET (series "
        "diarias) o frente a meses y trimestres consecutivos (estadísticas).",
        "",
        "| Fuente | Tabla | Serie | Desde | Hasta | Fechas | Filas | Marcas | Huecos "
        "| Primeros huecos |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in sorted(items, key=lambda x: (x.source, x.table, x.entity)):
        flags = ", ".join(f"{k}: {v}" for k, v in sorted(c.flags.items()))
        gaps = ", ".join(d.isoformat() for d in c.missing[:MAX_GAPS_LISTED])
        lines.append(
            f"| {c.source} | {c.table} | {c.entity} | {c.first} | {c.last} | {c.periods} | "
            f"{c.rows} | {flags} | {len(c.missing)} | {gaps} |"
        )
    lines += [
        "",
        "**Notas**",
        "- Antes de 2002 el calendario TARGET no está implementado: los festivos de esos años "
        "cuentan como huecos en las series diarias (no son datos perdidos).",
        "- `pit_aproximado`: carga histórica sin vintages (Eurostat, INE); ver `docs/fuentes/`.",
        "",
    ]
    return "\n".join(lines)
