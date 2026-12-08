"""No-lookahead de las funciones que alimentan decisiones (auditoría 2026-12-08, D3).

Dos arneses, según de dónde lee cada función:

A. **Tablas PIT** (lector con `known_at`): el resultado con la base completa tiene que ser idéntico
   al de la base recortada a `known_at <= as_of` y al de la base con los valores posteriores
   envenenados (`pit.lookahead`). Los datos sintéticos incluyen revisiones conocidas más tarde de
   valores pasados, que es donde suele esconderse la fuga.
B. **Mercado y libro** (`Market`, eventos, listas de cierres, que no llevan `known_at`): alterar
   todo lo posterior a la fecha de decisión (precios ×3, un split, movimientos con fecha valor o
   llegada posterior) no cambia el resultado.

Cada arnés tiene un control: una versión con fuga deliberada que el arnés detecta.
`load_history` lee la base de datos real: se comprueba aparte (test de integración) que toda su
lectura de datos pasa por el lector PIT con su fecha; las sesiones bloqueadas por los controles de
calidad no tienen `known_at` (hallazgo D4) y quedan declaradas como excepción.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import numpy as np
import pandas as pd
import polars as pl
import pytest
import sqlalchemy as sa

from inversion.backtest.config import load_costs, load_tax
from inversion.backtest.engine import decision_as_of, pit_prices_eur
from inversion.backtest.market import Bar, InstrumentInfo, Market
from inversion.backtest.synthetic import pit_reader
from inversion.guard.killswitch import data_anomalies, load_guard_config
from inversion.pit.api import FramePitReader, PitReader, make_view
from inversion.pit.lookahead import poison, truncate
from inversion.portfolio.ledger import Event, Kind, append
from inversion.reference.strategies import RATES, cash_return
from inversion.simulation.daily import _etf, build_shapes, daily_sources
from inversion.splice.sources import index_returns, usd_per_eur

DAYS = [d.date() for d in pd.bdate_range("2019-01-01", "2021-12-31")]
AS_OFS = [datetime.combine(d, time(23, 0), UTC)
          for d in (date(2020, 3, 18), date(2020, 11, 30), date(2021, 6, 15))]  # fmt: skip
META = {"valid_to": None, "naturaleza": "hecho", "quality_flag": "ok"}


# --- Arnés A: tablas PIT --------------------------------------------------------------------------


Row = dict[str, Any]


def _rows(keys: Row, col: str, values: np.ndarray, days: list[date], rng: np.random.Generator,
          extra: Row | None = None) -> list[Row]:  # fmt: skip
    """Una versión por día conocida a las 20:00 UTC y, en un 5 % de los días, una revisión del
    valor conocida entre 1 y 60 días después."""
    out = []
    for d, v in zip(days, values, strict=True):
        known = datetime.combine(d, time(20, 0), UTC)
        base = {**keys, "valid_from": d, col: float(v), "known_at": known, **META, **(extra or {})}
        out.append(base)
        if rng.random() < 0.05:
            late = known + timedelta(days=int(rng.integers(1, 60)))
            out.append({**base, col: float(v) * 1.07, "known_at": late})
    return out


def _walk(rng: np.random.Generator, start: float, vol: float, n: int) -> np.ndarray:
    return start * np.exp(np.cumsum(rng.normal(0.0002, vol, n)))


def pit_tables(seed: int = 11) -> dict[str, pl.DataFrame]:
    rng = np.random.default_rng(seed)
    n = len(DAYS)
    idx: list[dict[str, Any]] = []
    for code in ("SP500", "DAX", "EUROSTOXX50_NETO", "IBEX35", "ORO_USD", "ORO_FRANKFURT_DEM"):
        idx += _rows({"index_code": code}, "level", _walk(rng, 1000.0, 0.01, n), DAYS, rng,
                     {"return_type": "precio", "currency": "EUR"})  # fmt: skip
    fx = _rows({"pair": "EURUSD"}, "rate", _walk(rng, 1.12, 0.004, n), DAYS, rng)
    rates: list[dict[str, Any]] = []
    for code in ("ESTR", "EONIA"):
        rates += _rows({"rate_code": code}, "rate_pct", -0.5 + rng.normal(0, 0.01, n), DAYS, rng)
    curve: list[dict[str, Any]] = []
    for tenor in (48, 60):
        curve += _rows({"curve_code": "EA_ALL", "tenor_months": tenor}, "yield_pct",
                       0.2 + np.cumsum(rng.normal(0, 0.02, n)), DAYS, rng)  # fmt: skip
    # Marco alemán (antes de 1999): mensual, con una revisión de 1998 conocida en 2021.
    months = [date(1997, m, 1) for m in range(1, 13)] + [date(1998, m, 1) for m in range(1, 13)]
    dem: list[dict[str, Any]] = []
    for m in months:
        known = datetime.combine(m + timedelta(days=40), time(12), UTC)
        base = {"series_code": "DEMUSD", "valid_from": m, "value": 1.7, "unit": "DEM/USD",
                "known_at": known, **META}  # fmt: skip
        dem.append(base)
    dem.append({**dem[-1], "value": 1.9, "known_at": datetime(2021, 1, 15, 12, tzinfo=UTC)})
    prices: list[dict[str, Any]] = []
    for iid in (1, 2):
        px = _walk(rng, 50.0, 0.01, n)
        prices += _rows({"instrument_id": iid}, "close", px, DAYS, rng,
                        {"open": None, "high": None, "low": None, "volume": 1e6,
                         "currency": "EUR"})  # fmt: skip
    return {
        "index_level_daily": pl.DataFrame(idx),
        "fx_rate_daily": pl.DataFrame(fx),
        RATES: pl.DataFrame(rates),
        "yield_curve": pl.DataFrame(curve),
        "macro_observation": pl.DataFrame(dem),
        "price_daily": pl.DataFrame(prices),
    }


TABLES = pit_tables()


def _norm(x: Any) -> Any:
    """Forma comparable de los resultados (DataFrames, Series, dicts, tuplas, números)."""
    if isinstance(x, pl.DataFrame):
        return ("pl", tuple(x.columns), tuple(x.rows()))
    if isinstance(x, pd.Series):
        return ("pd", tuple(x.index), tuple(np.round(x.to_numpy(dtype=float), 12)))
    if isinstance(x, dict):
        return tuple(sorted((k, _norm(v)) for k, v in x.items()))
    if isinstance(x, list | tuple):
        return tuple(_norm(v) for v in x)
    if isinstance(x, float) and math.isnan(x):
        return "nan"
    return x


def check_pit(fn: Callable[[PitReader], Any], as_of: datetime,
              tables: Mapping[str, pl.DataFrame] = TABLES) -> None:  # fmt: skip
    full = _norm(fn(FramePitReader(tables)))
    assert full == _norm(fn(FramePitReader(truncate(tables, as_of)))), "cambia al recortar"
    assert full == _norm(fn(FramePitReader(poison(tables, as_of)))), "cambia al envenenar"


def test_synthetic_tables_have_late_revisions_of_past_values() -> None:
    """Sin revisiones tardías de valores pasados el arnés A probaría poco."""
    as_of = AS_OFS[1]
    for name, df in TABLES.items():
        late = df.filter((pl.col("valid_from") <= as_of.date()) & (pl.col("known_at") > as_of))
        assert late.height > 0, name


@pytest.mark.parametrize("as_of", AS_OFS, ids=lambda d: d.date().isoformat())
@pytest.mark.parametrize("code", ["SP500", "IBEX35"])
def test_index_returns(as_of: datetime, code: str) -> None:
    check_pit(lambda r: index_returns(r, as_of, code), as_of)


@pytest.mark.parametrize("as_of", AS_OFS, ids=lambda d: d.date().isoformat())
def test_usd_per_eur(as_of: datetime) -> None:
    check_pit(lambda r: usd_per_eur(r, as_of), as_of)


@pytest.mark.parametrize("as_of", AS_OFS, ids=lambda d: d.date().isoformat())
def test_cash_return(as_of: datetime) -> None:
    def fn(r: PitReader) -> float | None:
        return cash_return(make_view(r, as_of, frozenset({RATES})), as_of.date())

    check_pit(fn, as_of)


@pytest.mark.parametrize("as_of", AS_OFS, ids=lambda d: d.date().isoformat())
def test_pit_prices_eur(as_of: datetime) -> None:
    m = _market()
    check_pit(lambda r: pit_prices_eur(r, m, as_of, as_of.date(), [1, 2]), as_of)


def test_control_the_pit_harness_catches_a_leaky_reader_call() -> None:
    as_of = AS_OFS[1]
    with pytest.raises(AssertionError):
        check_pit(lambda r: index_returns(r, as_of + timedelta(days=200), "SP500"), as_of)


# --- Arnés B: mercado y libro ---------------------------------------------------------------------


def _market(cut: date | None = None, factor: float = 3.0) -> Market:
    """Mercado de los instrumentos 1 y 2 (EUR, XETRA), con un split 2:1 del 1 en 2019. Con `cut`,
    todo lo posterior a `cut` se altera: precios × `factor` y un split 5:1 futuro."""
    rng = np.random.default_rng(5)
    bars: dict[int, dict[date, Bar]] = {}
    for iid in (1, 2):
        px = _walk(rng, 80.0, 0.012, len(DAYS))
        if iid == 1:
            px[DAYS.index(date(2019, 7, 1)) :] /= 2.0
        bars[iid] = {d: Bar(open=float(p), close=float(p) * (factor if cut and d > cut else 1.0),
                            volume=1e6) for d, p in zip(DAYS, px, strict=True)}  # fmt: skip
    splits: dict[int, dict[date, float]] = {1: {date(2019, 7, 1): 2.0}}
    if cut is not None:
        future = next(d for d in DAYS if d > cut + timedelta(days=20))
        splits[1][future] = 5.0
    info = {i: InstrumentInfo(i, "EUR", "etf", "XETRA") for i in (1, 2)}
    return Market(info=info, bars=bars, splits=splits)


@pytest.mark.parametrize("as_of", AS_OFS, ids=lambda d: d.date().isoformat())
def test_etf_returns_ignore_the_future(as_of: datetime) -> None:
    a, b = _etf(_market(), 1, as_of), _etf(_market(cut=as_of.date()), 1, as_of)
    assert len(a) > 100 and a.index.max() < pd.Timestamp(as_of.date())
    pd.testing.assert_series_equal(a.pct_change(), b.pct_change())


@pytest.mark.xfail(
    strict=True,
    reason="D3: un split POSTERIOR a as_of reescala los niveles "
    "pasados (constante; las formas no cambian). Pendiente de aprobación.",
)
@pytest.mark.parametrize("as_of", AS_OFS[:1], ids=lambda d: d.date().isoformat())
def test_etf_levels_ignore_a_future_split(as_of: datetime) -> None:
    a, b = _etf(_market(), 1, as_of), _etf(_market(cut=as_of.date()), 1, as_of)
    pd.testing.assert_series_equal(a, b)


@pytest.mark.parametrize("as_of", AS_OFS, ids=lambda d: d.date().isoformat())
def test_daily_sources_and_shapes_ignore_the_future(as_of: datetime) -> None:
    """Base completa y mercado limpio frente a base recortada y mercado alterado después de as_of:
    mismas fuentes (nombre y primer mes) y mismas formas en todos los meses hasta el de as_of."""
    ids = {"rv": 1, "bonos": 2}
    full = daily_sources(FramePitReader(TABLES), as_of, _market(), ids)
    cut = daily_sources(FramePitReader(poison(TABLES, as_of)), as_of,
                        _market(cut=as_of.date()), ids)  # fmt: skip
    assert {k: [(n, s) for n, s, _ in v] for k, v in full.items()} == \
           {k: [(n, s) for n, s, _ in v] for k, v in cut.items()}  # fmt: skip
    months = pd.date_range("2019-02-01", as_of.date(), freq="MS")
    a, b = build_shapes(months, full), build_shapes(months, cut)
    assert (a.source == b.source).all()
    assert np.allclose(a.dev, b.dev, atol=1e-12) and np.allclose(a.frac, b.frac)
    assert (a.source[:, 0] == "EUNL").sum() > 6  # la fuente de mercado se usa de verdad


def test_build_shapes_of_a_month_do_not_depend_on_later_months() -> None:
    as_of = AS_OFS[2]
    src = daily_sources(FramePitReader(TABLES), as_of, _market(), {"rv": 1, "bonos": 2})
    early = pd.date_range("2019-02-01", "2020-06-01", freq="MS")
    late = pd.date_range("2019-02-01", "2021-06-01", freq="MS")
    a, b = build_shapes(early, src), build_shapes(late, src)
    n = len(early)
    assert (a.source == b.source[:n]).all() and np.array_equal(a.dev, b.dev[:n])


def test_control_the_market_harness_catches_a_leaky_series() -> None:
    def leaky(m: Market, iid: int, as_of: datetime) -> pd.Series:
        return _etf(m, iid, as_of + timedelta(days=30))

    as_of = AS_OFS[0]
    a, b = leaky(_market(), 1, as_of), leaky(_market(cut=as_of.date()), 1, as_of)
    assert not a.pct_change().equals(b.pct_change())


def test_data_anomalies_ignore_later_closes() -> None:
    cfg = load_guard_config()
    days = DAYS[:20]
    day = days[10]
    base = {"rv": [(d, 100.0) for d in days[:10]] + [(day, 140.0)]}
    future = {"rv": [*base["rv"], *[(d, 1e9) for d in days[11:]]]}
    assert data_anomalies(base, day, cfg) == data_anomalies(future, day, cfg)
    assert data_anomalies(base, day, cfg)  # el salto del 40 % se detecta (el test prueba algo)
    calm = {"rv": [(d, 100.0) for d in days[:11]]}
    assert data_anomalies(calm, day, cfg) == []
    assert data_anomalies({"rv": [*calm["rv"], (days[11], 1e9)]}, day, cfg) == []


# --- Caída real y filtro `known_by` del runtime ---------------------------------------------------


def _ctx(market: Market) -> Any:
    from inversion.runtime.daily import Context

    return Context(market, pit_reader(market), {"rv": 1, "bonos": 2}, load_costs(), load_tax(), {})


def _buys(account: str, days: list[date], m: Market) -> list[Event]:
    evs = [Event(account, "ap-0", Kind.APORTACION, days[0], decision_as_of(days[0]), 100_000.0)]
    for n, d in enumerate(days[1::15]):
        iid = 1 + n % 2
        px = m.bars[iid][d].close
        evs.append(Event(account, f"c-{n}", Kind.COMPRA, d, decision_as_of(d), -10 * px - 3.0,
                         iid, 10.0, fee_eur=3.0))  # fmt: skip
    return evs


@pytest.mark.parametrize("cut", [date(2020, 3, 18), date(2020, 11, 30)])
def test_real_drawdown_ignores_later_prices_and_events(cut: date) -> None:
    from inversion.runtime.daily import real_drawdown

    window = [d for d in DAYS if date(2020, 1, 2) <= d <= date(2021, 6, 30)]
    clean = _market()
    evs = _buys("t", window[:200], clean)
    day = next(d for d in DAYS if d > cut)  # la caída del día siguiente a `cut`
    later = [Event("t", "ap-x", Kind.APORTACION, d, decision_as_of(d), 1e6) for d in DAYS
             if d >= day][:3]  # fmt: skip
    a = real_drawdown(evs, _ctx(clean), day)
    b = real_drawdown([*evs, *later], _ctx(_market(cut=cut, factor=0.2)), day)
    assert a == b
    # Control: con los precios de `cut` alterados la caída sí cambia (el test detectaría una fuga).
    c = real_drawdown(evs, _ctx(_market(cut=cut - timedelta(days=40), factor=0.2)), day)
    assert c != a


def _db() -> sa.Engine:
    from inversion.db.schema import instrument, order_plan, portfolio_event, risk_decision

    eng = sa.create_engine("sqlite://")
    for t in (instrument, portfolio_event, risk_decision, order_plan):
        t.create(eng)
    return eng


def test_known_by_reads_only_what_arrived_with_value_date_up_to_the_day() -> None:
    """Cuenta del bróker: el runtime lee lo llegado hasta `known_by` con fecha valor hasta el día.
    Una aportación que llega después de `known_by`, o con fecha valor posterior, no cambia la
    decisión ni el plan; la misma aportación llegada a tiempo sí los cambia (control)."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[1] / "unit"))
    from test_orders_runtime import IDS
    from test_orders_runtime import _market as runtime_market

    from inversion.risk.risk_engine import month_key
    from inversion.risk.system import load_system
    from inversion.runtime.daily import Context, run_day
    from inversion.runtime.twin import run_twin

    system = load_system()
    market, rets = runtime_market()
    days = sorted(rets)
    day = next(d for d in days if d.month == 4 and d.year == days[0].year)  # primera de abril
    before = [d for d in days if d < day]
    nxt = days[days.index(day) + 1]
    calm = np.zeros(len(system.steps))
    ctx = Context(market, pit_reader(market), IDS, load_costs(), load_tax(),
                  {month_key(d): calm for d in days})  # fmt: skip
    known_by = datetime.combine(nxt, time(8, 0), UTC)  # la mañana siguiente, como el bróker

    def outcome(extra: list[Event]) -> tuple[Any, ...]:
        db = _db()
        run_twin(db, "b", system, ctx, before, 100.0, 250.0)
        with db.begin() as conn:
            append(conn, extra, ctx.tax_cfg)
            out = run_day(conn, "b", system, ctx, day, clock=known_by, known_by=known_by)
        assert out.plan is not None
        d = replace(out.decision, config_sha="")
        return (d.targets, d.abstain, d.step, tuple((o.instrument_id, o.side, o.qty)
                                                     for o in out.plan.orders))  # fmt: skip

    big = 20_000.0
    late = Event("b", "ap-tarde", Kind.APORTACION, day, known_by + timedelta(hours=1), big)
    after = Event("b", "ap-siguiente", Kind.APORTACION, nxt, known_by - timedelta(hours=1), big)
    in_time = Event("b", "ap-a-tiempo", Kind.APORTACION, day, known_by - timedelta(hours=1), big)
    base = outcome([])
    assert outcome([late, after]) == base
    assert outcome([in_time]) != base  # control: si la leyera, el plan cambiaría


# --- load_history: toda la lectura de datos por el lector PIT (base real) -------------------------


@pytest.mark.integration
def test_load_history_reads_every_series_through_the_pit_reader_at_its_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Con la base real: cada lectura de datos de `load_history` va al lector PIT con la fecha de
    la decisión (nunca posterior), y lo único que se lee fuera del lector es el mapa de
    instrumentos (estático) y las sesiones bloqueadas por los controles de calidad, que no tienen
    `known_at` (D4: limpieza con información posterior, declarada en la auditoría)."""
    import os

    import inversion.simulation.inputs as I
    from inversion.db.schema import metadata
    from inversion.pit.api import SqlPitReader

    url = os.environ.get("INVERSION_DATABASE_URL")
    if not url:
        pytest.skip("sin INVERSION_DATABASE_URL")
    engine = sa.create_engine(url)
    as_of = datetime(2018, 6, 29, 23, 0, tzinfo=UTC)
    seen: list[tuple[str, datetime]] = []

    class Spy:
        def __init__(self, inner: PitReader) -> None:
            self.inner = inner

        def read(self, table: str, at: datetime, **kw: Any) -> pl.DataFrame:
            seen.append((table, at))
            out: pl.DataFrame = self.inner.read(table, at, **kw)
            return out

    outside: list[str] = []
    for name in ("instrument_ids", "blocked_sessions"):
        orig = getattr(I, name)

        def wrap(*a: Any, _o: Any = orig, _n: str = name, **kw: Any) -> Any:
            outside.append(_n)
            return _o(*a, **kw)

        monkeypatch.setattr(I, name, wrap)
    hist = I.load_history(engine, Spy(SqlPitReader(engine, metadata)), as_of)  # type: ignore[arg-type]
    assert seen and all(at == as_of for _, at in seen), {at for _, at in seen if at != as_of}
    assert sorted(set(outside)) == ["blocked_sessions", "instrument_ids"]
    assert hist.returns.index.max() <= pd.Timestamp(as_of.date())


# --- D1: el `Market` (última versión) frente a lo conocido al decidir (base real) ----------------

SYSTEM_ETFS = ("EUNL.XETRA", "SXRP.XETRA", "4GLD.XETRA", "8PSG.XETRA", "XEON.XETRA", "LYXIB.MC")
REVISED = """
WITH ids AS (SELECT instrument_id, provider_symbol s FROM instrument_identifier_map
             WHERE provider = 'eodhd' AND provider_symbol = ANY(:s)),
p AS (SELECT s, instrument_id, valid_from, close, known_at,
             (valid_from + time '23:00') AT TIME ZONE 'UTC' AS decided
      FROM price_daily JOIN ids USING (instrument_id) WHERE valid_from >= '2010-01-01'),
latest AS (SELECT DISTINCT ON (instrument_id, valid_from) * FROM p
           ORDER BY instrument_id, valid_from, known_at DESC),
known AS (SELECT DISTINCT ON (instrument_id, valid_from) instrument_id, valid_from, close FROM p
          WHERE known_at <= decided ORDER BY instrument_id, valid_from, known_at DESC)
SELECT l.s, count(*) AS n,
       sum(CASE WHEN k.close IS NULL OR k.close <> l.close THEN 1 ELSE 0 END) AS differ
FROM latest l LEFT JOIN known k USING (instrument_id, valid_from) GROUP BY l.s
"""


@pytest.mark.integration
def test_the_latest_market_matches_what_was_known_at_each_decision() -> None:
    """D1: el gemelo y la puerta deciden con el `Market` en su última versión, no con lo conocido a
    las 23:00 UTC de cada sesión. Medido el 2026-12-08: 7 cierres de ~23.000 difieren (revisiones
    posteriores). Este test fija que el efecto sigue siendo despreciable (≤ 0,1 % de las sesiones,
    ≤ 0,5 % por ETF); si una ingesta futura lo cambiara, hay que construir el `Market` de decisión
    por fecha en vez de aceptar la desviación. El `known_at` de la historia descargada de golpe sale
    de la regla de publicación, no de la llegada real: esto no prueba más que esa regla."""
    import os

    url = os.environ.get("INVERSION_DATABASE_URL")
    if not url:
        pytest.skip("sin INVERSION_DATABASE_URL")
    with sa.create_engine(url).connect() as conn:
        rows = conn.execute(sa.text(REVISED), {"s": list(SYSTEM_ETFS)}).all()
    assert {r.s for r in rows} == set(SYSTEM_ETFS)
    total, differ = sum(r.n for r in rows), sum(r.differ for r in rows)
    assert differ <= 0.001 * total, f"{differ} de {total} cierres revisados después de decidir"
    for r in rows:
        assert r.differ <= 0.005 * r.n, (r.s, r.differ, r.n)
