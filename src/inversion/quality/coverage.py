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
    ("index_level_daily", "index_code", "sesiones"),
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


def is_daily(dates: list[date]) -> bool:
    """Más de dos fechas por mes de media: serie diaria (no se miden huecos por periodos)."""
    months = {(d.year, d.month) for d in dates}
    return len(dates) > 2 * len(months)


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
            if source in IRREGULAR_SOURCES or freq == "sesiones":
                # Emisiones sin calendario fijo, o sesiones de una bolsa cuyo calendario aún no
                # está implementado (hito 0.8): no se calculan huecos.
                expected = dates
            elif freq == "target":
                expected = list(_expected_target_days(dates[0], dates[-1]))
            elif is_daily(dates):
                expected = dates  # serie diaria en una tabla de estadísticas (p. ej., FRED)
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


@dataclass(frozen=True)
class ListingCoverage:
    """Cobertura agregada de un grupo de instrumentos de EODHD (bolsa, tipo y estado)."""

    exchange: str
    instrument_type: str
    status: str
    instruments: int
    with_prices: int
    first_price: date | None
    median_first: date | None
    price_rows: int
    quarantined: int
    with_dividends: int
    with_splits: int
    with_close_date: int


LISTING_SQL = """
WITH latest AS (
    SELECT DISTINCT ON (a.instrument_id) a.instrument_id, a.listing_status, a.close_date
    FROM instrument_attribute_history a
    WHERE a.source = 'eodhd'
    ORDER BY a.instrument_id, a.known_at DESC, a.id DESC
), prices AS (
    SELECT instrument_id, min(valid_from) AS first_day, count(*) AS n,
           sum((quality_flag = 'cuarentena')::int) AS q
    FROM price_daily WHERE source = 'eodhd' GROUP BY instrument_id
)
SELECT split_part(m.provider_symbol, '.', 2) AS exchange, i.instrument_type,
       l.listing_status AS status, count(*) AS instruments,
       count(p.instrument_id) AS with_prices, min(p.first_day) AS first_price,
       percentile_disc(0.5) WITHIN GROUP (ORDER BY p.first_day) AS median_first,
       coalesce(sum(p.n), 0) AS price_rows, coalesce(sum(p.q), 0) AS quarantined,
       count(*) FILTER (WHERE EXISTS (
           SELECT 1 FROM distribution d WHERE d.instrument_id = i.instrument_id)) AS with_dividends,
       count(*) FILTER (WHERE EXISTS (
           SELECT 1 FROM corporate_action c WHERE c.instrument_id = i.instrument_id))
           AS with_splits,
       count(*) FILTER (WHERE EXISTS (
           SELECT 1 FROM instrument_attribute_history a2
           WHERE a2.instrument_id = i.instrument_id AND a2.close_date IS NOT NULL))
           AS with_close_date
FROM instrument_identifier_map m
JOIN instrument i USING (instrument_id)
JOIN latest l USING (instrument_id)
LEFT JOIN prices p USING (instrument_id)
WHERE m.provider = 'eodhd'
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3
"""


def collect_listings(conn: sa.Connection) -> list[ListingCoverage]:
    return [ListingCoverage(**dict(r)) for r in conn.execute(sa.text(LISTING_SQL)).mappings()]


def render_listings(items: list[ListingCoverage]) -> list[str]:
    if not items:
        return []
    lines = [
        "## EODHD: instrumentos por bolsa, tipo y estado",
        "",
        "Cuarentena = filas sin negociación (volumen 0 y O = H = L = C). Cierre = deslistados con "
        "fecha de última sesión deducida de los precios.",
        "",
        "| Bolsa | Tipo | Estado | Instrumentos | Con precios | % | Primer precio | Mediana "
        "del primer precio | Filas de precio | % cuarentena | Con dividendos | Con splits | Con "
        "cierre |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in items:
        pct = 100 * c.with_prices / c.instruments if c.instruments else 0.0
        q = 100 * c.quarantined / c.price_rows if c.price_rows else 0.0
        lines.append(
            f"| {c.exchange} | {c.instrument_type} | {c.status} | {c.instruments} | "
            f"{c.with_prices} | {pct:.0f} | {c.first_price or ''} | {c.median_first or ''} | "
            f"{c.price_rows} | {q:.1f} | {c.with_dividends} | {c.with_splits} | "
            f"{c.with_close_date} |"
        )
    return [*lines, ""]


def render_markdown(
    items: list[SeriesCoverage],
    *,
    generated: date,
    listings: list[ListingCoverage] | None = None,
) -> str:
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
        "- Índices: sin cálculo de huecos hasta tener el calendario de cada bolsa (hito 0.8).",
        "",
        *render_listings(listings or []),
    ]
    return "\n".join(lines)
