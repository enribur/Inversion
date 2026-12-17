"""Carga del `Market` desde PostgreSQL (hito 0.6).

Toma la ÚLTIMA versión de cada dato (para ejecutar y valorar) y excluye las sesiones bloqueadas
por los controles de calidad. Las estrategias del motor deciden con `SqlPitReader` y su fecha, pero
el runtime (y con él el gemelo y la puerta del 2.7) también lee de aquí la fecha del último precio,
los cierres de los guardarraíles y los precios del plan. En producción coincide con lo conocido
(se carga cada día); en el backtest no: medido el 2026-12-08, 7 de ~23.000 cierres de los ETF del
sistema se revisaron después de la decisión (auditoría 2026-12-08, D1; test en
tests/lookahead/test_decision_inputs.py). Los bloqueos de calidad no tienen `known_at` (D4).
El tipo de instrumento (acción o ETF) sale de `instrument.instrument_type`.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

import sqlalchemy as sa

from inversion.backtest.market import Bar, InstrumentInfo, Market, build_bars, normalize_currency
from inversion.core.config import _load_yaml, config_dir
from inversion.quality.checks import NON_CAUSAL

LATEST = """
    SELECT DISTINCT ON ({keys}) * FROM {table}
    WHERE {where}
    ORDER BY {keys}, known_at DESC
"""

WARMUP_DAYS = 400  # precios previos al inicio para el estimador del spread (≈ 270 sesiones)


class LookaheadRisk(RuntimeError):
    """Usar el dato (o excluirlo) dependería de información posterior a la fecha de decisión."""


def _isin_aliases() -> dict[str, list[tuple[date, str]]]:
    raw = _load_yaml(config_dir() / "isin_historico.yaml")
    out: dict[str, list[tuple[date, str]]] = defaultdict(list)
    if isinstance(raw, dict):
        for a in raw.get("aliases", []):
            out[str(a["symbol"])].append((date.fromisoformat(str(a["valid_to"])), str(a["isin"])))
    return out


def symbol_ids(engine: sa.Engine, symbols: list[str]) -> dict[str, int]:
    with engine.connect() as conn:
        rows = conn.execute(
            sa.text(
                "SELECT provider_symbol, instrument_id FROM instrument_identifier_map"
                " WHERE provider = 'eodhd' AND provider_symbol = ANY(:s)"
            ),
            {"s": symbols},
        ).all()
    found = {str(s): int(i) for s, i in rows}
    missing = sorted(set(symbols) - set(found))
    if missing:
        raise KeyError(f"símbolos sin instrumento: {missing}")
    return found


def load_market(engine: sa.Engine, ids: list[int], start: date, end: date) -> Market:
    aliases = _isin_aliases()
    info: dict[int, InstrumentInfo] = {}
    bars: dict[int, dict[date, Bar]] = {}
    blocked: dict[int, set[date]] = defaultdict(set)
    splits: dict[int, dict[date, float]] = defaultdict(dict)
    dists: dict[int, dict[date, tuple[float, str]]] = defaultdict(dict)
    with engine.connect() as conn:
        meta = conn.execute(
            sa.text(
                """SELECT i.instrument_id, i.instrument_type, m.provider_symbol,
                          (SELECT isin FROM instrument_attribute_history h
                           WHERE h.instrument_id = i.instrument_id ORDER BY known_at DESC, id DESC
                           LIMIT 1) AS isin
                   FROM instrument i JOIN instrument_identifier_map m USING (instrument_id)
                   WHERE m.provider = 'eodhd' AND i.instrument_id = ANY(:ids)"""
            ),
            {"ids": ids},
        ).all()
        for iid, itype, symbol, isin in meta:
            prices = conn.execute(
                sa.text(
                    LATEST.format(
                        keys="instrument_id, valid_from",
                        table="price_daily",
                        where="instrument_id = :i AND valid_from BETWEEN :a AND :b",
                    )
                ),
                # historia previa para el spread estimado (60 y 250 sesiones) desde el inicio
                {"i": iid, "a": start - timedelta(days=WARMUP_DAYS), "b": end},
            ).mappings()
            rows = list(prices)
            bars[iid], ccy = build_bars(rows)
            # La cuarentena cuenta como fila (cotiza) pero su precio no se usa: así 30 días en
            # cuarentena no se confunden con un deslistado.
            blocked[int(iid)].update(
                r["valid_from"] for r in rows if r["quality_flag"] == "cuarentena"
            )
            exchange = str(symbol).rsplit(".", 1)[-1]
            info[iid] = InstrumentInfo(
                int(iid),
                ccy,
                "accion" if str(itype) == "accion" else "etf",  # etc (oro, cripto): como ETF
                exchange,
                isin,
                tuple(aliases.get(str(symbol), [])),
            )
        for iid, day, check in conn.execute(
            sa.text(
                "SELECT entity::bigint, valid_from, check_name FROM quality_issue"
                " WHERE table_name = 'price_daily' AND severity = 'bloqueo' AND resolved_at IS NULL"
                " AND entity = ANY(:ids)"
            ),
            {"ids": [str(i) for i in ids]},
        ).all():
            # Cerrojo (revisión 3.5, I3): el bloqueo de un control que mira datos posteriores no
            # puede filtrar acciones en un backtest. Hasta reescribir esos controles (entrada de
            # la Fase 6) se para en lugar de usar el dato o de excluirlo con información futura.
            if check in NON_CAUSAL and info.get(int(iid)) and info[int(iid)].kind == "accion":
                raise LookaheadRisk(
                    f"acción {iid}: bloqueo de «{check}» en {day}, un control que usa datos "
                    "posteriores (reescribirlo es condición de entrada de la Fase 6)"
                )
            blocked[int(iid)].add(day)
        # Eventos con fecha imposible (hito 3.0: un dividendo del año 2701): no se aplican.
        bad_events = {
            (str(t), int(i), d)
            for t, i, d in conn.execute(
                sa.text(
                    "SELECT table_name, entity::bigint, valid_from FROM quality_issue"
                    " WHERE table_name IN ('distribution', 'corporate_action')"
                    " AND severity = 'bloqueo' AND resolved_at IS NULL AND entity = ANY(:ids)"
                ),
                {"ids": [str(i) for i in ids]},
            ).all()
        }
        for r in conn.execute(
            sa.text(
                LATEST.format(
                    keys="instrument_id, action_type, ex_date",
                    table="corporate_action",
                    where="instrument_id = ANY(:ids)",
                )
            ),
            {"ids": ids},
        ).mappings():
            if ("corporate_action", int(r["instrument_id"]), r["ex_date"]) in bad_events:
                continue
            if r["ratio"] and r["action_type"] in ("split", "contrasplit", "scrip"):
                day_ratios = splits[int(r["instrument_id"])]
                day_ratios[r["ex_date"]] = day_ratios.get(r["ex_date"], 1.0) * float(r["ratio"])
        for r in conn.execute(
            sa.text(
                LATEST.format(
                    keys="instrument_id, ex_date",
                    table="distribution",
                    where="instrument_id = ANY(:ids)",
                )
            ),
            {"ids": ids},
        ).mappings():
            if ("distribution", int(r["instrument_id"]), r["ex_date"]) in bad_events:
                continue
            ccy, amount = normalize_currency(str(r["currency"]), float(r["amount"]))
            dists[int(r["instrument_id"])][r["ex_date"]] = (amount, ccy)
        fx: dict[str, dict[date, float]] = defaultdict(dict)
        for pair, day, rate in conn.execute(
            sa.text(
                "SELECT pair, valid_from, rate FROM ("
                + LATEST.format(
                    keys="pair, valid_from", table="fx_rate_daily", where="pair LIKE 'EUR%'"
                )
                + ") x"
            )
        ).all():
            fx[str(pair)[3:]][day] = float(rate)
        rates = {
            day: float(rate)
            for day, rate, _ in conn.execute(
                sa.text(
                    "SELECT valid_from, rate_pct, rate_code FROM ("
                    + LATEST.format(
                        keys="rate_code, valid_from",
                        table="risk_free_rate",
                        where="rate_code IN ('ESTR', 'EONIA')",
                    )
                    + ") x ORDER BY valid_from, (rate_code = 'ESTR')"  # €STR prevalece
                )
            ).all()
        }
        itf: dict[int, set[str]] = defaultdict(set)
        for year, isin in conn.execute(
            sa.text("SELECT DISTINCT year, isin FROM ftt_eligibility")
        ).all():
            itf[int(year)].add(str(isin))
    return Market(
        info=info,
        bars=bars,
        blocked=dict(blocked),
        splits=dict(splits),
        distributions=dict(dists),
        fx=dict(fx),
        cash_rate_pct=rates,
        itf_lists={y: frozenset(v) for y, v in itf.items()},
    )
