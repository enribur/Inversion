"""Empalmes: funciones puras, rentabilidad total de un instrumento y no-lookahead del empalme."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest

from inversion.pit.api import FramePitReader
from inversion.splice.build import ClassSpec, SegmentSpec, build_class
from inversion.splice.core import (
    Segment,
    apply_drag,
    chain,
    overlap,
    returns_from_levels,
    splice_with_instrument,
    stats,
    to_eur,
)
from inversion.splice.sources import instrument_returns

KNOWN = datetime(2000, 1, 1, tzinfo=UTC)


def _monthly(start: date, rets: list[float]) -> pl.DataFrame:
    months, d = [], start
    for _ in rets:
        months.append(d)
        d = date(d.year + d.month // 12, d.month % 12 + 1, 1)
    return pl.DataFrame({"month": months, "ret": rets})


def test_returns_from_levels_skip_missing_months() -> None:
    levels = pl.DataFrame(
        {
            "month": [date(2020, 1, 1), date(2020, 2, 1), date(2020, 4, 1)],
            "value": [100.0, 110.0, 99.0],
        }
    )
    out = returns_from_levels(levels)
    assert out["month"].to_list() == [date(2020, 2, 1)]  # marzo falta: abril no tiene rentabilidad
    assert out["ret"].item() == pytest.approx(0.10)


def test_to_eur_uses_month_end_fx() -> None:
    usd = _monthly(date(2020, 2, 1), [0.10])
    fx = pl.DataFrame({"month": [date(2020, 1, 1), date(2020, 2, 1)], "value": [1.10, 1.21]})
    # El dólar se deprecia un 10 % frente al euro: +10 % en USD ≈ 0 % en EUR.
    assert to_eur(usd, fx)["ret"].item() == pytest.approx(1.10 * 1.10 / 1.21 - 1)


def test_drag_compounds_to_annual() -> None:
    df = apply_drag(_monthly(date(2020, 1, 1), [0.0] * 12), 0.03)
    assert math.prod(1 + r for r in df["ret"]) == pytest.approx(0.97)


def test_chain_later_segment_wins_and_no_gaps() -> None:
    old = Segment("viejo", _monthly(date(2020, 1, 1), [0.01] * 6))
    new = Segment("nuevo", _monthly(date(2020, 4, 1), [0.02] * 6), naturaleza="estimacion")
    out = chain([old, new])
    assert out["segment"].to_list() == ["viejo"] * 3 + ["nuevo"] * 6
    assert out.filter(pl.col("segment") == "nuevo")["naturaleza"].unique().to_list() == [
        "estimacion"
    ]
    gap = Segment("hueco", _monthly(date(2019, 1, 1), [0.0] * 3))  # termina en 2019-03
    assert chain([gap, old])["month"].min() == date(2020, 1, 1)  # el tramo anterior al hueco cae


def test_splice_flags_and_fills_instrument_holes() -> None:
    ref = chain([Segment("ref", _monthly(date(2020, 1, 1), [0.01] * 12))])
    inst = _monthly(date(2020, 6, 1), [0.02] * 7).filter(pl.col("month") != date(2020, 8, 1))
    out = splice_with_instrument(ref, inst, date(2020, 6, 1), 0.012)
    flags = dict(zip(out["month"].to_list(), out["quality_flag"].to_list(), strict=True))
    assert flags[date(2020, 5, 1)] == "empalmado" and flags[date(2020, 6, 1)] == "ok"
    assert flags[date(2020, 8, 1)] == "empalmado"  # hueco del instrumento cubierto y marcado
    may = out.filter(pl.col("month") == date(2020, 5, 1))["ret"].item()
    assert may == pytest.approx(1.01 * 0.988 ** (1 / 12) - 1)  # con lastre
    assert out.height == 12


def test_stats_and_overlap() -> None:
    s = stats(_monthly(date(2020, 1, 1), [0.01, -0.05] + [0.0] * 10))
    assert s is not None and s.max_drawdown == pytest.approx(-0.05)
    ref = _monthly(date(2020, 1, 1), [0.01] * 24)
    inst = apply_drag(ref, 0.01)
    ov = overlap(ref, inst)
    assert ov is not None and ov.tracking_difference == pytest.approx(-0.01 * 1.01**12)


def _bitemporal(rows: list[dict[str, object]], known: datetime = KNOWN) -> pl.DataFrame:
    return pl.DataFrame(
        [
            {
                **r,
                "known_at": r.get("known_at", known),
                "naturaleza": "hecho",
                "quality_flag": r.get("quality_flag", "ok"),
                "valid_to": None,
            }
            for r in rows
        ]
    )


def test_instrument_total_return_with_split_dividend_and_gap() -> None:
    days = [date(2020, 1, 30), date(2020, 1, 31), date(2020, 2, 3), date(2020, 2, 5)]
    days += [date(2020, 2, d) for d in (10, 14, 19, 24, 28)]  # febrero completo hasta fin de mes
    closes = [100.0, 100.0, 51.0, 50.0, 50.0, 50.0, 50.0, 50.0, 50.0]
    prices = _bitemporal(
        [
            {
                "instrument_id": 1,
                "valid_from": d,
                "close": c,
                "open": c,
                "high": c,
                "low": c,
                "volume": 1.0,
                "currency": "EUR",
            }
            for d, c in zip(days, closes, strict=True)
        ]
        # Hueco largo (abril-mayo sin precios) y vuelta en junio.
        + [
            {
                "instrument_id": 1,
                "valid_from": date(2020, 6, 1),
                "close": 60.0,
                "open": 60.0,
                "high": 60.0,
                "low": 60.0,
                "volume": 1.0,
                "currency": "EUR",
            },
            {
                "instrument_id": 1,
                "valid_from": date(2020, 6, 2),
                "close": 61.0,
                "open": 61.0,
                "high": 61.0,
                "low": 61.0,
                "volume": 1.0,
                "currency": "EUR",
            },
        ]
    )
    split = _bitemporal(
        [
            {
                "instrument_id": 1,
                "valid_from": date(2020, 2, 3),
                "ex_date": date(2020, 2, 3),
                "action_type": "split",
                "ratio": 2.0,
                "detail": None,
            }
        ]
    )
    div = _bitemporal(
        [
            {
                "instrument_id": 1,
                "valid_from": date(2020, 2, 5),
                "ex_date": date(2020, 2, 5),
                "announce_date": None,
                "pay_date": None,
                "amount": 1.0,
                "currency": "EUR",
                "withholding_rate": None,
            }
        ]
    )
    reader = FramePitReader({"price_daily": prices, "corporate_action": split, "distribution": div})
    out = instrument_returns(reader, KNOWN, 1)
    by = dict(zip(out["month"].to_list(), out["ret"].to_list(), strict=True))
    # El split (3-feb) no es una caída y el dividendo (5-feb) se reinvierte.
    assert by[date(2020, 2, 1)] == pytest.approx(51 * 2 / 100 * (50 + 1) / 51 - 1)
    assert date(2020, 6, 1) not in by  # tras el hueco el mes no tiene rentabilidad
    assert date(2020, 1, 1) not in by  # primer mes incompleto
    # Auditoría 2026-12-02: el mes en que empieza un hueco (última sesión lejos del fin de mes)
    # tampoco tiene rentabilidad.
    early = instrument_returns(
        FramePitReader({
            "price_daily": prices.filter(pl.col("valid_from") <= date(2020, 2, 5)) .vstack(
                prices.filter(pl.col("valid_from") >= date(2020, 6, 1))
            ),
            "corporate_action": split, "distribution": div,
        }),
        KNOWN, 1,
    )  # fmt: skip
    assert date(2020, 2, 1) not in early["month"].to_list()
    # Una sesión bloqueada por los controles de calidad corta la serie: su mes se descarta.
    blocked = instrument_returns(reader, KNOWN, 1, frozenset({date(2020, 2, 3)}))
    assert date(2020, 2, 1) not in blocked["month"].to_list()
    assert set(blocked["month"].to_list()) == set(by) - {date(2020, 2, 1)}


def test_splice_does_not_see_data_known_after_as_of() -> None:
    # Dos meses de French: el segundo solo se conoce el 2020-06-01 (no-lookahead del empalme).
    rows = []
    for series, vals in (("FF_DEV_MKTRF", [1.0, 2.0, 3.0]), ("FF_DEV_RF", [0.0, 0.0, 0.0])):
        for i, v in enumerate(vals):
            rows.append(
                {
                    "series_code": series,
                    "valid_from": date(2020, 1 + i, 1),
                    "value": v,
                    "frequency": "m",
                    "unit": "pct_mensual",
                    "currency": "USD",
                    "known_at": KNOWN if i < 2 else datetime(2020, 6, 1, tzinfo=UTC),
                }
            )
    reader = FramePitReader({"long_history_series": _bitemporal(rows)})
    spec = ClassSpec(
        segments=(SegmentSpec(kind="french", prefix="FF_DEV"),),
        usd_to_eur=False,
        instrument=None,
        annual_drag=0.0,
        rationale="t",
    )
    early = build_class(reader, datetime(2020, 5, 1, tzinfo=UTC), "c", spec, {})
    late = build_class(reader, datetime(2020, 6, 1, tzinfo=UTC) + timedelta(days=1), "c", spec, {})
    assert early.spliced["month"].to_list() == [date(2020, 1, 1), date(2020, 2, 1)]
    assert late.spliced["month"].to_list()[-1] == date(2020, 3, 1)
    assert late.spliced["ret"].to_list()[-1] == pytest.approx(0.03)


def test_gold_frankfurt_dem_segment_is_not_converted_and_respects_start() -> None:
    """Hito 1.1: el tramo en DEM (tipo fijo con el EUR) no pasa por el cambio USD→EUR, empieza en
    su `start` y manda sobre ORO_USD hasta 1998; desde 1999 manda ORO_USD convertido."""
    ends = [date(1998, m, d) for m, d in ((6, 30), (7, 31), (8, 31), (9, 30), (10, 30), (11, 30))]
    ends += [date(1998, 12, 30), date(1999, 1, 29), date(1999, 2, 26), date(1999, 3, 31)]
    idx = []
    for n, d in enumerate(ends):
        if d.year == 1998:
            idx.append(
                {"index_code": "ORO_FRANKFURT_DEM", "valid_from": d, "level": 15000.0 + 100 * n}
            )
        idx.append({"index_code": "ORO_USD", "valid_from": d, "level": 290.0 + n})
    idx = [{**r, "return_type": "precio", "currency": "X"} for r in idx]
    dem = [
        {
            "series_code": "DEMUSD",
            "valid_from": date(1998, m, 1),
            "value": 1.7 + m / 100,
            "unit": "u",
        }
        for m in range(6, 13)
    ]
    fx = [{"pair": "EURUSD", "valid_from": d, "rate": 1.16 + d.month / 100} for d in ends[-3:]]
    reader = FramePitReader(
        {
            "index_level_daily": _bitemporal(idx),
            "macro_observation": _bitemporal(dem),
            "fx_rate_daily": _bitemporal(fx),
        }
    )
    spec = ClassSpec(
        segments=(
            SegmentSpec(kind="index", index="ORO_USD"),
            SegmentSpec(
                kind="index", index="ORO_FRANKFURT_DEM", currency="DEM", start=date(1998, 8, 1)
            ),
        ),
        usd_to_eur=True,
        instrument=None,
        annual_drag=0.0,
        rationale="t",
    )
    out = build_class(reader, datetime(2000, 1, 1, tzinfo=UTC), "oro", spec, {}).reference
    by = {r["month"]: r for r in out.iter_rows(named=True)}
    assert by[date(1998, 7, 1)]["segment"] == "ORO_USD"  # antes del `start` del tramo DEM
    for m in range(8, 13):
        assert by[date(1998, m, 1)]["segment"] == "ORO_FRANKFURT_DEM"
    # Sin conversión: la rentabilidad es la del nivel en DM.
    assert by[date(1998, 9, 1)]["ret"] == pytest.approx(15300 / 15200 - 1)
    assert by[date(1999, 1, 1)]["segment"] == "ORO_USD"
    # Desde 1999, convertido: (1 + r_usd) · fx₋₁ / fx − 1, con fx de 1998-12 desde el DEM.
    fx_dec = 1.95583 / (1.7 + 12 / 100)
    expected = (297 / 296) * fx_dec / (1.16 + 1 / 100) - 1
    assert by[date(1999, 1, 1)]["ret"] == pytest.approx(expected)
