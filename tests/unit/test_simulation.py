"""Simulador de asignación (hito 1.2): política calculada a mano y bootstrap."""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import polars as pl
import pytest

from inversion.backtest.config import load_tax, tax_on
from inversion.pit.api import FramePitReader
from inversion.simulation.bootstrap import block_indices, demeaned, paths
from inversion.simulation.daily import DAYS, Shapes, month_shape
from inversion.simulation.inputs import CLASSES, Expectations, History, latest_rates
from inversion.simulation.policy import PolicySpec, max_drawdown, simulate
from inversion.simulation.policy import tax_on as tax_on_vec
from inversion.simulation.run import (
    Margin,
    Mix,
    Scenario,
    scenario_returns,
    simulate_mix,
    stress_start,
    summarize,
    synthetic_returns,
)
from inversion.simulation.validate import drawdown_of, month_end

NO_COST = {"commission_rate": 0.0, "commission_min": 0.0, "taxes": False, "min_liquidity": 0.0}


def _r(*months: list[float]) -> np.ndarray:
    return np.array([list(months)], dtype=float)  # (1, M, K)


def test_flat_prices_without_costs_keep_value_and_zero_twr() -> None:
    spec = PolicySpec(targets=np.array([0.6, 0.4]), monthly=250.0, **NO_COST)
    res = simulate(np.zeros((3, 24, 2)), spec, cash_rate=0.02)
    assert np.allclose(res.nav[:, -1], 100 + 23 * 250)
    assert np.allclose(res.twr, 0.0)


def test_single_order_goes_to_laggard_then_band_sale_rebalances() -> None:
    # Mes 0: 1000 € a la clase 0 (empate: la primera). Mes 1: pesa 100 % > 50 + 7,5 → vende 500
    # y compra 500 de la clase 1.
    spec = PolicySpec(targets=np.array([0.5, 0.5]), initial=1000.0, monthly=0.0, **NO_COST)
    res = simulate(_r([0.0, 0.0], [0.0, 0.0]), spec, cash_rate=0.0)
    assert res.nav[0, -1] == pytest.approx(1000.0)
    spec2 = PolicySpec(targets=np.array([0.5, 0.5]), initial=1000.0, monthly=0.0, **NO_COST)
    # Si la clase 0 sube un 10 % en el mes 1 (ya rebalanceado 50/50): 550/1050 = 52,4 % < 57,5 %.
    res2 = simulate(_r([0.0, 0.0], [0.1, 0.0], [0.0, 0.0]), spec2, cash_rate=0.0)
    assert res2.nav[0, -1] == pytest.approx(1050.0)


def test_outer_cap_forces_sale_inside_band() -> None:
    # Objetivo 45 % con techo 50 %: tras subir, pesa ~51 % (< 52,5 %) → vende por el techo.
    spec = PolicySpec(
        targets=np.array([0.45, 0.55]),
        caps=np.array([0.50, 1.0]),
        initial=1000.0,
        monthly=0.0,
        half_spread_bp=np.array([10.0, 10.0]),  # el spread de la venta deja rastro en los costes
        **{**NO_COST},
    )
    base = simulate(_r([0.0, 0.0], [0.0, 0.0], [0.0, 0.0]), spec, cash_rate=0.0)
    up = simulate(_r([0.0, 0.0], [0.0, 0.0], [0.28, 0.0], [0.0, 0.0]), spec, cash_rate=0.0)
    assert up.costs[0] > base.costs[0]  # hubo una venta extra por el techo


def test_realized_gain_taxed_and_paid_next_june() -> None:
    # Enero 2026: 1000 € a la clase 0; sube un 50 %; en febrero vende hasta el 50 % (750 €, ganancia
    # 250 €). IRPF 19 % = 47,5 €, pagado en junio de 2027 (mes 18 desde enero).
    spec = PolicySpec(
        targets=np.array([0.5, 0.5]),
        initial=1000.0,
        monthly=0.0,
        commission_rate=0.0,
        commission_min=0.0,
        min_liquidity=0.0,
    )
    months = [[0.5, 0.0]] + [[0.0, 0.0]] * 18
    res = simulate(np.array([months]), spec, cash_rate=0.0, start_month=1)
    assert res.taxes_paid[0] == pytest.approx(0.19 * 250.0)
    assert res.nav[0, -1] == pytest.approx(1500.0 - 0.19 * 250.0)


def test_distribution_is_cash_and_taxable_income() -> None:
    spec = PolicySpec(
        targets=np.array([1.0]),
        initial=1200.0,
        monthly=0.0,
        distribution_yield=np.array([0.12]),
        commission_rate=0.0,
        commission_min=0.0,
        min_liquidity=0.0,
    )
    res = simulate(np.zeros((1, 1, 1)), spec, cash_rate=0.0, start_month=1)
    assert res.nav[0, -1] == pytest.approx(1200.0)  # 12 € pasan de la clase a la liquidez
    assert res.final_net[0] == pytest.approx(1200.0 - 0.19 * 12.0)


def test_ibkr_pays_nothing_below_threshold() -> None:
    spec = PolicySpec(targets=np.array([0.0]), initial=9000.0, monthly=0.0, **NO_COST)
    res = simulate(np.zeros((1, 12, 1)), spec, cash_rate=0.04)
    assert res.nav[0, -1] == pytest.approx(9000.0)


def test_commission_minimum_applies_per_order() -> None:
    spec = PolicySpec(targets=np.array([1.0]), initial=100.0, monthly=0.0, taxes=False,
                      min_liquidity=0.0)  # fmt: skip
    res = simulate(np.zeros((1, 1, 1)), spec, cash_rate=0.0)
    assert res.costs[0] == pytest.approx(3.0)  # máx(3 €, 0,05 % × 97 €)


def test_vector_tax_matches_engine_scale() -> None:
    scale, _ = load_tax().scale(2026)
    bases = np.array([-100.0, 0.0, 5000.0, 6000.0, 30000.0, 250000.0, 400000.0])
    expected = [tax_on(max(b, 0.0), scale) for b in bases]
    assert np.allclose(tax_on_vec(bases, scale), expected)


def test_max_drawdown() -> None:
    twr = np.array([[0.1, -0.5, 0.2, 0.0]])
    assert max_drawdown(twr)[0] == pytest.approx(-0.5)


def test_blocks_are_consecutive_and_reproducible() -> None:
    a = block_indices(500, 50, 120, 12, 24, seed=7)
    b = block_indices(500, 50, 120, 12, 24, seed=7)
    assert np.array_equal(a, b) and a.min() >= 0 and a.max() < 500
    steps = np.diff(a, axis=1)
    runs = (steps != 1).sum(axis=1)  # saltos = número de bloques − 1
    assert (runs <= 120 // 12).all() and (runs >= 120 // 24 - 1).all()


def test_demeaned_median_matches_declared_and_keeps_correlation() -> None:
    rng = np.random.default_rng(3)
    common = rng.normal(0, 0.03, 600)
    hist = np.column_stack(
        [np.expm1(0.01 + common + rng.normal(0, 0.02, 600)), np.expm1(-0.002 + 0.5 * common)]
    )
    adj = demeaned(hist, np.array([0.05, 0.02]))
    assert np.allclose(np.log1p(adj).mean(axis=0) * 12, np.log1p([0.05, 0.02]))
    assert np.corrcoef(adj, rowvar=False)[0, 1] == pytest.approx(
        np.corrcoef(hist, rowvar=False)[0, 1], abs=1e-3
    )
    idx = block_indices(600, 4000, 120, 12, 24, seed=1)
    growth = np.expm1(np.log1p(paths(adj, idx)).sum(axis=1))  # (P, K) a 10 años
    median = np.median(growth, axis=0)
    assert median == pytest.approx(np.array([1.05, 1.02]) ** 10 - 1, rel=0.08)


def test_group_cap_sells_equity_members_above_target() -> None:
    # Parte de 400 / 50 / 550 € (objetivos 40 / 5 / 55 %, techo del grupo de renta variable 50 %).
    # Global y España suben un 30 %: 520 + 65 = 585 de 1135 = 51,5 % > 50 %, aunque ninguna supera
    # su banda (45,8 % < 47,5 %; 5,7 % < 12,5 %) → ambas se venden hasta su objetivo. Al subir otro
    # 50 % el mes siguiente, la cartera con el techo gana menos.
    def run(caps: tuple[tuple[tuple[int, ...], float], ...]) -> float:
        spec = PolicySpec(
            targets=np.array([0.40, 0.05, 0.55]),
            group_caps=caps,
            initial=0.0,
            monthly=0.0,
            **NO_COST,
        )
        months = [[0.3, 0.3, 0.0], [0.5, 0.5, 0.0]]
        res = simulate(
            np.array([months]), spec, cash_rate=0.0, initial_values=np.array([400.0, 50.0, 550.0])
        )
        return float(res.nav[0, -1])

    capped, free = run((((0, 1), 0.50),)), run(())
    # Con techo: mes 2 en 454 / 56,75 / 624,25 → 454 × 1,5 + 56,75 × 1,5 + 624,25 = 1390,375.
    assert capped == pytest.approx(1390.375)
    assert free == pytest.approx(520 * 1.5 + 65 * 1.5 + 550)  # 1427,5


def test_fifo_sells_oldest_lots_first() -> None:
    # Octubre: 1000 € en cada clase (lote 0, precio 1). Sube la 0 un 100 % y la 1 un 200 %.
    # Noviembre: aporta 1000 → compra la 0 (déficit 1000) a precio 2: lote 1 = 500 unidades a 2.
    # La 1 cae un 90 %. Diciembre: aporta 1000; la 0 pesa 3000 / 4300 = 69,8 % > techo 65 % → vende
    # hasta el 50 %: 850 € = 425 unidades, todas del lote 0 (coste 425) → ganancia 425 (con coste
    # medio, 1,333 por unidad, sería 283,33). IRPF 19 % = 80,75 €, pagado en junio.
    spec = PolicySpec(
        targets=np.array([0.5, 0.5]),
        band=0.5,
        caps=np.array([0.65, 1.0]),
        initial=0.0,
        monthly=1000.0,
        commission_rate=0.0,
        commission_min=0.0,
        min_liquidity=0.0,
    )
    months = [[1.0, 2.0], [0.0, -0.9]] + [[0.0, 0.0]] * 7
    res = simulate(
        np.array([months]), spec, cash_rate=0.0, start_month=10,
        initial_values=np.array([1000.0, 1000.0]),
    )  # fmt: skip
    assert res.taxes_paid[0] == pytest.approx(0.19 * 425.0)


# --- No-lookahead de las rentabilidades esperadas -------------------------------------------------


def _rates_reader(poison: bool) -> FramePitReader:
    def frame(rows: list[dict[str, object]]) -> pl.DataFrame:
        return pl.DataFrame(
            [{**r, "naturaleza": "hecho", "quality_flag": "ok", "valid_to": None} for r in rows]
        )

    early = datetime(2026, 1, 2, tzinfo=UTC)
    late = datetime(2026, 6, 2, tzinfo=UTC)
    estr = [
        {"rate_code": "ESTR", "valid_from": date(2026, 1, 1), "rate_pct": 2.0, "known_at": early}
    ]
    curve = [
        {"curve_code": "EA_ALL", "tenor_months": 60, "valid_from": date(2026, 1, 1),
         "yield_pct": 3.0, "known_at": early},
    ]  # fmt: skip
    if poison:  # datos posteriores a la fecha del cálculo, con valores absurdos
        estr.append({"rate_code": "ESTR", "valid_from": date(2026, 6, 1), "rate_pct": 50.0,
                     "known_at": late})  # fmt: skip
        curve.append({"curve_code": "EA_ALL", "tenor_months": 60, "valid_from": date(2026, 6, 1),
                      "yield_pct": 60.0, "known_at": late})  # fmt: skip
    return FramePitReader({"risk_free_rate": frame(estr), "yield_curve": frame(curve)})


def test_expectations_ignore_data_known_after_as_of() -> None:
    as_of = datetime(2026, 3, 1, tzinfo=UTC)
    clean = latest_rates(_rates_reader(False), as_of)
    poisoned = latest_rates(_rates_reader(True), as_of)
    assert clean == poisoned == pytest.approx((0.02, 0.03))
    # Y sí los ve cuando ya se conocen.
    assert latest_rates(_rates_reader(True), datetime(2026, 7, 1, tzinfo=UTC)) == pytest.approx(
        (0.5, 0.6)
    )


def test_expectations_abstain_without_data() -> None:
    with pytest.raises(ValueError, match="me abstengo"):
        latest_rates(FramePitReader({}), datetime(2026, 3, 1, tzinfo=UTC))


def test_declared_returns_per_class() -> None:
    drag = {"rv": 0.002, "es": 0.005, "bonos": 0.0015, "oro": 0.003, "mon": 0.001}
    ann = Expectations(estr=0.02, bond_yield=0.03, premium=0.035).annual(drag)
    assert ann == pytest.approx(
        [0.019 + 0.035 - 0.002, 0.019 + 0.035 - 0.005, 0.0285, 0.016, 0.019]
    )  # monetario = €STR − TER


# --- Escenarios de crisis, margen y rapidez ------------------------------------------------------


def _history(n: int = 600, seed: int = 5) -> History:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("1972-10-01", periods=n, freq="MS")
    rets = pd.DataFrame(rng.normal(0.005, 0.03, (n, len(CLASSES))), index=idx,
                        columns=list(CLASSES))  # fmt: skip
    rets["mon"] = 0.03 / 12  # el monetario rinde la liquidez, sin volatilidad
    rate = pd.Series(0.03, index=idx)
    return History(rets, rate, 0, dict.fromkeys(CLASSES, 0.0))


def test_scenarios_reproduce_history_and_gold_as_cash() -> None:
    h = _history()
    sc = Scenario("t", "1973-01", "1974-12")
    rets, rate = scenario_returns(h, sc)
    assert rets.shape == (24, len(CLASSES))
    assert np.allclose(rets, h.returns.loc["1973-01":"1974-12", list(CLASSES)].to_numpy())
    gold, _ = scenario_returns(h, Scenario("t", "1973-01", "1974-12", gold_as_cash=True))
    assert np.allclose(gold[:, CLASSES.index("oro")], rate / 12)
    assert np.allclose(np.delete(gold, CLASSES.index("oro"), 1), np.delete(rets, 3, 1))


def test_synthetic_scenario_totals() -> None:
    r, _ = synthetic_returns(0.02)
    total = np.prod(1 + r, axis=0) - 1
    assert total[CLASSES.index("rv")] == pytest.approx(-0.55)
    assert total[CLASSES.index("es")] == pytest.approx(-0.55)
    assert total[CLASSES.index("bonos")] == pytest.approx(-0.15)


def test_stress_starts_at_band_edge_without_passing_the_cap() -> None:
    spec = PolicySpec(targets=np.zeros(4), group_caps=(((0, 1), 0.50),))
    v0, c0 = stress_start(Mix("m", {"rv": 0.36, "es": 0.04, "bonos": 0.5}), spec, 30_000.0)
    assert v0[:2].sum() == pytest.approx(0.475 * 30_000)  # 40 % + 7,5 pp
    assert v0[0] / v0[1] == pytest.approx(9.0)  # España sigue siendo el 10 % de la renta variable
    assert v0.sum() + c0 == pytest.approx(30_000)
    v1, _ = stress_start(Mix("m", {"rv": 0.45, "es": 0.05, "bonos": 0.45}), spec, 30_000.0)
    assert v1[:2].sum() == pytest.approx(0.50 * 30_000)  # 50 + 7,5 pasaría el techo del 50 %


def test_margin_line_never_negative_and_applied_to_every_drawdown() -> None:
    m = Margin.through([(0.25, 0.04), (0.6, 0.09)])
    assert m(0.6) == pytest.approx(0.09) and m(0.25) == pytest.approx(0.04)
    assert Margin(0.2, -0.05)(0.0) == 0.0
    res = simulate(np.full((50, 24, 4), 0.0), PolicySpec(targets=np.array([0.6, 0, 0.4, 0]),
                                                         **NO_COST), cash_rate=0.0)  # fmt: skip
    mix = Mix("60_40", {"rv": 0.6, "bonos": 0.4})
    out = summarize(res, mix, "12-24", m, 0.25, 24)
    assert out.drawdown_pct["p50"] == pytest.approx(-0.09)  # caída 0 + margen


def test_measured_margin_uses_daily_minimum() -> None:
    days = pd.bdate_range("2020-01-01", "2020-04-30")
    s = pd.Series(1.0, index=days)
    s.loc["2020-03-16":"2020-03-20"] = (
        0.8  # caída diaria del 20 % que se recupera antes de fin de mes
    )
    s.loc["2020-03-31"] = 0.95
    assert drawdown_of(s) == pytest.approx(-0.2)
    assert drawdown_of(month_end(s)) == pytest.approx(-0.05)


def test_ten_thousand_paths_under_thirty_seconds() -> None:
    h = _history()
    mix = Mix("60_40", {"rv": 0.6, "bonos": 0.4})
    spec = PolicySpec(targets=mix.vector())
    t = time.perf_counter()
    res = simulate_mix(h, np.array([0.05, 0.05, 0.03, 0.02, 0.03]), 0.02, mix, spec)
    assert time.perf_counter() - t < 30
    assert res.nav.shape == (10_000, 121)
    again = simulate_mix(h, np.array([0.05, 0.05, 0.03, 0.02, 0.03]), 0.02, mix, spec)
    assert np.array_equal(res.nav, again.nav)  # semilla fija


def test_same_paths_for_every_mix() -> None:
    h = _history()
    a = Mix("a", {"rv": 0.6, "bonos": 0.4})
    b = Mix("b", {"rv": 0.3, "bonos": 0.7})
    ann = np.array([0.05, 0.05, 0.03, 0.02, 0.03])
    ra = simulate_mix(h, ann, 0.0, a, PolicySpec(targets=a.vector(), **NO_COST), n_paths=200)
    rb = simulate_mix(h, ann, 0.0, b, PolicySpec(targets=b.vector(), **NO_COST), n_paths=200)
    # Con los mismos meses, la mezcla con más renta variable gana más donde la renta variable
    # supera a los bonos: la diferencia sale de la mezcla, no del azar.
    assert np.corrcoef(ra.nav[:, -1], rb.nav[:, -1])[0, 1] > 0.5


# --- Recorridos diarios dentro del mes (plan 1.3 §3) ---------------------------------------------


def _daily(start: str, values: list[float]) -> pd.Series:
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)))


def test_bridge_ends_exactly_at_month_return() -> None:
    level = _daily("2020-02-03", [100.0] * 20 + [100, 90, 70, 80, 95, 85] + [86.0] * 16)
    got = month_shape([(1.0, level)], pd.Timestamp("2020-03-01"))
    assert got is not None
    dev, frac = got
    n = int((frac < 1).sum()) + 1
    assert dev[n - 1] == pytest.approx(0.0) and frac[n - 1] == pytest.approx(1.0)
    assert (dev[n:] == 0).all() and (frac[n:] == 1).all()
    # Con la rentabilidad real del mes, el puente reproduce el recorrido.
    inside = level["2020-03-01":"2020-03-31"]
    r = inside.iloc[-1] / 100.0 - 1
    path = np.exp(frac[:n] * np.log1p(r) + dev[:n])
    assert np.allclose(path, inside.to_numpy() / 100.0)


def test_month_without_enough_sessions_is_none() -> None:
    level = _daily("2020-03-02", [100.0] * 5)
    assert month_shape([(1.0, level)], pd.Timestamp("2020-03-01")) is None


def test_later_data_does_not_change_earlier_month() -> None:
    a = _daily("2020-02-03", list(np.linspace(100, 120, 45)))
    b = pd.concat([a, _daily("2020-04-06", [500.0] * 30)])
    m = pd.Timestamp("2020-03-01")
    sa, sb = month_shape([(1.0, a)], m), month_shape([(1.0, b)], m)
    assert sa is not None and sb is not None
    assert np.allclose(sa[0], sb[0]) and np.allclose(sa[1], sb[1])


def test_weighted_parts_rebalance_at_month_start() -> None:
    m = pd.Timestamp("2020-03-01")
    up = _daily("2020-02-03", [100.0] * 20 + [110.0] * 22)  # +10 % el primer día de marzo
    flat = _daily("2020-02-03", [50.0] * 42)
    got = month_shape([(0.6, up), (0.4, flat)], m)
    assert got is not None
    dev, frac = got
    n = int((frac < 1).sum()) + 1
    path = np.exp(frac[:n] * np.log(1.06) + dev[:n])
    assert np.allclose(path, 1.06)  # 0,6 × 1,10 + 0,4 × 1 desde la primera sesión


def test_linear_shapes_give_monthly_drawdown() -> None:
    rng = np.random.default_rng(2)
    one = rng.normal(0.005, 0.04, (20, 36, 1))
    spec1 = PolicySpec(targets=np.array([0.95]), **NO_COST)
    lin1 = Shapes.linear(36, 1)
    idx = np.tile(np.arange(36), (20, 1))
    res1 = simulate(one, spec1, 0.0, shapes=(lin1.dev, lin1.frac, idx))
    assert res1.daily_dd is not None
    # Una clase con recorrido lineal: el mínimo de cada mes está en sus extremos.
    assert np.allclose(res1.daily_dd, max_drawdown(res1.twr))
    # Dos clases en sentidos contrarios pueden tener un mínimo a mitad de mes (suma de
    # exponenciales): la diaria nunca es menor caída que la mensual, y aquí apenas difiere.
    two = rng.normal(0.005, 0.04, (20, 36, 2))
    spec2 = PolicySpec(targets=np.array([0.6, 0.4]), **NO_COST)
    lin2 = Shapes.linear(36, 2)
    res2 = simulate(two, spec2, 0.0, shapes=(lin2.dev, lin2.frac, idx))
    assert res2.daily_dd is not None
    monthly = max_drawdown(res2.twr)
    assert (res2.daily_dd <= monthly + 1e-12).all()
    assert np.allclose(res2.daily_dd, monthly, atol=0.002)


def test_intramonth_crash_is_seen_by_buy_and_hold_portfolio() -> None:
    # 1000 € en cada clase. La 0 cae un 40 % a mitad de mes y termina plana; la 1, plana:
    # el valor diario mínimo es 600 + 1000 = 1600 de 2000 → caída diaria −20 %, mensual 0.
    dev = np.zeros((1, DAYS, 2))
    dev[0, 10, 0] = np.log(0.6)
    frac = np.broadcast_to(np.linspace(1 / DAYS, 1, DAYS)[None, :, None], (1, DAYS, 2)).copy()
    spec = PolicySpec(targets=np.array([0.5, 0.5]), initial=0.0, monthly=0.0, **NO_COST)
    res = simulate(np.zeros((1, 1, 2)), spec, 0.0, initial_values=np.array([1000.0, 1000.0]),
                   shapes=(dev, frac, np.zeros((1, 1), dtype=np.intp)))  # fmt: skip
    assert res.daily_dd is not None
    assert res.daily_dd[0] == pytest.approx(-0.2)
    assert max_drawdown(res.twr)[0] == pytest.approx(0.0)


def test_etf_levels_are_split_adjusted_and_cut_at_as_of() -> None:
    from inversion.backtest.market import Bar, InstrumentInfo, Market
    from inversion.simulation.daily import _etf

    days = list(pd.bdate_range("2020-01-01", periods=30).date)
    bars = {d: Bar(open=None, close=100.0 if i < 10 else 50.0, volume=1e6) for i, d in
            enumerate(days)}  # fmt: skip
    m = Market(info={1: InstrumentInfo(1, "EUR", "etf", "XETRA")}, bars={1: bars},
               splits={1: {days[10]: 2.0}})  # fmt: skip
    s = _etf(m, 1, datetime(2020, 1, 25, tzinfo=UTC))
    assert (s == 50.0).all()  # el split 2:1 no es una caída
    assert s.index.max() < pd.Timestamp("2020-01-25")  # nada conocido después de as_of


def test_buy_threshold_accumulates_cash_like_the_engine_min_order() -> None:
    # Una sola clase al 100 %, sin rentabilidad ni IRPF; comisión fija de 3 € por orden, que se
    # descuenta antes de comparar con el umbral (como `min_order_eur` en el motor). Aportaciones de
    # 100 € y luego 250 €/mes durante 8 meses. Sin umbral: 8 órdenes. Con 500 €: compra en el mes 3
    # (600 − 3 = 597) y en el 6 (750 − 3 = 747); en el 5 y el 8 (500 − 3 = 497) espera: 2 órdenes.
    k = len(CLASSES)
    tg = np.zeros(k)
    tg[0] = 1.0
    rets = np.zeros((1, 8, k))
    spec = PolicySpec(targets=tg, commission_rate=0.0, commission_min=3.0, taxes=False,
                      min_liquidity=0.0)  # fmt: skip
    every = simulate(rets, spec, 0.0)
    thr = simulate(rets, replace(spec, min_order=500.0), 0.0)
    assert every.costs[0] == pytest.approx(24.0)
    assert thr.costs[0] == pytest.approx(6.0)


def test_rolling_windows_are_75_ten_year_windows() -> None:
    from datetime import date

    from inversion.simulation.validate import rolling_windows

    w = rolling_windows()
    assert len(w) == 75
    assert w[0] == (date(2010, 10, 1), date(2020, 9, 30))
    assert w[-1] == (date(2016, 12, 1), date(2026, 11, 30))
    assert all((b.year - a.year) * 12 + b.month - a.month + 1 == 120 for a, b in w)


def test_money_class_follows_todays_rate_in_bootstrap_paths() -> None:
    # La historia sintética da al monetario un 3 % anual; con un €STR declarado del 2 % y un TER
    # del 0,10 %, cada mes de cada trayectoria rinde (1,019)^(1/12) − 1, sin ruido histórico.
    h = _history()
    rets = h.returns.copy()
    rets["mon"] = np.linspace(0.0, 0.01, len(rets))  # tipos históricos que oscilan
    h = History(rets, h.cash_rate, 0, h.drag)
    mix = Mix("m", {"mon": 0.95})
    ann = np.array([0.05, 0.05, 0.03, 0.02, 0.019])
    spec = PolicySpec(targets=mix.vector(), **NO_COST)
    res = simulate_mix(h, ann, 0.0, mix, spec, n_paths=50, months=24)
    assert np.std(res.twr[:, 5:]) < 1e-9


def test_survival_ladder_quiet_changes_nothing_and_deep_fall_derisks() -> None:
    from inversion.simulation.policy import SimLadder

    rng = np.random.default_rng(3)
    ret = rng.normal(0.004, 0.03, (50, 36, 3))
    ret[:, :, 2] = 0.0002  # monetario
    ret[:, 3:9, 0] = -0.08  # crac: −40 % en seis meses en la clase 0
    tg = np.array([0.5, 0.3, 0.2])
    base = PolicySpec(targets=tg, initial=10_000.0, monthly=200.0, **NO_COST)
    steps = ((0.5, 0.3, 0.2), (0.4, 0.3, 0.3), (0.3, 0.3, 0.4), (0.2, 0.3, 0.5))
    quiet = ret.copy()
    quiet[:, 3:9, 0] = 0.004  # sin crac: la caída nunca llega al −25 %
    zero = SimLadder(steps, (0.0, 0.0, 0.0, 0.0))
    calm = simulate(quiet, replace(base, risk_overlay=zero), 0.0)
    np.testing.assert_allclose(calm.nav, simulate(quiet, base, 0.0).nav)  # S = 0: no actúa
    plain = simulate(ret, base, 0.0)
    assert calm.reduced_months is not None and (calm.reduced_months == 0).all()
    tight = SimLadder(steps, (0.20, 0.15, 0.10, 0.0), max_change=0.10)
    hot = simulate(ret, replace(base, risk_overlay=tight), 0.0)
    assert hot.max_step is not None and (hot.max_step >= 1).all()
    assert hot.reduced_months is not None and hot.reduced_months.max() > 0
    # Con el crac, la regla corta pérdidas: la caída máxima mediana es menor.
    assert np.median(max_drawdown(hot.twr)) > np.median(max_drawdown(plain.twr))
    with pytest.raises(ValueError, match="escalera"):
        simulate(ret, replace(base, risk_overlay=SimLadder(steps[1:], (0.1, 0.1, 0.0))), 0.0)
    coarse = ((0.5, 0.3, 0.2), (0.0, 0.0, 1.0))
    with pytest.raises(ValueError, match="salto"):
        simulate(ret, replace(base, risk_overlay=SimLadder(coarse, (0.1, 0.0))), 0.0)


def test_spain_share_cap_in_the_simulator_matches_the_engine_rule() -> None:
    """Preregistro 2.7, como el motor: España (clase 1) solo se compra hasta el 15 % de la renta
    variable (clases 0 y 1). Se mide con España subiendo un 100 % en el mes: lo que gana el
    patrimonio es exactamente lo comprado de España."""
    tg = np.array([0.15, 0.25, 0.50])
    rets = np.array([[[0.0, 1.0, 0.0]]])

    def bought_spain(share_caps: tuple[tuple[int, tuple[int, ...], float], ...]) -> float:
        spec = PolicySpec(targets=tg, share_caps=share_caps, initial=0.0, monthly=0.0, **NO_COST)
        res = simulate(rets, spec, cash_rate=0.0, initial_values=np.array([150.0, 0.0, 450.0]),
                       initial_cash=400.0)  # fmt: skip
        return float(res.nav[0, -1] - res.nav[0, 0])

    assert bought_spain(((1, (0, 1), 0.15),)) == pytest.approx(0.15 * 150 / 0.85)
    assert bought_spain(()) > 100  # sin la corrección, todo lo invertible va a España


def test_spain_above_its_band_is_sold_to_its_target_share_in_the_simulator() -> None:
    # España 50 / 150 = 33 % de la renta variable (> 22,5 %): vende hasta el 10 % (3/30):
    # (50 − 0,10 × 150) / 0,9 = 38,89 €; con España bajando un 100 %, la pérdida es lo que queda.
    tg = np.array([0.27, 0.03, 0.70])
    spec = PolicySpec(targets=tg, share_caps=((1, (0, 1), 0.15),), initial=0.0, monthly=0.0,
                      **NO_COST)  # fmt: skip
    res = simulate(np.array([[[0.0, -1.0, 0.0]]]), spec, cash_rate=0.0,
                   initial_values=np.array([100.0, 50.0, 700.0]), initial_cash=150.0)  # fmt: skip
    left = 50 - (50 - 0.10 * 150) / 0.9
    assert float(res.nav[0, 0] - res.nav[0, -1]) == pytest.approx(left)


def test_class_max_on_buys_in_the_simulator_matches_the_engine_rule() -> None:
    """Preregistro 2.7b, como el motor: desde `buy_caps_from`, la clase 1 (máximo 15 %) solo se
    compra hasta su máximo; si no llega a la compra mínima, compra la siguiente más rezagada. Se
    mide con la clase 1 subiendo un 100 %: la ganancia es lo que tiene de ella tras la compra."""
    rets = np.array([[[0.0, 1.0]]])

    def held(**kw: object) -> float:
        spec = PolicySpec(
            targets=np.array([0.70, 0.15]),
            caps=np.array([1.0, 0.15]),
            initial=0.0,
            monthly=0.0,
            **NO_COST,
            **kw,
        )  # type: ignore[arg-type]
        res = simulate(rets, spec, cash_rate=0.0, initial_values=np.array([6800.0, 300.0]),
                       initial_cash=2900.0)  # fmt: skip
        return float(res.nav[0, -1] - res.nav[0, 0])

    assert held() == pytest.approx(1700.0)  # 300 + los 1.400 invertibles
    assert held(buy_caps_from=6667.0) == pytest.approx(1500.0)  # hasta el 15 % de 10.000
    assert held(buy_caps_from=6667.0, min_order=1300.0) == pytest.approx(300.0)
    assert held(buy_caps_from=20000.0) == pytest.approx(1700.0)
