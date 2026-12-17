# ruff: noqa: E501  (SQL y tablas del informe: más legibles en una línea)
"""Controles de calidad (hito 0.5, docs/plan_hito_0_5.md) e informe de calidad por fuente.

    uv run python -m inversion.quality.checks          # ejecuta los controles y escribe el informe

Cada control es un SQL que devuelve (entity, valid_from, detail) sobre la **versión vigente** de cada dato
y se guarda en `quality_issue` con su gravedad. La clave única hace los controles repetibles. Los umbrales son
fijos y declarados (no se ajustan a la vista de los resultados).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, date, datetime

import sqlalchemy as sa

from inversion.core.config import REPO_ROOT
from inversion.core.logging import get_logger

log = get_logger(__name__)

JUMP_Z = 8.0  # |z robusto| de la rentabilidad diaria
JUMP_MIN = 0.01  # un salto de menos del 1 % no se señala
# Solo se bloquea un salto enorme (|log| > 0,5: +65 % o −39 % en un día sin evento): casi seguro un
# error o un split no registrado. Bloquear movimientos reales (precios atrasados que se ponen al día)
# quitaría volatilidad a los backtests, que es el sesgo peligroso.
JUMP_BLOCK = 0.5
# La escala (MAD) se calcula solo con los días con variación: en ETFs poco negociados la mayoría de
# los días el cierre no cambia, el MAD se hunde y cualquier movimiento parecería un salto.
# Salto de factor 100 (GBX/GBP) que revierte en ≤ 30 días: se bloquea todo el episodio. Si no
# revierte (cambio de unidad o contrasplit no registrado), basta el bloqueo del día del salto:
# las rentabilidades no cruzan sesiones bloqueadas (splice.sources.instrument_returns).
UNIT_TOL = 0.1
UNIT_EPISODE_DAYS = 30
EVENT_WINDOW_DAYS = 3  # un split o una distribución a ±3 días explica un salto
FROZEN_SESSIONS = 10
GAP_DAYS = 10
CLOSE_TOLERANCE = 1e-4  # redondeos del proveedor
CLOSE_BLOCK = 0.01
# EODHD da en algunos instrumentos (hasta ≈ 2017) el cierre AJUSTADO junto a máximo y mínimo sin
# ajustar: si la mitad de las sesiones de un mes caen fuera de rango, se bloquea el mes entero.
ADJUSTED_SHARE = 0.5  # cierre fuera de [mínimo, máximo] en más de un 1 %: bloqueo
INDEX_JUMP = 0.15
FX_JUMP = 0.08
CURVE_JUMP_PCT = 1.0  # 100 pb
# Un dividendo o un split se anuncia, como mucho, con meses de antelación: más de 400 días entre
# cuando se supo y la fecha ex es un error del proveedor (un dividendo del año 2701, revisión de
# datos del 2026-12-16). Los anunciados para dentro de unas semanas son normales.
EVENT_HORIZON_DAYS = 400
EVENT_MIN_DATE = "1900-01-01"

# Versión vigente: no hay otra versión del mismo dato con known_at posterior.
CUR_PRICE = """
    SELECT p.* FROM price_daily p
    WHERE NOT EXISTS (
        SELECT 1 FROM price_daily q
        WHERE q.instrument_id = p.instrument_id AND q.valid_from = p.valid_from
          AND q.known_at > p.known_at)
"""


@dataclass(frozen=True)
class Check:
    name: str
    table: str
    severity: str  # aviso | bloqueo | (por fila: columna "severity" en el SQL)
    sql: str  # devuelve entity, valid_from, detail (json) y opcionalmente severity
    description: str
    # ¿Usa solo datos conocidos hasta la fecha del dato marcado? (revisión 3.5, I3). Si no, el
    # bloqueo depende de datos posteriores y no sirve para filtrar un backtest a fecha t.
    causal: bool = True


CHECKS: tuple[Check, ...] = (
    Check(
        "known_at_antes_del_dato",
        "price_daily",
        "bloqueo",
        f"""SELECT instrument_id::text AS entity, valid_from,
                   json_build_object('known_at', known_at) AS detail
            FROM ({CUR_PRICE}) c
            WHERE known_at < (valid_from::timestamp AT TIME ZONE 'UTC')""",
        "Precio conocido antes del día de la sesión",
    ),
    Check(
        "ohlc_maximo_menor_que_minimo",
        "price_daily",
        "bloqueo",
        f"""SELECT instrument_id::text, valid_from, json_build_object('high', high, 'low', low)
            FROM ({CUR_PRICE}) c WHERE high < low""",
        "Máximo menor que mínimo",
    ),
    Check(
        "ohlc_cierre_fuera_de_rango",
        "price_daily",
        "",
        f"""SELECT instrument_id::text, valid_from,
                   json_build_object('close', close, 'high', high, 'low', low),
                   CASE WHEN close > high * (1 + {CLOSE_BLOCK}) OR close < low * (1 - {CLOSE_BLOCK})
                        THEN 'bloqueo' ELSE 'aviso' END
            FROM ({CUR_PRICE}) c
            WHERE high >= low AND quality_flag <> 'cuarentena'
              AND (close > high * (1 + {CLOSE_TOLERANCE}) OR close < low * (1 - {CLOSE_TOLERANCE}))""",
        "Cierre fuera de [mínimo, máximo]",
    ),
    Check(
        "cierre_ajustado_sospechoso",
        "price_daily",
        "bloqueo",
        f"""WITH c AS (SELECT instrument_id, valid_from, date_trunc('month', valid_from) AS m,
                              (high >= low AND (close > high * (1 + {CLOSE_TOLERANCE})
                                                OR close < low * (1 - {CLOSE_TOLERANCE}))) AS outside
                       FROM ({CUR_PRICE}) x WHERE quality_flag <> 'cuarentena' AND high IS NOT NULL),
            bad AS (SELECT instrument_id, m FROM c GROUP BY 1, 2
                    HAVING count(*) >= 5 AND avg(outside::int) >= {ADJUSTED_SHARE})
            SELECT c.instrument_id::text, c.valid_from, json_build_object('mes', c.m)
            FROM c JOIN bad USING (instrument_id, m)""",
        "Mes con ≥ 50 % de cierres fuera de [mínimo, máximo]: cierre probablemente ajustado (todo el mes)",
        causal=False,
    ),
    Check(
        "salto_sin_evento",
        "price_daily",
        "",
        f"""WITH c AS ({CUR_PRICE}),
            r AS (
                SELECT instrument_id, valid_from,
                       ln(close / lag(close) OVER w) AS lr,
                       valid_from - lag(valid_from) OVER w AS gap
                FROM c WHERE quality_flag <> 'cuarentena' AND close > 0
                WINDOW w AS (PARTITION BY instrument_id ORDER BY valid_from)),
            ok AS (SELECT * FROM r WHERE lr IS NOT NULL AND gap <= {GAP_DAYS}),
            moved AS (SELECT * FROM ok WHERE lr <> 0),
            med AS (SELECT instrument_id, percentile_cont(0.5) WITHIN GROUP (ORDER BY lr) AS m
                    FROM moved GROUP BY instrument_id HAVING count(*) >= 60),
            mad AS (SELECT moved.instrument_id, med.m,
                           percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(moved.lr - med.m)) AS d
                    FROM moved JOIN med USING (instrument_id) GROUP BY moved.instrument_id, med.m)
            SELECT ok.instrument_id::text, ok.valid_from,
                   json_build_object('log_ret', ok.lr, 'z', (ok.lr - mad.m) / (1.4826 * mad.d)),
                   CASE WHEN abs(ok.lr) > {JUMP_BLOCK} THEN 'bloqueo' ELSE 'aviso' END
            FROM ok JOIN mad USING (instrument_id)
            WHERE mad.d > 0 AND abs(ok.lr - mad.m) > {JUMP_Z} * 1.4826 * mad.d
              AND abs(ok.lr) > {JUMP_MIN}
              AND NOT EXISTS (SELECT 1 FROM corporate_action e WHERE e.instrument_id = ok.instrument_id
                              AND abs(e.ex_date - ok.valid_from) <= {EVENT_WINDOW_DAYS})
              AND NOT EXISTS (SELECT 1 FROM distribution e WHERE e.instrument_id = ok.instrument_id
                              AND abs(e.ex_date - ok.valid_from) <= {EVENT_WINDOW_DAYS})""",
        f"Salto diario con |z robusto| > {JUMP_Z:g} sin split ni distribución a ±3 días",
        causal=False,
    ),
    Check(
        "episodio_factor_100",
        "price_daily",
        "bloqueo",
        f"""WITH j AS (SELECT entity::bigint AS iid, valid_from AS d,
                              sign((detail->>'log_ret')::float) AS s
                       FROM quality_issue WHERE check_name = 'salto_sin_evento' AND resolved_at IS NULL
                         AND abs(abs((detail->>'log_ret')::float) - ln(100)) < {UNIT_TOL}),
            ep AS (SELECT j.iid, j.d AS d1,
                          (SELECT min(k.d) FROM j k WHERE k.iid = j.iid AND k.d > j.d
                             AND k.d <= j.d + {UNIT_EPISODE_DAYS} AND k.s <> j.s) AS d2
                   FROM j),
            c AS ({CUR_PRICE})
            SELECT c.instrument_id::text, c.valid_from,
                   json_build_object('salto', ep.d1, 'vuelta', ep.d2)
            FROM ep JOIN c ON c.instrument_id = ep.iid
            WHERE ep.d2 IS NOT NULL AND c.valid_from >= ep.d1 AND c.valid_from < ep.d2""",
        "Episodio de ≤ 30 días en otra unidad (factor 100, p. ej. peniques/libras)",
        causal=False,
    ),
    Check(
        "precio_congelado",
        "price_daily",
        "aviso",
        f"""WITH c AS (SELECT instrument_id, valid_from, close FROM ({CUR_PRICE}) x
                       WHERE quality_flag <> 'cuarentena' AND volume > 0),
            g AS (SELECT *, row_number() OVER (PARTITION BY instrument_id ORDER BY valid_from)
                          - row_number() OVER (PARTITION BY instrument_id, close ORDER BY valid_from)
                          AS grp FROM c)
            SELECT instrument_id::text, min(valid_from),
                   json_build_object('sesiones', count(*), 'cierre', min(close), 'hasta', max(valid_from))
            FROM g GROUP BY instrument_id, close, grp HAVING count(*) >= {FROZEN_SESSIONS}""",
        f"≥ {FROZEN_SESSIONS} sesiones seguidas con el mismo cierre y volumen > 0",
        causal=False,
    ),
    Check(
        "hueco_de_precios",
        "price_daily",
        "aviso",
        f"""WITH c AS (SELECT instrument_id, valid_from,
                              lag(valid_from) OVER (PARTITION BY instrument_id ORDER BY valid_from) AS prev
                       FROM ({CUR_PRICE}) x WHERE quality_flag <> 'cuarentena')
            SELECT instrument_id::text, prev, json_build_object('hasta', valid_from, 'dias', valid_from - prev)
            FROM c WHERE prev IS NOT NULL AND valid_from - prev > {GAP_DAYS}""",
        f"Más de {GAP_DAYS} días naturales entre sesiones válidas",
        causal=False,
    ),
    Check(
        "distribuciones_ausentes",
        "distribution",
        "aviso",
        """WITH a AS (SELECT DISTINCT ON (instrument_id) instrument_id, name FROM instrument_attribute_history
                     ORDER BY instrument_id, known_at DESC, id DESC),
            f AS (SELECT instrument_id, min(valid_from) AS first_price FROM price_daily
                  WHERE quality_flag <> 'cuarentena' GROUP BY instrument_id),
            d AS (SELECT instrument_id, min(ex_date) AS first_div FROM distribution GROUP BY instrument_id)
            SELECT a.instrument_id::text, f.first_price,
                   json_build_object('nombre', a.name, 'primera_distribucion', d.first_div)
            FROM a JOIN f USING (instrument_id) LEFT JOIN d USING (instrument_id)
            WHERE a.name ~* '(\\mdist|distributing|\\(D\\)| D-EUR| D-USD)'
              AND f.first_price < current_date - 3 * 365
              AND (d.first_div IS NULL OR d.first_div > f.first_price + 3 * 365)""",
        "ETF de distribución sin distribuciones en sus primeros 3 años",
        causal=False,
    ),
    Check(
        "fecha_imposible_distribucion",
        "distribution",
        "bloqueo",
        f"""SELECT instrument_id::text, ex_date, json_build_object('importe', amount, 'known_at', known_at)
            FROM distribution
            WHERE ex_date > known_at::date + {EVENT_HORIZON_DAYS} OR ex_date < DATE '{EVENT_MIN_DATE}'""",
        f"Distribución con fecha ex a más de {EVENT_HORIZON_DAYS} días de cuando se supo o anterior a {EVENT_MIN_DATE[:4]} (p. ej., año 2701)",
    ),
    Check(
        "fecha_imposible_evento",
        "corporate_action",
        "bloqueo",
        f"""SELECT instrument_id::text, ex_date, json_build_object('tipo', action_type, 'known_at', known_at)
            FROM corporate_action
            WHERE ex_date > known_at::date + {EVENT_HORIZON_DAYS} OR ex_date < DATE '{EVENT_MIN_DATE}'""",
        f"Evento corporativo con fecha a más de {EVENT_HORIZON_DAYS} días de cuando se supo o anterior a {EVENT_MIN_DATE[:4]}",
    ),
    Check(
        "salto_indice",
        "index_level_daily",
        "aviso",
        f"""WITH c AS (SELECT index_code, valid_from, level,
                              lag(level) OVER (PARTITION BY index_code ORDER BY valid_from) AS prev
                       FROM index_level_daily WHERE quality_flag <> 'cuarentena')
            SELECT index_code, valid_from, json_build_object('ret', level / prev - 1)
            FROM c WHERE prev > 0 AND abs(level / prev - 1) > {INDEX_JUMP}
              AND index_code NOT IN ('BTC_USD', 'ETH_USD')""",
        f"Variación diaria de un índice > {INDEX_JUMP:.0%} (sin cripto)",
    ),
    Check(
        "salto_divisa",
        "fx_rate_daily",
        "aviso",
        f"""WITH c AS (SELECT pair, valid_from, rate,
                              lag(rate) OVER (PARTITION BY pair ORDER BY valid_from) AS prev
                       FROM fx_rate_daily)
            SELECT pair, valid_from, json_build_object('ret', rate / prev - 1)
            FROM c WHERE prev > 0 AND abs(rate / prev - 1) > {FX_JUMP}""",
        f"Variación diaria de un tipo de cambio > {FX_JUMP:.0%}",
    ),
    Check(
        "salto_curva",
        "yield_curve",
        "aviso",
        f"""WITH c AS (SELECT curve_code, tenor_months, valid_from, yield_pct,
                              lag(yield_pct) OVER w AS prev, valid_from - lag(valid_from) OVER w AS gap
                       FROM yield_curve
                       WINDOW w AS (PARTITION BY curve_code, tenor_months ORDER BY valid_from, known_at))
            SELECT curve_code || ':' || tenor_months, valid_from,
                   json_build_object('cambio_pp', yield_pct - prev)
            FROM c WHERE gap BETWEEN 1 AND 5 AND abs(yield_pct - prev) > {CURVE_JUMP_PCT}""",
        "Variación diaria > 100 pb en un plazo de una curva",
    ),
)

# Controles cuyo resultado depende de datos posteriores al dato marcado (mes entero, serie entera,
# vuelta de un episodio, eventos registrados más tarde, fecha de hoy). Sus bloqueos no se pueden
# usar para filtrar acciones en un backtest hasta reescribirlos (condición de entrada de la Fase 6).
NON_CAUSAL: frozenset[str] = frozenset(c.name for c in CHECKS if not c.causal)


@dataclass(frozen=True)
class RunSummary:
    """Lo que cambió en una pasada: incidencias nuevas, reabiertas y resueltas por control y
    gravedad, y las nuevas (o reabiertas) de bloqueo en las entidades vigiladas."""

    opened: dict[str, dict[str, int]]
    resolved: dict[str, dict[str, int]]
    open_counts: dict[str, dict[str, int]]
    watched_blocks: list[tuple[str, str, str, date]]  # (control, tabla, entidad, fecha)


def _bump(acc: dict[str, dict[str, int]], name: str, sev: str, n: int = 1) -> None:
    acc.setdefault(name, {})[sev] = acc.get(name, {}).get(sev, 0) + n


def refresh(engine: sa.Engine, watch: frozenset[str] = frozenset(),
            at: datetime | None = None) -> RunSummary:  # fmt: skip
    """Ejecuta los controles. Cada incidencia que el control devuelve queda abierta (nueva o
    reabierta); la que ya no devuelve (el proveedor corrigió el dato, llegó el split que explicaba
    el salto) se marca resuelta, sin borrarla. Todo en una transacción. `watch`: entidades (p. ej.
    los instrumentos del sistema) cuyos bloqueos nuevos se devuelven aparte para avisar."""
    now = at or datetime.now(UTC)
    opened: dict[str, dict[str, int]] = {}
    resolved: dict[str, dict[str, int]] = {}
    watched: list[tuple[str, str, str, date]] = []
    with engine.begin() as conn:
        for check in CHECKS:
            cols = "entity, valid_from, detail" + ("" if check.severity else ", sev")
            select_sev = f"'{check.severity}'" if check.severity else "s.sev"
            conn.execute(sa.text("DROP TABLE IF EXISTS _qc_cur"))
            conn.execute(sa.text(
                f"""CREATE TEMP TABLE _qc_cur ON COMMIT DROP AS
                    SELECT DISTINCT ON (s.entity, s.valid_from) s.entity, s.valid_from,
                           {select_sev}::text AS severity, s.detail::json AS detail
                    FROM ({check.sql}) AS s({cols})"""))  # fmt: skip
            params = {"name": check.name, "table": check.table, "now": now}
            rows = conn.execute(sa.text(
                """INSERT INTO quality_issue (check_name, table_name, entity, valid_from, severity,
                                              detail, detected_at)
                   SELECT :name, :table, entity, valid_from, severity, detail, :now FROM _qc_cur
                   ON CONFLICT ON CONSTRAINT uq_quality_issue
                   DO UPDATE SET resolved_at = NULL, severity = EXCLUDED.severity,
                                 detail = EXCLUDED.detail,
                                 detected_at = CASE WHEN quality_issue.resolved_at IS NOT NULL
                                                    THEN EXCLUDED.detected_at
                                                    ELSE quality_issue.detected_at END
                   WHERE quality_issue.resolved_at IS NOT NULL
                      OR quality_issue.severity <> EXCLUDED.severity
                   RETURNING entity, valid_from, severity"""), params).all()  # fmt: skip
            for entity, day, sev in rows:
                _bump(opened, check.name, str(sev))
                if sev == "bloqueo" and str(entity) in watch:
                    watched.append((check.name, check.table, str(entity), day))
            gone = conn.execute(sa.text(
                """UPDATE quality_issue q SET resolved_at = :now
                   WHERE q.check_name = :name AND q.table_name = :table AND q.resolved_at IS NULL
                     AND NOT EXISTS (SELECT 1 FROM _qc_cur c
                                     WHERE c.entity = q.entity AND c.valid_from = q.valid_from)
                   RETURNING q.severity"""), params).all()  # fmt: skip
            for (sev,) in gone:
                _bump(resolved, check.name, str(sev))
            conn.execute(sa.text("DROP TABLE _qc_cur"))
            log.info("control", control=check.name, tabla=check.table, nuevas=len(rows),
                     resueltas=len(gone))  # fmt: skip
        counts = conn.execute(sa.text(
            "SELECT check_name, severity, count(*) FROM quality_issue WHERE resolved_at IS NULL"
            " GROUP BY 1, 2")).all()  # fmt: skip
    open_counts: dict[str, dict[str, int]] = {}
    for name, sev, n in counts:
        _bump(open_counts, str(name), str(sev), int(n))
    return RunSummary(opened, resolved, open_counts, sorted(watched))


def run_checks(engine: sa.Engine) -> dict[str, dict[str, int]]:
    """Ejecuta los controles; devuelve {control: {aviso: n, bloqueo: n}} de incidencias abiertas."""
    return refresh(engine).open_counts


# --- Reconciliaciones (informe; sin incidencias) -------------------------------------------------

RECONCILIATIONS: dict[str, str] = {
    "S&P 500: media mensual de cierres de EODHD frente a Shiller": """
        WITH e AS (SELECT date_trunc('month', valid_from)::date m, avg(level) v FROM index_level_daily
                   WHERE index_code = 'SP500' GROUP BY 1),
             s AS (SELECT valid_from m, value v FROM long_history_series
                   WHERE series_code = 'SHILLER_P' AND naturaleza = 'hecho')
        SELECT count(*), avg(abs(e.v / s.v - 1)), max(abs(e.v / s.v - 1)),
               (array_agg(e.m ORDER BY abs(e.v / s.v - 1) DESC))[1]
        FROM e JOIN s USING (m) WHERE e.m < date_trunc('month', current_date)""",
    "Bund 2 años (Bundesbank) frente a la curva AAA del BCE a 2 años, fin de mes (pp)": """
        WITH b AS (SELECT date_trunc('month', valid_from)::date m, yield_pct v FROM yield_curve
                   WHERE curve_code = 'DE_BUND_ZERO' AND tenor_months = 24),
             e AS (SELECT DISTINCT ON (date_trunc('month', valid_from)) date_trunc('month', valid_from)::date m,
                          yield_pct v FROM yield_curve WHERE curve_code = 'EA_AAA' AND tenor_months = 24
                   ORDER BY date_trunc('month', valid_from), valid_from DESC)
        SELECT count(*), avg(abs(b.v - e.v)), max(abs(b.v - e.v)),
               (array_agg(b.m ORDER BY abs(b.v - e.v) DESC))[1]
        FROM b JOIN e USING (m)""",
    "Mercado de EE. UU. de French frente a S&P 500 TR, rentabilidad mensual": """
        WITH lv AS (SELECT DISTINCT ON (date_trunc('month', valid_from)) date_trunc('month', valid_from)::date m,
                           level FROM index_level_daily WHERE index_code = 'SP500_TR'
                    ORDER BY date_trunc('month', valid_from), valid_from DESC),
             sp AS (SELECT m, level / lag(level) OVER (ORDER BY m) - 1 r FROM lv),
             ff AS (SELECT a.valid_from m, (a.value + b.value) / 100 r FROM long_history_series a
                    JOIN long_history_series b ON b.valid_from = a.valid_from AND b.series_code = 'FF_US_RF'
                    WHERE a.series_code = 'FF_US_MKTRF')
        SELECT count(*), avg(abs(sp.r - ff.r)), max(abs(sp.r - ff.r)),
               (array_agg(sp.m ORDER BY abs(sp.r - ff.r) DESC))[1]
        FROM sp JOIN ff USING (m) WHERE sp.r IS NOT NULL""",
}


def run_reconciliations(engine: sa.Engine) -> list[tuple[str, int, float, float, date | None]]:
    out = []
    with engine.connect() as conn:
        for label, sql in RECONCILIATIONS.items():
            n, mean, worst, when = conn.execute(sa.text(sql)).one()
            out.append((label, int(n or 0), float(mean or 0), float(worst or 0), when))
    return out


# --- Informe -------------------------------------------------------------------------------------

SOURCE_SQL = """
    SELECT 'price_daily' t, source, count(*) FROM price_daily GROUP BY 2
    UNION ALL SELECT 'index_level_daily', source, count(*) FROM index_level_daily GROUP BY 2
    UNION ALL SELECT 'fx_rate_daily', source, count(*) FROM fx_rate_daily GROUP BY 2
    UNION ALL SELECT 'yield_curve', source, count(*) FROM yield_curve GROUP BY 2
    UNION ALL SELECT 'macro_observation', source, count(*) FROM macro_observation GROUP BY 2
    UNION ALL SELECT 'long_history_series', source, count(*) FROM long_history_series GROUP BY 2
    UNION ALL SELECT 'distribution', source, count(*) FROM distribution GROUP BY 2
    UNION ALL SELECT 'corporate_action', source, count(*) FROM corporate_action GROUP BY 2
    UNION ALL SELECT 'risk_free_rate', source, count(*) FROM risk_free_rate GROUP BY 2
    UNION ALL SELECT 'ftt_eligibility', source, count(*) FROM ftt_eligibility GROUP BY 2
"""
FLAG_SQL = """
    SELECT 'price_daily', quality_flag, count(*) FROM price_daily GROUP BY 2
    UNION ALL SELECT 'macro_observation', quality_flag, count(*) FROM macro_observation GROUP BY 2
    UNION ALL SELECT 'long_history_series', quality_flag, count(*) FROM long_history_series GROUP BY 2
    UNION ALL SELECT 'long_history_series:' || naturaleza, '', count(*) FROM long_history_series GROUP BY 1
"""
TOP_SQL = """
    SELECT entity, count(*) FROM quality_issue WHERE check_name = :c AND resolved_at IS NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 5
"""


def _fmt(x: float, pct: bool) -> str:
    text = f"{x * 100:.2f} %" if pct else f"{x:.2f} pp"
    return text.replace(".", ",")


def _n(x: int) -> str:
    return f"{x:,}".replace(",", ".")


def render(engine: sa.Engine, counts: dict[str, dict[str, int]], recon: list) -> str:  # type: ignore[type-arg]
    today = datetime.now(UTC).date().isoformat()
    lines = [
        f"# Informe de calidad por fuente ({today})",
        "",
        "Generado por `inversion.quality.checks`. Incidencias en `quality_issue` (versión vigente de cada dato).",
        "`bloqueo`: el backtester y los modelos excluyen el dato; `aviso`: se usa, pero queda señalado.",
        "Umbrales fijos en `docs/plan_hito_0_5.md`.",
        "",
        "## Volumen por fuente",
        "",
        "| Tabla | Fuente | Filas |",
        "|---|---|---:|",
    ]
    with engine.connect() as conn:
        for t, src, n in conn.execute(sa.text(SOURCE_SQL + " ORDER BY 1, 2")).all():
            lines.append(f"| {t} | {src} | {_n(int(n))} |")
        lines += [
            "",
            "## Marcas de calidad y naturaleza",
            "",
            "| Tabla | Marca | Filas |",
            "|---|---|---:|",
        ]
        for t, flag, n in conn.execute(sa.text(FLAG_SQL + " ORDER BY 1, 2")).all():
            lines.append(f"| {t} | {flag} | {_n(int(n))} |")
        lines += [
            "",
            "## Incidencias por control",
            "",
            "| Control | Tabla | Descripción | Bloqueo | Aviso | Entidades con más incidencias |",
            "|---|---|---|---:|---:|---|",
        ]
        for c in CHECKS:
            by = counts.get(c.name, {})
            top = conn.execute(sa.text(TOP_SQL), {"c": c.name}).all()
            top_txt = ", ".join(f"{e} ({n})" for e, n in top) if top else "—"
            lines.append(
                f"| `{c.name}` | {c.table} | {c.description.replace('|', chr(92) + '|')} | {_n(by.get('bloqueo', 0))} |"
                f" {_n(by.get('aviso', 0))} | {top_txt} |"
            )
    lines += [
        "",
        "## Reconciliaciones con una segunda fuente",
        "",
        "| Comparación | Meses | Diferencia media | Peor diferencia | Peor mes |",
        "|---|---:|---:|---:|---|",
    ]
    for label, n, mean, worst, when in recon:
        pct = "pp" not in label
        lines.append(f"| {label} | {n} | {_fmt(mean, pct)} | {_fmt(worst, pct)} | {when or '—'} |")
    return "\n".join(lines) + "\n"


MANUAL_MARKER = "## Lectura (revisada a mano"


def main() -> None:
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    counts = run_checks(engine)
    recon = run_reconciliations(engine)
    out = REPO_ROOT / "docs" / "calidad" / f"{datetime.now(UTC).date().isoformat()}_calidad.md"
    manual = ""
    if out.exists():
        text = out.read_text()
        if (i := text.find(MANUAL_MARKER)) >= 0:
            manual = "\n" + text[i:]
    out.write_text(render(engine, counts, recon) + manual)
    print(out)
    print(json.dumps(counts, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
