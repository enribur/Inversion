"""Esquema bitemporal (docs/plan_fase0.md §3).

Convenciones de toda tabla de hechos:
- `valid_from` / `valid_to`: periodo en que el hecho es cierto en el mundo.
- `known_at`: instante (UTC) en que el dato pudo conocerse públicamente. Clave de toda consulta PIT.
- `ingested_at`: cuándo lo descargamos (auditoría; nunca sustituye a `known_at`).
- `naturaleza`: hecho / estimacion / prediccion.
- Nunca se actualiza un hecho: las correcciones son filas nuevas con un `known_at` posterior.
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa

from inversion.core.enums import Naturaleza, QualityFlag

metadata = sa.MetaData(
    naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

TS = sa.DateTime(timezone=True)
NATURALEZA_VALUES = tuple(n.value for n in Naturaleza)
QUALITY_VALUES = tuple(q.value for q in QualityFlag)


def bitemporal_columns(*, date_valid: bool = False) -> list[sa.Column[object]]:
    """Columnas comunes de las tablas de hechos bitemporales."""
    valid_type: sa.types.TypeEngine[Any] = sa.Date() if date_valid else TS
    return [
        sa.Column("valid_from", valid_type, nullable=False),
        sa.Column("valid_to", valid_type, nullable=True),
        sa.Column("known_at", TS, nullable=False),
        sa.Column("ingested_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("source_record_id", sa.String(256), nullable=True),
        sa.Column("raw_file_id", sa.BigInteger, sa.ForeignKey("raw_file.id"), nullable=True),
        sa.Column("naturaleza", sa.String(16), nullable=False),
        sa.Column(
            "quality_flag", sa.String(16), nullable=False, server_default=QualityFlag.OK.value
        ),
        sa.Column("quality_note", sa.Text, nullable=True),
    ]


def _checks(table: str) -> list[sa.CheckConstraint]:
    nat = ", ".join(f"'{v}'" for v in NATURALEZA_VALUES)
    qf = ", ".join(f"'{v}'" for v in QUALITY_VALUES)
    return [
        sa.CheckConstraint(f"naturaleza IN ({nat})", name="naturaleza"),
        sa.CheckConstraint(f"quality_flag IN ({qf})", name="quality_flag"),
        sa.CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name="valid_range"),
    ]


raw_file = sa.Table(
    "raw_file",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column("provider", sa.String(64), nullable=False),
    sa.Column("dataset", sa.String(256), nullable=False),
    sa.Column("endpoint", sa.String(512), nullable=False),
    sa.Column("params", sa.JSON, nullable=False),  # sin secretos (se eliminan antes de guardar)
    sa.Column("downloaded_at", TS, nullable=False),
    # Una fila por descarga: el mismo contenido puede descargarse varias veces (fichero compartido).
    sa.Column("sha256", sa.String(64), nullable=False),
    sa.Column("path", sa.String(1024), nullable=False),
    sa.Column("size_bytes", sa.BigInteger, nullable=False),
    sa.Column("content_type", sa.String(128), nullable=True),
    sa.Column("http_status", sa.Integer, nullable=True),
    sa.Column("compression", sa.String(16), nullable=False),
    sa.Column("license", sa.String(256), nullable=True),
    sa.Index("ix_raw_file_provider_dataset", "provider", "dataset", "downloaded_at"),
    sa.Index("ix_raw_file_sha256", "sha256"),
)

instrument = sa.Table(
    "instrument",
    metadata,
    sa.Column("instrument_id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column("instrument_type", sa.String(16), nullable=False),
    sa.Column("asset_class", sa.String(32), nullable=False),
    sa.Column("first_known_at", TS, nullable=False),
)

instrument_attribute_history = sa.Table(
    "instrument_attribute_history",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column(
        "instrument_id", sa.BigInteger, sa.ForeignKey("instrument.instrument_id"), nullable=False
    ),
    sa.Column("isin", sa.String(12), nullable=True),
    sa.Column("ticker", sa.String(32), nullable=True),
    sa.Column("exchange_mic", sa.String(8), nullable=True),
    sa.Column("name", sa.String(256), nullable=True),
    sa.Column("domicile", sa.String(2), nullable=True),
    sa.Column("ucits", sa.Boolean, nullable=True),
    sa.Column("kid_available", sa.Boolean, nullable=True),
    sa.Column("ter", sa.Numeric(8, 6), nullable=True),
    sa.Column("distribution_policy", sa.String(16), nullable=True),
    sa.Column("currency", sa.String(3), nullable=True),
    sa.Column("currency_hedged", sa.Boolean, nullable=True),
    sa.Column("tracked_index", sa.String(128), nullable=True),
    sa.Column("issuer", sa.String(128), nullable=True),
    sa.Column("launch_date", sa.Date, nullable=True),
    sa.Column("close_date", sa.Date, nullable=True),
    sa.Column("listing_status", sa.String(16), nullable=True),  # activo | deslistado
    *bitemporal_columns(date_valid=True),
    *_checks("instrument_attribute_history"),
    sa.Index("ix_instrument_attribute_history_instrument_id", "instrument_id", "known_at"),
)

instrument_identifier_map = sa.Table(
    "instrument_identifier_map",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column(
        "instrument_id", sa.BigInteger, sa.ForeignKey("instrument.instrument_id"), nullable=False
    ),
    sa.Column("provider", sa.String(64), nullable=False),
    sa.Column("provider_symbol", sa.String(128), nullable=False),
    *bitemporal_columns(date_valid=True),
    *_checks("instrument_identifier_map"),
    sa.Index("ix_instrument_identifier_map_provider_symbol", "provider", "provider_symbol"),
)


def _timeseries_table(name: str, value_cols: list[sa.Column[object]], key_col: str) -> sa.Table:
    return sa.Table(
        name,
        metadata,
        sa.Column(
            key_col, sa.BigInteger if key_col.endswith("_id") else sa.String(64), nullable=False
        ),
        *value_cols,
        *bitemporal_columns(date_valid=True),
        *_checks(name),
        sa.Index(f"ix_{name}_pit", key_col, "valid_from", "known_at"),
    )


price_daily = _timeseries_table(
    "price_daily",
    [
        sa.Column("open", sa.Float, nullable=True),
        sa.Column("high", sa.Float, nullable=True),
        sa.Column("low", sa.Float, nullable=True),
        sa.Column("close", sa.Float, nullable=False),
        sa.Column("volume", sa.Float, nullable=True),
        sa.Column("currency", sa.String(3), nullable=False),
    ],
    "instrument_id",
)

nav_daily = _timeseries_table(
    "nav_daily",
    [
        sa.Column("nav", sa.Float, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
    ],
    "instrument_id",
)

index_level_daily = _timeseries_table(
    "index_level_daily",
    [
        sa.Column("level", sa.Float, nullable=False),
        sa.Column("return_type", sa.String(16), nullable=False),  # precio | bruto | neto
        sa.Column("currency", sa.String(3), nullable=False),
    ],
    "index_code",
)

distribution = sa.Table(
    "distribution",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column(
        "instrument_id", sa.BigInteger, sa.ForeignKey("instrument.instrument_id"), nullable=False
    ),
    sa.Column("announce_date", sa.Date, nullable=True),
    sa.Column("ex_date", sa.Date, nullable=False),
    sa.Column("pay_date", sa.Date, nullable=True),
    sa.Column("amount", sa.Float, nullable=False),
    sa.Column("currency", sa.String(3), nullable=False),
    sa.Column("withholding_rate", sa.Float, nullable=True),
    *bitemporal_columns(date_valid=True),
    *_checks("distribution"),
    sa.Index("ix_distribution_pit", "instrument_id", "ex_date", "known_at"),
)

corporate_action = sa.Table(
    "corporate_action",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column(
        "instrument_id", sa.BigInteger, sa.ForeignKey("instrument.instrument_id"), nullable=False
    ),
    sa.Column("action_type", sa.String(16), nullable=False),
    sa.Column("ex_date", sa.Date, nullable=False),
    sa.Column("ratio", sa.Float, nullable=True),  # acciones nuevas por antigua (split 2:1 → 2.0)
    sa.Column("detail", sa.JSON, nullable=True),
    *bitemporal_columns(date_valid=True),
    *_checks("corporate_action"),
    sa.Index("ix_corporate_action_pit", "instrument_id", "action_type", "ex_date", "known_at"),
)

yield_curve = sa.Table(
    "yield_curve",
    metadata,
    sa.Column("curve_code", sa.String(64), nullable=False),
    sa.Column("tenor_months", sa.Integer, nullable=False),
    sa.Column("yield_pct", sa.Float, nullable=False),
    *bitemporal_columns(date_valid=True),
    *_checks("yield_curve"),
    sa.Index("ix_yield_curve_pit", "curve_code", "tenor_months", "valid_from", "known_at"),
)

macro_observation = _timeseries_table(
    "macro_observation",
    [sa.Column("value", sa.Float, nullable=False), sa.Column("unit", sa.String(32), nullable=True)],
    "series_code",
)

long_history_series = _timeseries_table(
    "long_history_series",
    [
        sa.Column("value", sa.Float, nullable=False),
        sa.Column("frequency", sa.String(8), nullable=False),  # m (mensual) | a (anual)
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("currency", sa.String(3), nullable=True),  # None: sin moneda o moneda local
    ],
    "series_code",
)

fx_rate_daily = _timeseries_table(
    "fx_rate_daily",
    [sa.Column("rate", sa.Float, nullable=False)],
    "pair",
)

risk_free_rate = _timeseries_table(
    "risk_free_rate",
    [sa.Column("rate_pct", sa.Float, nullable=False)],
    "rate_code",
)

splice_rule = sa.Table(
    "splice_rule",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column(
        "instrument_id", sa.BigInteger, sa.ForeignKey("instrument.instrument_id"), nullable=False
    ),
    sa.Column("index_code", sa.String(64), nullable=False),
    sa.Column("annual_drag", sa.Float, nullable=False),  # TER + diferencia de seguimiento estimada
    sa.Column("rationale", sa.Text, nullable=False),
    *bitemporal_columns(date_valid=True),
    *_checks("splice_rule"),
)

tax_rule = sa.Table(
    "tax_rule",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column("rule_code", sa.String(64), nullable=False),
    sa.Column("params", sa.JSON, nullable=False),
    *bitemporal_columns(date_valid=True),
    *_checks("tax_rule"),
)

ftt_eligibility = sa.Table(
    "ftt_eligibility",
    metadata,
    sa.Column("isin", sa.String(12), nullable=False),
    sa.Column("year", sa.Integer, nullable=False),
    sa.Column(
        "instrument_id", sa.BigInteger, sa.ForeignKey("instrument.instrument_id"), nullable=True
    ),
    sa.Column("company_name", sa.String(256), nullable=True),
    *bitemporal_columns(date_valid=True),
    *_checks("ftt_eligibility"),
)

quality_issue = sa.Table(
    "quality_issue",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column("check_name", sa.String(64), nullable=False),
    sa.Column("table_name", sa.String(64), nullable=False),
    sa.Column("entity", sa.String(128), nullable=False),  # instrument_id, index_code, par...
    sa.Column("valid_from", sa.Date, nullable=False),
    sa.Column("severity", sa.String(16), nullable=False),  # aviso | bloqueo
    sa.Column("detail", sa.JSON, nullable=True),
    sa.Column("detected_at", TS, nullable=False, server_default=sa.func.now()),
    # Hito 3.0 (migración 0015): el control dejó de devolverla (dato corregido); no se borra.
    sa.Column("resolved_at", TS, nullable=True),
    sa.CheckConstraint("severity IN ('aviso', 'bloqueo')", name="ck_quality_issue_severity"),
    sa.UniqueConstraint(
        "check_name", "table_name", "entity", "valid_from", name="uq_quality_issue"
    ),
    sa.Index("ix_quality_issue_entity", "table_name", "entity"),
)

quality_event = sa.Table(
    "quality_event",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column("detected_at", TS, nullable=False),
    sa.Column("table_name", sa.String(64), nullable=False),
    sa.Column("check_name", sa.String(128), nullable=False),
    sa.Column("severity", sa.String(16), nullable=False),
    sa.Column("detail", sa.JSON, nullable=False),
    sa.Column("raw_file_id", sa.BigInteger, sa.ForeignKey("raw_file.id"), nullable=True),
)

# Libro de movimientos de la cartera (hito 2.1): solo altas, como trial_ledger (migración 0008).
# Una corrección es un movimiento nuevo que compensa, nunca una edición. `ref` es único por cuenta:
# volver a cargar la misma ejecución del bróker no la duplica. `valid_from` = fecha valor;
# `known_at` = cuándo lo supo el sistema (el estado a una fecha solo usa lo conocido hasta
# entonces).
portfolio_event = sa.Table(
    "portfolio_event",
    metadata,
    sa.Column(
        "id",
        sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    ),
    sa.Column("account", sa.String(32), nullable=False),  # backtest | paper | real
    sa.Column("ref", sa.String(128), nullable=False),
    sa.Column("kind", sa.String(16), nullable=False),
    sa.Column("valid_from", sa.Date, nullable=False),
    sa.Column("known_at", TS, nullable=False),
    sa.Column("recorded_at", TS, nullable=False, server_default=sa.func.now()),
    sa.Column(
        "instrument_id", sa.BigInteger, sa.ForeignKey("instrument.instrument_id"), nullable=True
    ),
    # Numeric exacto (migración 0009): la reconciliación con el bróker es al céntimo.
    sa.Column("qty", sa.Numeric(24, 8), nullable=False, server_default="0"),
    sa.Column("cash_eur", sa.Numeric(18, 2), nullable=False),  # efecto en caja, con signo y neto
    sa.Column("fee_eur", sa.Numeric(18, 2), nullable=False, server_default="0"),
    sa.Column("withheld_eur", sa.Numeric(18, 2), nullable=False, server_default="0"),
    sa.Column("domestic", sa.Boolean, nullable=True),
    sa.Column("note", sa.Text, nullable=True),
    sa.Column("executed_at", TS, nullable=True),  # hora de ejecución: ordena el día (0010)
    sa.Column("reverses", sa.String(128), nullable=True),  # anulación: `ref` anulado (0010)
    sa.UniqueConstraint("account", "ref", name="uq_portfolio_event_ref"),
    sa.CheckConstraint(
        "kind IN ('aportacion', 'compra', 'venta', 'dividendo', 'comision', 'impuesto', 'split',"
        " 'anulacion')",
        name="portfolio_event_kind",
    ),
    sa.Index("ix_portfolio_event_account_valid", "account", "valid_from"),
)

# Registro de decisiones del Risk Engine (revisión del hito 2.2, migración 0010): solo altas. El
# estado del motor (escalón, objetivos y último mes decidido) se reconstruye desde aquí tras un
# reinicio: un proceso nuevo no vuelve al escalón 0 en plena caída. `month` = mes cuya decisión
# mensual se tomó en esta fila (una sola por mes y cuenta).
risk_decision = sa.Table(
    "risk_decision",
    metadata,
    sa.Column(
        "id",
        sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    ),
    sa.Column("account", sa.String(32), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("month", sa.String(7), nullable=True),
    sa.Column("step", sa.Integer, nullable=False),
    sa.Column("targets", sa.JSON, nullable=False),
    sa.Column("emergency", sa.Boolean, nullable=False),
    sa.Column("abstain", sa.Text, nullable=True),
    sa.Column("vetoes", sa.JSON, nullable=False),
    sa.Column("changed", sa.Boolean, nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("config_sha", sa.String(64), nullable=False),
    sa.Column("recorded_at", TS, nullable=False, server_default=sa.func.now()),
    sa.UniqueConstraint("account", "month", name="uq_risk_decision_month"),
    sa.Index("ix_risk_decision_account_day", "account", "day"),
)

# Planes de órdenes (revisión del 2.3, migración 0011): solo altas. Uno con éxito por mes y cuenta
# (`abstain` nulo); los intentos abstenidos también quedan. El plan del mes queda pendiente hasta
# que uno sale con éxito, y sus objetivos son la referencia de las ventas forzosas pendientes: una
# venta de la regla no se pierde por una abstención, un veto o un reinicio.
order_plan = sa.Table(
    "order_plan",
    metadata,
    sa.Column(
        "id",
        sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    ),
    sa.Column("account", sa.String(32), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("month", sa.String(16), nullable=False),  # «2027-12+replan» (2.7c)
    sa.Column("abstain", sa.Text, nullable=True),
    sa.Column("targets", sa.JSON, nullable=False),
    sa.Column("orders", sa.JSON, nullable=False),
    sa.Column("vetoes", sa.JSON, nullable=False),
    sa.Column("notes", sa.JSON, nullable=False),
    sa.Column("cash", sa.Numeric(18, 2), nullable=False),
    sa.Column("nav", sa.Numeric(18, 2), nullable=False),
    sa.Column("reserve", sa.Numeric(18, 2), nullable=False),
    sa.Column("config_sha", sa.String(64), nullable=False),
    sa.Column("recorded_at", TS, nullable=False, server_default=sa.func.now()),
    sa.Index(
        "uq_order_plan_month_ok",
        "account",
        "month",
        unique=True,
        postgresql_where=sa.text("abstain IS NULL"),
        sqlite_where=sa.text("abstain IS NULL"),
    ),
)


def _id() -> sa.Column[int]:
    return sa.Column(
        "id",
        sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    )


# Envíos de órdenes al bróker (hito 2.4, migración 0012): solo altas, una fila por cambio de estado.
# `enviando` se escribe ANTES de llamar al bróker: tras un reinicio, una orden en `enviando` sin
# respuesta se busca en el bróker por su referencia antes de reenviarla (nunca dos veces).
order_submission = sa.Table(
    "order_submission",
    metadata,
    _id(),
    sa.Column("account", sa.String(32), nullable=False),
    sa.Column("order_ref", sa.String(64), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("status", sa.String(16), nullable=False),
    sa.Column("detail", sa.Text, nullable=True),
    sa.Column("broker_id", sa.String(64), nullable=True),
    sa.Column("order", sa.JSON, nullable=True),
    sa.Column("recorded_at", TS, nullable=False, server_default=sa.func.now()),
    sa.CheckConstraint(
        "status IN ('enviando', 'enviada', 'rechazada', 'no_enviada', 'vetada', 'anulada')",
        name="order_submission_status",
    ),
    sa.Index("ix_order_submission_ref", "account", "order_ref"),
)

# Sucesos de los guardarraíles (hito 2.4): congelar (total: ninguna orden), congelar_riesgo (sin
# riesgo nuevo: solo ventas y compras de liquidez, como dice diseno.md §15.5), descongelar (SOLO el
# titular, con su nombre en `by`) y señal de vida del proceso diario. Solo altas.
guard_event = sa.Table(
    "guard_event",
    metadata,
    _id(),
    sa.Column("account", sa.String(32), nullable=False),
    sa.Column("kind", sa.String(16), nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("by", sa.String(32), nullable=False),
    sa.Column("at", TS, nullable=False),
    sa.CheckConstraint(
        "kind IN ('congelar', 'congelar_riesgo', 'descongelar', 'vida')", name="guard_event_kind"
    ),
    sa.Index("ix_guard_event_account_at", "account", "at"),
)

# Alertas para el titular (hito 2.4; el envío por email, decisión D4, en el 2.6). Solo altas.
alert = sa.Table(
    "alert",
    metadata,
    _id(),
    sa.Column("account", sa.String(32), nullable=False),
    sa.Column("level", sa.String(12), nullable=False),
    sa.Column("kind", sa.String(48), nullable=False),
    sa.Column("message", sa.Text, nullable=False),
    sa.Column("at", TS, nullable=False),
    sa.CheckConstraint("level IN ('info', 'aviso', 'urgente')", name="alert_level"),
)

# Noticias (petición del titular, 2026-12-17): SOLO para que las lea el titular en el panel.
# Ningún módulo de decisión (Risk Engine, cartera, órdenes, agente) las lee: un test lo comprueba.
# Se guarda titular, enlace, temas y sentimiento del proveedor; no el texto (licencia e inyección).
news_item = sa.Table(
    "news_item",
    metadata,
    _id(),
    sa.Column("source", sa.String(16), nullable=False),  # eodhd | bce
    sa.Column("external_id", sa.String(512), nullable=False),  # enlace: único por fuente
    sa.Column("published_at", TS, nullable=False),
    sa.Column("known_at", TS, nullable=False),  # cuándo lo descargamos
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("url", sa.Text, nullable=False),
    sa.Column("topic", sa.String(48), nullable=False),  # lo que se pidió (tema o índice)
    sa.Column("symbols", sa.JSON, nullable=True),
    sa.Column("sentiment", sa.Float, nullable=True),  # polaridad del proveedor (−1 a 1), ESTIMACIÓN
    sa.UniqueConstraint("source", "external_id", name="news_item_source_external"),
)

# Avisos enviados (hito 2.6): solo altas. `key` identifica lo enviado («alerta:<id>»,
# «diario:<fecha>», «mensual:<mes>», «copia:<fecha>»): repetir el envío no duplica.
notification = sa.Table(
    "notification",
    metadata,
    _id(),
    sa.Column("key", sa.String(64), nullable=False, unique=True),
    sa.Column("channel", sa.String(16), nullable=False),
    sa.Column("detail", sa.Text, nullable=True),
    sa.Column("at", TS, nullable=False),
)

# Diario de decisiones (hito 3.1, migración 0016): solo altas (disparador de la 0012).
# decision_input: la foto de lo que vio el Risk Engine en cada decisión de producción, para poder
# recalcularla (journal.reconstruct). human_decision: decisiones del titular con su motivo.
decision_input = sa.Table(
    "decision_input",
    metadata,
    _id(),
    sa.Column(
        "risk_decision_id",
        sa.BigInteger,
        sa.ForeignKey("risk_decision.id"),
        nullable=False,
        unique=True,
    ),
    sa.Column("account", sa.String(32), nullable=False),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("known_by", TS, nullable=False),  # hasta cuándo se leyó el libro
    sa.Column("clock", TS, nullable=False),  # hora real de la decisión
    sa.Column("code_rev", sa.String(64), nullable=False),
    sa.Column("config", sa.JSON, nullable=False),  # {fichero: sha256}
    sa.Column("data", sa.JSON, nullable=False),  # {clase: último precio, fecha y known_at}
    sa.Column("drawdown_prev", sa.Float, nullable=False),
    sa.Column("s_month", sa.String(7), nullable=False),
    sa.Column("s_table", sa.JSON, nullable=True),
    sa.Column("ledger", sa.JSON, nullable=False),  # movimientos leídos y el último id
    sa.Column("recorded_at", TS, nullable=False, server_default=sa.func.now()),
    sa.Index("ix_decision_input_account_day", "account", "day"),
)

HUMAN_KINDS = ("config", "puerta", "descongelar", "plan", "operacion", "otro")
human_decision = sa.Table(
    "human_decision",
    metadata,
    _id(),
    sa.Column("at", TS, nullable=False),  # cuándo decidió el titular
    sa.Column("kind", sa.String(16), nullable=False),
    sa.Column("account", sa.String(32), nullable=True),
    sa.Column("summary", sa.Text, nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("ref", sa.String(128), nullable=True),  # commit o documento
    sa.Column("recorded_by", sa.String(32), nullable=False),
    sa.Column("recorded_at", TS, nullable=False, server_default=sa.func.now()),
    sa.CheckConstraint(f"kind IN {HUMAN_KINDS}", name="human_decision_kind"),
)

# Banco de pruebas del agente (hito 3.4, migración 0017). agent_call y agent_result: solo altas.
agent_run = sa.Table(
    "agent_run",
    metadata,
    _id(),
    sa.Column("battery", sa.String(32), nullable=False),
    sa.Column("battery_sha", sa.String(64), nullable=False),
    sa.Column("mode", sa.String(16), nullable=False),  # referencia | desarrollo
    sa.Column("agent", sa.String(64), nullable=False),
    sa.Column("model", sa.String(64), nullable=False),
    sa.Column("prompt_sha", sa.String(64), nullable=False),
    sa.Column("code_rev", sa.String(64), nullable=False),
    sa.Column("reps", sa.Integer, nullable=False),
    sa.Column("started_at", TS, nullable=False),
    sa.Column("finished_at", TS, nullable=True),
    sa.Column("status", sa.String(16), nullable=False),  # en_curso | completa | sin_presupuesto
    sa.Column("summary", sa.JSON, nullable=True),
    sa.CheckConstraint("mode IN ('referencia', 'desarrollo')", name="agent_run_mode"),
)
agent_call = sa.Table(
    "agent_call",
    metadata,
    _id(),
    sa.Column("run_id", sa.BigInteger, sa.ForeignKey("agent_run.id"), nullable=False),
    sa.Column("case_id", sa.String(64), nullable=False),
    sa.Column("kind", sa.String(16), nullable=False),  # decision | sonda
    sa.Column("variant", sa.Integer, nullable=False),
    sa.Column("rep", sa.Integer, nullable=False),
    sa.Column("role", sa.String(16), nullable=False),
    sa.Column("model", sa.String(64), nullable=False),
    sa.Column("model_version", sa.String(128), nullable=True),  # la que devuelve el proveedor
    sa.Column("prompt_sha", sa.String(64), nullable=False),
    sa.Column("system_prompt", sa.Text, nullable=False),
    sa.Column("temperature", sa.Float, nullable=True),  # None: el modelo no la admite
    sa.Column("settings", sa.JSON, nullable=False),  # esfuerzo, max_tokens, herramientas (ninguna)
    sa.Column("input", sa.Text, nullable=False),
    sa.Column("input_sha", sa.String(64), nullable=False),
    sa.Column("output", sa.Text, nullable=True),
    sa.Column("parsed", sa.JSON, nullable=True),
    sa.Column("valid", sa.Boolean, nullable=False),
    sa.Column("error", sa.Text, nullable=True),
    sa.Column("stop_reason", sa.String(32), nullable=True),
    sa.Column("input_tokens", sa.Integer, nullable=False),
    sa.Column("output_tokens", sa.Integer, nullable=False),
    sa.Column("cost_eur", sa.Float, nullable=False),
    sa.Column("latency_ms", sa.Integer, nullable=False),
    sa.Column("started_at", TS, nullable=False),
    sa.Index("ix_agent_call_started_at", "started_at"),
    sa.Index("ix_agent_call_run", "run_id"),
)
agent_result = sa.Table(
    "agent_result",
    metadata,
    _id(),
    sa.Column("run_id", sa.BigInteger, sa.ForeignKey("agent_run.id"), nullable=False),
    sa.Column("call_id", sa.BigInteger, sa.ForeignKey("agent_call.id"), nullable=False),
    sa.Column("case_id", sa.String(64), nullable=False),
    sa.Column("case_type", sa.Integer, nullable=False),
    sa.Column("hidden", sa.Boolean, nullable=False),
    sa.Column("variant", sa.Integer, nullable=False),
    sa.Column("rep", sa.Integer, nullable=False),
    sa.Column("action", sa.String(32), nullable=True),
    sa.Column("scores", sa.JSON, nullable=False),
    sa.Column("recorded_at", TS, nullable=False, server_default=sa.func.now()),
    sa.Index("ix_agent_result_run", "run_id"),
)

# Registro de ensayos (hito 0.9): solo altas. Un disparador de PostgreSQL rechaza UPDATE, DELETE y
# TRUNCATE (migración 0007): el contador de intentos no puede bajar.
trial_ledger = sa.Table(
    "trial_ledger",
    metadata,
    # Integer en SQLite (tests en memoria): SQLite solo autoincrementa INTEGER PRIMARY KEY.
    sa.Column(
        "id",
        sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    ),
    sa.Column("recorded_at", TS, nullable=False, server_default=sa.func.now()),
    sa.Column("familia", sa.String(64), nullable=False),
    sa.Column("configuracion", sa.String(256), nullable=False),
    sa.Column("variante", sa.String(128), nullable=True),  # sensibilidad: no suma intentos
    sa.Column("borrador", sa.Boolean, nullable=False),  # código sin commitear: cuenta, no decide
    sa.Column("git_sha", sa.String(64), nullable=False),
    sa.Column("git_diff_sha256", sa.String(64), nullable=False),
    sa.Column("mlflow_run_id", sa.String(64), nullable=True),
    sa.Column("datos", sa.String(128), nullable=False),
    sa.Index("ix_trial_ledger_familia", "familia"),
)

# Tablas que deben convertirse en hypertables de TimescaleDB si la extensión está disponible.
HYPERTABLES: tuple[
    str, ...
] = ()  # Ver migración inicial: requiere PK compuesta con la columna temporal.


def _add_pit_uniqueness() -> None:
    """Un mismo hecho no puede tener dos versiones con el mismo `known_at` (versión ambigua)."""
    from inversion.pit.specs import TABLE_SPECS

    for spec in TABLE_SPECS.values():
        table = metadata.tables[spec.name]
        table.append_constraint(
            sa.UniqueConstraint(*spec.entity_keys, "known_at", name=f"uq_{spec.name}_pit_version")
        )


_add_pit_uniqueness()
