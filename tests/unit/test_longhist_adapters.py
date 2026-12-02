"""Series largas: ficheros sintéticos con el formato real.

Se generan en el test: ningún dato con licencia entra en git.
"""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, date, datetime

import pandas as pd
import pytest

from inversion.providers.base import RawContext
from inversion.providers.longhist import (
    JST_RELEASE,
    AqrTsmomAdapter,
    FrenchAdapter,
    JstAdapter,
    LongHistoryFormatError,
    ShillerAdapter,
    french_adapters,
    parse_french_csv,
    shiller_footnotes,
    shiller_month,
)

CTX = RawContext(datetime(2026, 12, 2, 12, 0, tzinfo=UTC), raw_file_id=1)

FRENCH_CSV = """This file was created using the 202609 CRSP database.
The 1-month TBill rate data until 202405 are from Ibbotson Associates.

,Mkt-RF,SMB,HML,RF
192607,   2.89,  -2.42,  -2.75,   0.22
192608,   2.64,  -99.99,   4.13,   0.25
202609,   1.00,   0.10,   0.20,   0.35

 Annual Factors: January-December
,Mkt-RF,SMB,HML,RF
  1927,  29.47,  -2.04,  -3.54,   3.12
"""


def _zip(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("F-F_Research_Data_Factors.csv", text)
    return buf.getvalue()


def test_french_parses_monthly_table_only() -> None:
    header, rows = parse_french_csv(FRENCH_CSV)
    assert header == ["Mkt-RF", "SMB", "HML", "RF"]
    assert [(y, m) for y, m, _ in rows] == [(1926, 7), (1926, 8), (2026, 9)]  # sin anuales
    assert rows[1][2][1] is None  # -99.99 = sin dato


def test_french_transform_and_known_at() -> None:
    a = FrenchAdapter("FF_US", "F-F_Research_Data_Factors", "https://x")
    assert a.request(None).url == "https://x/F-F_Research_Data_Factors_CSV.zip"
    df = a.transform(_zip(FRENCH_CSV), CTX)
    assert set(df["series_code"]) == {"FF_US_MKTRF", "FF_US_SMB", "FF_US_HML", "FF_US_RF"}
    assert df.filter(df["series_code"] == "FF_US_SMB").height == 2  # el -99.99 no se carga
    sep = df.filter((df["series_code"] == "FF_US_RF") & (df["valid_from"] == date(2026, 9, 1)))
    # Fin de septiembre + 60 días = 29-11, 23:59 en Nueva York (04:59 UTC del 30-11).
    assert sep["known_at"].item() == datetime(2026, 11, 30, 4, 59, tzinfo=UTC)
    assert set(df["quality_flag"]) == {"pit_aproximado"}
    assert set(df["unit"]) == {"pct_mensual"} and set(df["currency"]) == {"USD"}
    assert {x.prefix for x in french_adapters("u")} >= {"FF_US", "FF_DEV", "FF_EM"}


def test_french_rejects_bad_files() -> None:
    a = FrenchAdapter("FF_US", "F", "https://x")
    with pytest.raises(LongHistoryFormatError):
        a.transform(b"no es un zip", CTX)
    with pytest.raises(LongHistoryFormatError):
        a.transform(_zip("sin cabecera\n"), CTX)


def _aqr_xlsx() -> bytes:
    blank: list[object] = [None] * 6
    rows: list[list[object]] = [["AQR — TSMOM", *blank[1:]], blank, ["notas", *blank[1:]]]
    rows.append([None, "TSMOM", "TSMOM^CM", "TSMOM^EQ", "TSMOM^FI", "TSMOM^FX"])
    rows.append([pd.Timestamp(1985, 1, 31), 0.043, -0.013, 0.153, -0.016, 0.056])
    rows.append([pd.Timestamp(2026, 5, 29), 0.0, -0.017, 0.072, None, 0.018])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as w:
        pd.DataFrame(rows).to_excel(w, sheet_name="TSMOM Factors", header=False, index=False)
    return buf.getvalue()


def test_aqr_transform() -> None:
    df = AqrTsmomAdapter("https://x").transform(_aqr_xlsx(), CTX)
    assert df.height == 5 + 4  # el hueco de 2026-05 no se carga
    may = df.filter((df["series_code"] == "AQR_TSMOM") & (df["valid_from"] == date(2026, 5, 1)))
    # Fin de mayo + 270 días = 25-02-2027 (EST: 04:59 UTC del 26-02).
    assert may["known_at"].item() == datetime(2027, 2, 26, 4, 59, tzinfo=UTC)
    assert "bruta de costes" in may["quality_note"].item()
    assert set(df["naturaleza"]) == {"estimacion"}  # backtest de investigación (hito 0.9)


def test_shiller_month_parsing() -> None:
    assert shiller_month(1871.01) == (1871, 1)
    assert shiller_month(2026.1) == (2026, 10)  # el Excel guarda "2026.10" como 2026.1
    assert shiller_month(2026.12) == (2026, 12)
    assert shiller_month("Nov price") is None
    assert shiller_month(float("nan")) is None


def _shiller_xlsx() -> bytes:
    rows: list[list[object]] = [[None] * 7 for _ in range(7)]
    rows.append(["Date", "P", "D", "E", "CPI", "Date Fraction", "Rate GS10"])
    rows.append([1871.01, 4.44, 0.26, 0.4, 12.46, 1871.04, 5.32])
    rows.append([2026.1, 7726.69, None, None, 338.78, 2026.79, 5.13])
    rows.append(
        [None, "Oct price is Oct 12th close", None, None, "Sep/Oct CPI estimated", None, None]
    )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as w:
        pd.DataFrame(rows).to_excel(w, sheet_name="Data", header=False, index=False)
    return buf.getvalue()


def test_shiller_transform_separates_estimates() -> None:
    df = ShillerAdapter("https://x/ie_data.xls").transform(_shiller_xlsx(), CTX)
    by = {(r["series_code"], r["valid_from"]): r for r in df.iter_rows(named=True)}
    assert by[("SHILLER_P", date(2026, 10, 1))]["value"] == pytest.approx(7726.69)
    assert ("SHILLER_D", date(2026, 10, 1)) not in by
    d = by[("SHILLER_D", date(1871, 1, 1))]
    assert d["naturaleza"] == "estimacion" and "interpolado" in d["quality_note"]
    p = by[("SHILLER_P", date(1871, 1, 1))]
    assert p["naturaleza"] == "hecho" and "media mensual" in p["quality_note"]
    # Dividendos: fin de mes + 180 días; precio: + 7 días (23:59 en Nueva York, ya en UTC).
    assert d["known_at"].date() == date(1871, 7, 31)
    assert p["known_at"].date() == date(1871, 2, 8)


def _jst_dta() -> bytes:
    df = pd.DataFrame(
        {
            "year": [1870, 2020, 2020],
            "country": ["Spain", "Spain", "USA"],
            "iso": ["ESP", "ESP", "USA"],
            "eq_tr": [0.05, -0.0981, 0.2],
            "bond_tr": [0.03, 0.05, 0.08],
            "bill_rate": [0.04, None, 0.001],
            "cpi": [1.0, 212.9, 300.0],
            "ltrate": [5.0, 0.4, 0.9],
            "stir": [4.0, -0.3, 0.4],
        }
    )
    buf = io.BytesIO()
    df.to_stata(buf, write_index=False)
    return buf.getvalue()


def test_jst_transform() -> None:
    df = JstAdapter("https://x/JST.dta").transform(_jst_dta(), CTX)
    assert df.height == 3 * 6 - 1
    assert set(df["frequency"]) == {"a"}
    assert set(df["known_at"]) == {JST_RELEASE}
    spain = df.filter(df["series_code"] == "JST_ESP_eq_tr").sort("valid_from")
    assert spain["value"].to_list() == pytest.approx([0.05, -0.0981])
    assert spain["valid_from"].to_list() == [date(1870, 1, 1), date(2020, 1, 1)]


def test_shiller_footnotes_mark_provisional_values() -> None:
    notes = shiller_footnotes(
        ["Nov price is Nov 12th close", "Oct/Nov CPI estimated", "Nov GS10 is Nov 12th value"]
    )
    assert notes[("SHILLER_P", 11)] == "Nov price is Nov 12th close"
    assert set(notes) == {
        ("SHILLER_P", 11),
        ("SHILLER_CPI", 10),
        ("SHILLER_CPI", 11),
        ("SHILLER_GS10", 11),
    }
    df = ShillerAdapter("https://x/ie_data.xls").transform(_shiller_xlsx(), CTX)
    by = {(r["series_code"], r["valid_from"]): r for r in df.iter_rows(named=True)}
    oct_p = by[("SHILLER_P", date(2026, 10, 1))]
    assert oct_p["naturaleza"] == "estimacion" and "12th close" in oct_p["quality_note"]
    assert by[("SHILLER_CPI", date(2026, 10, 1))]["naturaleza"] == "estimacion"
    assert by[("SHILLER_GS10", date(2026, 10, 1))]["naturaleza"] == "hecho"
    assert by[("SHILLER_P", date(1871, 1, 1))]["naturaleza"] == "hecho"  # solo los últimos meses


def test_jst_float32_values_keep_file_precision() -> None:
    import numpy as np

    from inversion.providers.longhist import _num

    assert _num(np.float32(-0.0981)) == -0.0981
    assert _num(float("nan")) is None and _num("x") is None and _num(True) is None


BB_CSV = (
    "\ufeffDATAFLOW;BBK_STD_FREQ;TIME_PERIOD;OBS_VALUE;TIME_FORMAT\n"
    "BBK:BBSIS(1.0);M;1972-09;6.26;P1M\n"
    "BBK:BBSIS(1.0);M;1972-10;.;P1M\n"
    "BBK:BBSIS(1.0);M;2026-11;3.07;P1M\n"
).encode()


def test_bundesbank_month_end_curve() -> None:
    from inversion.providers.bundesbank import BundesbankCurveAdapter, BundesbankSeries

    spec = BundesbankSeries(code="DE_BUND_ZERO", key="BBSIS/M.X", tenor_months=24)
    a = BundesbankCurveAdapter(spec, "https://api")
    req = a.request(date(2026, 9, 15))
    assert req.url == "https://api/BBSIS/M.X"
    assert req.params == {"format": "sdmx_csv", "startPeriod": "2026-09"}
    df = a.transform(BB_CSV, CTX)
    assert df["valid_from"].to_list() == [date(1972, 9, 30), date(2026, 11, 30)]  # "." no se carga
    assert df["yield_pct"].to_list() == [6.26, 3.07]
    # Fin de mes + 5 días, 23:59 en Fráncfort (CET: 22:59 UTC).
    assert df["known_at"].to_list()[-1] == datetime(2026, 12, 5, 22, 59, tzinfo=UTC)
    assert set(df["tenor_months"]) == {24}
    assert set(df["naturaleza"]) == {"estimacion"}  # cupón cero ajustado (hito 0.9)


ITF_TEXT = """EJERCICIO NIF DENOMINACIÓN O RAZÓN SOCIAL ISIN VALOR DE CAPITALIZACIÓN
2026 A15075062  INDUSTRIA DE DISEÑO TEXTIL, S.A. "INDITEX"  ES0148396007 153.619.777.080,00   AEAT
2026 A39000013  BANCO SANTANDER S.A. ES0113900J37 138.359.099.332,74                           AEAT
2026 A58389123 ES0171996087
2026 A80871031 LINEA DIRECTA ASEGURADORA, S.A., COMPAÑIA DE SEGUROS
Y REASEGUROS ES0105546008 1.240.795.197,60                                AEAT
"""


def test_aeat_itf_rows_and_known_at() -> None:
    from inversion.providers.aeat import AeatFormatError, list_known_at, parse_itf_text

    rows = parse_itf_text(ITF_TEXT, 2026)
    assert [r["isin"] for r in rows] == [
        "ES0148396007",
        "ES0113900J37",
        "ES0171996087",
        "ES0105546008",
    ]
    assert rows[2]["name"] is None  # Grifols: fila sin nombre, no se inventa
    assert rows[3]["name"] == "LINEA DIRECTA ASEGURADORA, S.A., COMPAÑIA DE SEGUROS Y REASEGUROS"
    assert rows[0]["name"] == 'INDUSTRIA DE DISEÑO TEXTIL, S.A. "INDITEX"'
    with pytest.raises(AeatFormatError):
        parse_itf_text(ITF_TEXT, 2025)  # filas de otro ejercicio
    # Conocida antes de entrar en vigor (1 de enero) y nunca antes de diciembre del año anterior.
    k = list_known_at(2026)
    assert datetime(2025, 12, 1, tzinfo=UTC) < k < datetime(2026, 1, 1, tzinfo=UTC)


def test_aeat_archived_list_known_at_never_before_capture() -> None:
    from inversion.providers.aeat import AeatList, effective_known_at, list_known_at

    late = datetime(2021, 1, 15, 9, 49, tzinfo=UTC)  # posterior a la regla (31-12-2020)
    early = datetime(2021, 12, 16, 17, 2, tzinfo=UTC)  # anterior a la regla (31-12-2021)
    assert effective_known_at(AeatList(year=2021, url="u", archived_at=late)) == late
    assert effective_known_at(AeatList(year=2022, url="u", archived_at=early)) == list_known_at(
        2022
    )
    assert effective_known_at(AeatList(year=2024, url="u")) == list_known_at(2024)


TAGESGELD_CSV = (
    b"DATAFLOW;BBK_STD_FREQ;TIME_PERIOD;OBS_VALUE\n"
    b"BBK:BBIG1(1.0);M;1972-10;6.07\n"
    b"BBK:BBIG1(1.0);M;1972-11;.\n"
    b"BBK:BBIG1(1.0);M;1998-12;3.14\n"
    b"BBK:BBIG1(1.0);M;1999-01;3.14\n"
)


def test_bundesbank_money_market_rate_until_end() -> None:
    from inversion.providers.bundesbank import (
        BundesbankRateAdapter,
        BundesbankSeries,
        bundesbank_adapters,
    )

    spec = BundesbankSeries(code="DE_TAGESGELD", key="BBIG1/M.X", kind="rate", end="1998-12")
    a = BundesbankRateAdapter(spec, "https://api")
    assert a.table == "risk_free_rate"
    assert a.request(None).params == {"format": "sdmx_csv", "endPeriod": "1998-12"}
    df = a.transform(TAGESGELD_CSV, CTX)
    # Sin el mes vacío ni los posteriores a `end` (los cubre el EONIA).
    assert df["valid_from"].to_list() == [date(1972, 10, 31), date(1998, 12, 31)]
    assert df["rate_pct"].to_list() == [6.07, 3.14]
    assert set(df["rate_code"]) == {"DE_TAGESGELD"}
    assert set(df["naturaleza"]) == {"hecho"}  # tipo observado, no ajustado
    # Conocido a fin de mes + 5 días: nunca antes de que acabe el mes que promedia.
    assert all(k.date() > v for k, v in zip(df["known_at"], df["valid_from"], strict=True))
    kinds = {type(x).__name__ for x in bundesbank_adapters("https://api")}
    assert kinds == {"BundesbankCurveAdapter", "BundesbankRateAdapter", "BundesbankIndexAdapter"}


GOLD_CSV = (
    "\ufeffDATAFLOW;BBK_STD_FREQ;TIME_PERIOD;OBS_VALUE\n"
    "BBK:BBEX3(1.0);D;1971-08-02;4748\n"
    "BBK:BBEX3(1.0);D;1971-08-03;.\n"
    "BBK:BBEX3(1.0);D;1998-12-30;15707\n"
    "BBK:BBEX3(1.0);D;1999-01-04;15000\n"
).encode()


def test_bundesbank_gold_fixing_daily_until_1998() -> None:
    """Hito 1.1: fixing de Fráncfort (DM/kg), sin días vacíos, sin pasar de `end`, `hecho`
    (precio negociado) y `pit_aproximado` con el día del dato + 5 días."""
    from inversion.providers.bundesbank import BundesbankIndexAdapter, BundesbankSeries

    spec = BundesbankSeries(
        code="ORO_FRANKFURT_DEM", key="BBEX3/D.X", kind="index", currency="DEM", end="1998-12"
    )
    a = BundesbankIndexAdapter(spec, "https://api")
    assert a.table == "index_level_daily"
    assert a.request(date(1998, 1, 5)).params == {"format": "sdmx_csv", "startPeriod": "1998-01-05"}
    df = a.transform(GOLD_CSV, CTX)
    assert df["valid_from"].to_list() == [date(1971, 8, 2), date(1998, 12, 30)]
    assert df["level"].to_list() == [4748.0, 15707.0]
    assert set(df["currency"]) == {"DEM"} and set(df["return_type"]) == {"precio"}
    assert set(df["naturaleza"]) == {"hecho"} and set(df["quality_flag"]) == {"pit_aproximado"}
    # 30-12-1998 + 5 días = 04-01-1999, 23:59 en Fráncfort (CET: 22:59 UTC).
    assert df["known_at"].to_list()[-1] == datetime(1999, 1, 4, 22, 59, tzinfo=UTC)


def test_bundesbank_gold_rejects_non_positive_level() -> None:
    from inversion.providers.bundesbank import (
        BundesbankFormatError,
        BundesbankIndexAdapter,
        BundesbankSeries,
    )

    spec = BundesbankSeries(code="ORO", key="BBEX3/D.X", kind="index", currency="DEM")
    bad = b"DATAFLOW;TIME_PERIOD;OBS_VALUE\nX;1980-01-02;0\n"
    with pytest.raises(BundesbankFormatError):
        BundesbankIndexAdapter(spec, "https://api").transform(bad, CTX)
