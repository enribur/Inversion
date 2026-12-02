"""Especificación point-in-time de cada tabla bitemporal.

`entity_keys` identifican un hecho (sin `known_at`): la consulta PIT devuelve, para cada entidad,
la versión con el mayor `known_at <= as_of`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TableSpec:
    name: str
    entity_keys: tuple[str, ...]
    value_columns: tuple[str, ...]


TABLE_SPECS: dict[str, TableSpec] = {
    s.name: s
    for s in (
        TableSpec(
            "price_daily",
            ("instrument_id", "valid_from"),
            ("open", "high", "low", "close", "volume", "currency"),
        ),
        TableSpec("nav_daily", ("instrument_id", "valid_from"), ("nav", "currency")),
        TableSpec(
            "index_level_daily", ("index_code", "valid_from"), ("level", "return_type", "currency")
        ),
        TableSpec(
            "distribution",
            ("instrument_id", "ex_date"),
            ("announce_date", "pay_date", "amount", "currency", "withholding_rate"),
        ),
        TableSpec(
            "corporate_action", ("instrument_id", "action_type", "ex_date"), ("ratio", "detail")
        ),
        TableSpec("yield_curve", ("curve_code", "tenor_months", "valid_from"), ("yield_pct",)),
        TableSpec("macro_observation", ("series_code", "valid_from"), ("value", "unit")),
        TableSpec(
            "long_history_series",
            ("series_code", "valid_from"),
            ("value", "frequency", "unit", "currency"),
        ),
        TableSpec("fx_rate_daily", ("pair", "valid_from"), ("rate",)),
        TableSpec("risk_free_rate", ("rate_code", "valid_from"), ("rate_pct",)),
        TableSpec(
            "instrument_attribute_history",
            ("instrument_id", "valid_from"),
            (
                "isin",
                "ticker",
                "exchange_mic",
                "name",
                "domicile",
                "ucits",
                "kid_available",
                "ter",
                "distribution_policy",
                "currency",
                "currency_hedged",
                "tracked_index",
                "issuer",
                "launch_date",
                "close_date",
                "listing_status",
            ),
        ),
        TableSpec(
            "splice_rule",
            ("instrument_id", "index_code", "valid_from"),
            ("annual_drag", "rationale"),
        ),
        TableSpec("tax_rule", ("rule_code", "valid_from"), ("params",)),
        TableSpec(
            "ftt_eligibility", ("isin", "valid_from"), ("year", "instrument_id", "company_name")
        ),
    )
}


def get_spec(table: str) -> TableSpec:
    try:
        return TABLE_SPECS[table]
    except KeyError as exc:
        raise KeyError(f"tabla sin especificación PIT: {table}") from exc
