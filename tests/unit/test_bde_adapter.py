from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from inversion.core.config import REPO_ROOT
from inversion.providers.base import RawContext
from inversion.providers.bde import BdeCurveAdapter, BdeFormatError, load_bde_files, parse_bde_date

FIX = REPO_ROOT / "tests" / "fixtures" / "bde"
CTX = RawContext(datetime(2026, 12, 2, 12, 0, tzinfo=UTC), raw_file_id=1)
BASE = "https://www.bde.es/webbe/es/estadisticas/compartido/datos/csv"


def _adapter() -> BdeCurveAdapter:
    return BdeCurveAdapter(load_bde_files()[0], BASE)


def test_parse_bde_date() -> None:
    assert parse_bde_date("26 JUN 1987") == date(1987, 6, 26)
    assert parse_bde_date("01 DIC 2026") == date(2026, 12, 1)
    assert parse_bde_date("FUENTE") is None
    with pytest.raises(BdeFormatError):
        parse_bde_date("01 XYZ 2026")


def test_request_is_whole_file() -> None:
    assert _adapter().request(date(2026, 1, 1)).url == f"{BASE}/ti_1_4.csv"


def test_transform_latin1_and_missing_values() -> None:
    df = _adapter().transform((FIX / "ti_1_4.csv").read_bytes(), CTX)
    got = {(r["valid_from"], r["tenor_months"]): r["yield_pct"] for r in df.iter_rows(named=True)}
    assert got == {
        (date(2026, 1, 15), 3): 2.01,
        (date(2026, 1, 15), 12): 2.15,
        (date(2026, 8, 13), 6): 2.3,
        (date(2026, 8, 13), 9): 2.35,
        (date(2026, 8, 13), 18): 2.4,
    }
    # 23:59 de Madrid del día de emisión (CET en enero = UTC+1).
    assert df["known_at"][0] == datetime(2026, 1, 15, 22, 59, tzinfo=UTC)
    assert set(df["curve_code"]) == {"ES_LETRAS_MARGINAL"}


def test_rejects_unknown_header_and_missing_series() -> None:
    with pytest.raises(BdeFormatError):
        _adapter().transform(b"otra,cosa\n", CTX)
    text = (FIX / "ti_1_4.csv").read_bytes().replace(b"D_DTED0C0G", b"D_OTRA0000")
    with pytest.raises(BdeFormatError):
        _adapter().transform(text, CTX)
