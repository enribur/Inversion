"""Casos del backtester calculados a mano (docs/plan_hito_0_6.md §3).

Cada esperado lleva su cálculo al lado. Costes de `simple_costs`: tarifa fija 0,05 % con mínimo de
3 €, spread de 10 pb (se paga la mitad, 5 pb), sin slippage; cambio de divisa 0,002 %, mínimo 2 €.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pytest

from inversion.backtest.config import (
    BacktestConfig,
    OrderPolicy,
    Tariff,
    load_delisting,
    load_tax,
)
from inversion.backtest.costs import trade_costs
from inversion.backtest.engine import BacktestResult, FixedWeights, run_backtest
from inversion.backtest.market import Bar, InstrumentInfo, Market
from inversion.backtest.orders import Order, risk_check
from inversion.backtest.synthetic import etf, flat_bars, pit_reader, simple_costs, weekdays
from inversion.backtest.tax import TaxBook
from inversion.pit.api import PitView
from inversion.validation.tracking import SinRegistro

TAX = load_tax()
DELIST = load_delisting()
COSTS = simple_costs()


@dataclass
class Scripted:
    """Pesos objetivo solo en las fechas indicadas."""

    schedule: dict[date, dict[int, float]]
    name: str = "guion"
    tables: frozenset[str] = frozenset({"price_daily"})

    def is_rebalance_day(self, day: date, prev: date | None) -> bool:
        del prev
        return day in self.schedule

    def target_weights(self, view: PitView, day: date) -> dict[int, float]:
        del view
        return self.schedule[day]


def run(market: Market, strategy: object, **kw: object) -> BacktestResult:
    days = market.sessions(date(1900, 1, 1), date(2100, 1, 1))
    base: dict[str, object] = {
        "start": days[0],
        "end": days[-1],
        "initial_capital": 1000.0,
        "monthly_contribution": 0.0,
        "order_policy": OrderPolicy.COMPLETO,
        "rebalance_band": 0.0,
    }
    cfg = BacktestConfig.model_validate({**base, **kw})
    return run_backtest(
        cfg, strategy, market, pit_reader(market), COSTS, TAX, DELIST, tracker=SinRegistro("test")
    )  # type: ignore[arg-type]


def stepped(days: list[date], changes: dict[date, float], start: float) -> dict[date, Bar]:
    price, out = start, {}
    for d in days:
        price = changes.get(d, price)
        out[d] = Bar(open=price, close=price, volume=1e6)
    return out


# --- 1. Compra y venta en EUR con comisión mínima y spread ----------------------------------------


def test_case_01_buy_sell_eur_with_costs() -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 3, 31))
    sell_day = days[40]
    m = Market(info={1: etf(1)}, bars={1: stepped(days, {days[20]: 12.0}, 10.0)})
    res = run(m, Scripted({days[0]: {1: 1.0}, sell_day: {}}))
    buy, sale = res.trades
    # Decisión día 0: invertible 1000 − holgura (3 € comisión + 2 € divisa) = 995 → 99 títulos.
    assert (buy.day, buy.qty) == (days[1], 99)
    assert buy.price_local == pytest.approx(10.005)  # 10 × (1 + 5 pb)
    assert buy.costs.commission == 3.0  # máx(3, 0,05 % × 990,495 = 0,50)
    cost = 99 * 10.005 + 3  # 993,495
    assert sale.day == days[41] and sale.qty == 99
    assert sale.price_local == pytest.approx(11.994)  # 12 × (1 − 5 pb)
    proceeds = 99 * 11.994 - 3  # 1184,406
    assert sale.realized_gain == pytest.approx(proceeds - cost)  # 190,911
    assert res.final_nav == pytest.approx(1000 - cost + proceeds)  # 1190,911
    assert res.latent_tax == pytest.approx(0.19 * (proceeds - cost))  # IRPF 2023 aún sin pagar
    assert res.costs_breakdown["comision"] == 6.0


# --- 2. FIFO --------------------------------------------------------------------------------------


def test_case_02_fifo_partial_sale() -> None:
    book = TaxBook(TAX)
    book.buy(1, date(2023, 1, 10), 10, 1000)
    book.buy(1, date(2023, 2, 10), 10, 1200)
    book.buy(1, date(2023, 3, 10), 10, 1500)
    rec = book.sell(1, date(2023, 9, 1), 15, 15 * 140)
    assert rec.cost == pytest.approx(
        1000 + 5 * 120
    )  # el lote entero de enero y la mitad del de febrero
    assert rec.gain == pytest.approx(2100 - 1600)
    assert [(lot.qty, lot.cost_eur) for lot in book.lots[1]] == [(5, 600), (10, 1500)]


# --- 3. Regla de los dos meses --------------------------------------------------------------------


def test_case_03_two_month_rule_repurchase_after() -> None:
    book = TaxBook(TAX)
    book.buy(1, date(2023, 1, 2), 10, 1000)
    first = book.sell(1, date(2023, 5, 2), 10, 800)  # pérdida −200
    assert first.gain == -200  # todavía computa: no hay recompra (aún)
    book.buy(1, date(2023, 6, 15), 4, 340)  # recompra de 4 en los dos meses siguientes
    assert first.gain == pytest.approx(-120) and first.deferred == pytest.approx(
        -80
    )  # 4/10 diferido
    assert book.lots[1][0].deferred_loss == pytest.approx(-80)
    second = book.sell(1, date(2023, 12, 1), 4, 360)  # ganancia 20 + pérdida liberada −80
    assert second.gain == pytest.approx(-60)
    assert book.gains[2023] == pytest.approx(-120 - 60)


def test_case_03b_two_month_rule_purchase_before() -> None:
    book = TaxBook(TAX)
    book.buy(1, date(2023, 1, 2), 10, 1000)
    book.buy(1, date(2023, 4, 15), 5, 425)  # compra en los dos meses anteriores a la venta
    rec = book.sell(1, date(2023, 5, 2), 10, 800)  # FIFO: vende los de enero, pérdida −200
    assert rec.deferred == pytest.approx(-100)  # 5 de 10 títulos recomprados
    assert rec.gain == pytest.approx(-100)
    assert book.lots[1][0].deferred_loss == pytest.approx(-100)


def test_case_03c_repurchase_after_window_does_not_defer() -> None:
    book = TaxBook(TAX)
    book.buy(1, date(2023, 1, 2), 10, 1000)
    rec = book.sell(1, date(2023, 5, 2), 10, 800)
    book.buy(1, date(2023, 7, 3), 10, 800)  # más de dos meses después
    assert rec.gain == -200 and rec.deferred == 0


# --- 4. Distribución con retención ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("isin", "withheld", "payable"), [("IE00000001", 0.0, 9.5), ("ES00000001", 9.5, 0.0)]
)
def test_case_04_distribution_withholding(isin: str, withheld: float, payable: float) -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 2, 28))
    m = Market(
        info={1: etf(1, isin=isin)},
        bars={1: flat_bars(days, 10.0)},
        distributions={1: {days[10]: (0.5, "EUR")}},
    )
    res = run(m, Scripted({days[0]: {1: 1.0}}), costs=False)
    assert res.trades[0].qty == 100  # 1000 / 10
    # 100 títulos × 0,50 = 50 € brutos; retención española del 19 % (a cuenta) o ninguna (Irlanda).
    assert res.records[-1].cash == pytest.approx(50 - withheld)
    assert res.latent_tax == pytest.approx(payable)  # 19 % × 50 = 9,5 − pagos a cuenta


# --- 5. Compra en USD -----------------------------------------------------------------------------


def test_case_05_usd_trade_gain_includes_currency() -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 3, 31))
    fx = {d: (1.25 if d < days[30] else 1.0) for d in days}  # USD por EUR
    m = Market(info={1: etf(1, "USD")}, bars={1: flat_bars(days, 20.0)}, fx={"USD": fx})
    res = run(m, Scripted({days[0]: {1: 1.0}, days[40]: {}}), costs=False)
    buy, sale = res.trades
    assert buy.qty == 62  # 20 USD = 16 €; 1000 / 16 = 62,5
    assert buy.value_eur == pytest.approx(62 * 20 / 1.25)  # 992
    assert sale.value_eur == pytest.approx(62 * 20 / 1.0)  # 1240
    assert sale.realized_gain == pytest.approx(248)  # toda la ganancia es por divisa
    with_costs = run(m, Scripted({days[0]: {1: 1.0}, days[40]: {}}))
    assert with_costs.trades[0].costs.fx == 2.0  # máx(2 €, 0,002 % de ≈ 990 €)


# --- 6. Split y contrasplit -----------------------------------------------------------------------


@pytest.mark.parametrize(("ratio", "price_after"), [(10.0, 1.0), (0.1, 100.0)])
def test_case_06_split_keeps_value_and_cost(ratio: float, price_after: float) -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 2, 28))
    m = Market(
        info={1: etf(1)},
        bars={1: stepped(days, {days[10]: price_after}, 10.0)},
        splits={1: {days[10]: ratio}},
    )
    res = run(m, Scripted({days[0]: {1: 1.0}}), costs=False)
    before, after = res.records[9], res.records[10]
    assert after.nav == pytest.approx(before.nav)  # 100 × 10 = 1000 × 1 (o 10 × 100)
    assert res.latent_tax == pytest.approx(0.0)  # coste 1000 → valor 1000: sin plusvalía


# --- 7. ITF ---------------------------------------------------------------------------------------


def test_case_07_itf_only_on_listed_spanish_buys() -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 1, 31))
    listed = InstrumentInfo(1, "EUR", "accion", "MC", "ES0000000001")
    other = InstrumentInfo(2, "EUR", "accion", "MC", "ES0000000002")
    m = Market(
        info={1: listed, 2: other},
        bars={1: flat_bars(days, 50.0), 2: flat_bars(days, 50.0)},
        itf_lists={2023: frozenset({"ES0000000001"})},
    )
    d = days[5]
    buy = trade_costs(COSTS, m, Tariff.FIJA, 1, d, +1, 10, 50.0)
    assert buy.itf == pytest.approx(0.002 * 500)  # 0,2 % del valor de compra = 1 €
    assert trade_costs(COSTS, m, Tariff.FIJA, 2, d, +1, 10, 50.0).itf == 0.0  # fuera de la lista
    assert trade_costs(COSTS, m, Tariff.FIJA, 1, d, -1, 10, 50.0).itf == 0.0  # solo compras
    # La tarifa escalonada no existe en la bolsa española: se aplica la fija (mínimo 3 €).
    assert trade_costs(COSTS, m, Tariff.ESCALONADA, 1, d, +1, 10, 50.0).commission == 3.0


def test_case_07b_a_missing_aeat_list_is_not_an_exemption() -> None:
    """Auditoría 2026-12-04: sin la lista del ITF de un año, una compra de una acción española no
    se supone exenta (se abstiene); una no española sigue sin ITF."""
    from inversion.backtest.market import ItfListMissing

    days = weekdays(date(2024, 1, 2), date(2024, 1, 31))
    es = InstrumentInfo(1, "EUR", "accion", "MC", "ES0000000001")
    ie = InstrumentInfo(2, "EUR", "etf", "XETRA", "IE0000000002")
    m = Market(info={1: es, 2: ie}, bars={1: flat_bars(days, 50.0), 2: flat_bars(days, 50.0)},
               itf_lists={2023: frozenset({"ES0000000001"})})  # fmt: skip
    with pytest.raises(ItfListMissing, match="2024"):
        trade_costs(COSTS, m, Tariff.FIJA, 1, days[5], +1, 10, 50.0)
    assert trade_costs(COSTS, m, Tariff.FIJA, 2, days[5], +1, 10, 50.0).itf == 0.0


# --- 8. Compensación y arrastre -------------------------------------------------------------------


def test_case_08_offsets_and_carry_forward() -> None:
    book = TaxBook(TAX)
    book.gains[2023], book.income[2023] = -1000, 400
    y23 = book.settle(2023)
    # Pérdida patrimonial compensa hasta el 25 % de los rendimientos (100): base 300 → 57 €.
    assert (y23.base, y23.quota) == (pytest.approx(300), pytest.approx(57))
    assert book.carry_gains == [(2023, pytest.approx(-900))]
    book.gains[2024] = 500
    assert book.settle(2024).quota == 0  # el arrastre absorbe la ganancia; quedan −400
    book.income[2025] = 1000
    y25 = book.settle(2025)  # el arrastre compensa hasta el 25 % de los rendimientos: 250
    assert y25.base == pytest.approx(750) and y25.quota == pytest.approx(142.5)
    book.gains[2028] = 1000  # el saldo de 2023 caducó (4 años)
    assert book.settle(2028).quota == pytest.approx(190)


def test_case_08b_marginal_rate_with_other_income() -> None:
    book = TaxBook(TAX, other_income=5900)
    book.income[2023] = 300
    # 100 € al 19 % (hasta 6.000) y 200 € al 21 %.
    assert book.settle(2023).quota == pytest.approx(100 * 0.19 + 200 * 0.21)


# --- 9. Deslistado --------------------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "fraction"), [("etf", 1.0), ("accion", 0.7)])
def test_case_09_delisting_sells_at_last_close(kind: str, fraction: float) -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 4, 28))
    last = days[20]
    info = InstrumentInfo(1, "EUR", kind, "XETRA", "IE0000000001")
    m = Market(
        info={1: info, 2: etf(2)},
        bars={
            1: stepped([d for d in days if d <= last], {days[10]: 12.0}, 10.0),
            2: flat_bars(days, 5.0),  # el calendario sigue
        },
    )
    res = run(m, Scripted({days[0]: {1: 1.0}}), costs=False)
    exit_ = res.trades[-1]
    assert "deslistado" in exit_.reason and exit_.qty == 100
    assert (exit_.day - last).days > 30
    assert exit_.value_eur == pytest.approx(100 * 12.0 * fraction)
    assert exit_.realized_gain == pytest.approx(100 * 12.0 * fraction - 1000)  # tributa
    assert any("baja de 1" in w for w in res.warnings)


# --- 10. Tamaño mínimo de orden: acumulación ------------------------------------------------------


def test_case_10_contribution_below_minimum_accumulates() -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 3, 31))
    m = Market(info={1: etf(1)}, bars={1: flat_bars(days, 10.0)})
    res = run(
        m,
        FixedWeights({1: 1.0}),
        initial_capital=100.0,
        monthly_contribution=250.0,
        min_order_eur=200.0,
        order_policy=OrderPolicy.APORTACIONES,
        costs=False,
    )
    first = res.trades[0]
    assert first.day.month == 2  # en enero, 100 € < 200 €: no se compra
    assert first.qty == 35  # febrero: 100 + 250 = 350 → 35 títulos
    assert res.trades[1].qty == 25  # marzo: 250 → 25 títulos


# --- 11. Pago del IRPF con liquidez insuficiente --------------------------------------------------


def test_case_11_tax_reserved_at_execution_avoids_forced_sale() -> None:
    """Auditoría 2026-12-02: la compra que sigue a una venta con ganancia reserva su IRPF.

    Antes se reinvertía todo y en junio había que vender a la fuerza (o quedaba en negativo)."""
    days = weekdays(date(2023, 1, 2), date(2024, 7, 31))
    m = Market(
        info={1: etf(1), 2: etf(2)},
        bars={1: stepped(days, {days[20]: 20.0}, 10.0), 2: flat_bars(days, 10.0)},
    )
    res = run(m, Scripted({days[0]: {1: 1.0}, days[30]: {2: 1.0}}), costs=False)
    # 2023: gana 100 × (20 − 10) = 1000 → IRPF 190, pagado el 30-06-2024 con la reserva.
    assert res.tax_years[0].payable == pytest.approx(190)
    buy = next(t for t in res.trades if t.iid == 2)
    assert buy.qty == 181  # 2000 − 190 de reserva = 1810 €
    assert not [t for t in res.trades if "forzosa" in t.reason]
    assert min(r.cash for r in res.records) >= -1e-9
    assert res.records[-1].cash == pytest.approx(0.0)


def test_tax_on_gains_spread_over_many_positions_never_leaves_negative_cash() -> None:
    """Auditoría D (t3): ganancia de 4000 € repartida en 10 ETFs; antes 132 días en negativo."""
    days = weekdays(date(2023, 1, 2), date(2024, 12, 31))
    bars = {1: stepped(days, {days[20]: 50.0}, 10.0)}
    bars |= {i: flat_bars(days, 10.0) for i in range(2, 12)}
    m = Market(info={i: etf(i) for i in range(1, 12)}, bars=bars)
    sched = {days[0]: {1: 1.0}, days[30]: {i: 0.1 for i in range(2, 12)}}
    res = run(m, Scripted(sched), costs=False, max_orders_per_rebalance=10)
    assert res.tax_years[0].payable == pytest.approx(760)
    assert min(r.cash for r in res.records) >= -1e-9


def test_execution_keeps_min_liquidity_when_price_rises() -> None:
    """Auditoría D (t2): el precio sube un 20 % entre decisión y ejecución; antes quedaba un 4 %."""
    days = weekdays(date(2023, 1, 2), date(2023, 2, 28))
    m = Market(info={1: etf(1)}, bars={1: stepped(days, {days[1]: 12.0}, 10.0)})
    res = run(m, Scripted({days[0]: {1: 1.0}}), costs=False, min_liquidity=0.2, fractional=True)
    rec = next(r for r in res.records if r.day == res.trades[0].day)
    assert rec.cash >= 0.2 * rec.nav - 1.0  # 1 € de tolerancia por el redondeo a 1e-6 títulos


@pytest.mark.parametrize(("ratio", "after"), [(0.1, 100.0), (10.0, 1.0)])
def test_pending_order_rescaled_by_split_on_execution_day(ratio: float, after: float) -> None:
    """Auditoría D (t4): orden decidida en títulos antiguos y ejecutada el día ex del split."""
    days = weekdays(date(2023, 1, 2), date(2023, 3, 31))
    ex = days[21]
    m = Market(
        info={1: etf(1), 2: etf(2)},
        bars={1: stepped(days, {ex: after}, 10.0), 2: flat_bars(days, 10.0)},
        splits={1: {ex: ratio}},
    )
    sched = {days[0]: {1: 1.0}, days[20]: {1: 0.5, 2: 0.5}}
    res = run(m, Scripted(sched), costs=False, max_orders_per_rebalance=2, taxes=False)
    sale = next(t for t in res.trades if t.side < 0)
    assert sale.value_eur == pytest.approx(500)
    assert sale.qty == pytest.approx(50 * ratio)


def test_max_weight_trims_orders_instead_of_vetoing_forever() -> None:
    """Auditoría D (t5): con peso máximo 70 % y una orden por aportación, nunca se invertía."""
    days = weekdays(date(2023, 1, 2), date(2023, 12, 29))
    m = Market(
        info={1: etf(1), 2: etf(2)}, bars={1: flat_bars(days, 10.0), 2: flat_bars(days, 10.0)}
    )
    res = run(
        m, FixedWeights({1: 0.6, 2: 0.4}), order_policy=OrderPolicy.APORTACIONES,
        monthly_contribution=250.0, max_weight_per_instrument=0.7, initial_capital=100.0,
        costs=False,
    )  # fmt: skip
    assert len(res.trades) >= 10 and not res.vetoes


# --- 12. Veto del Risk Engine ---------------------------------------------------------------------


def test_case_12_risk_engine_vetoes() -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 1, 31))
    cfg = BacktestConfig(
        start=days[0], end=days[-1], min_liquidity=0.10, max_weight_per_instrument=0.5
    )
    prices = {1: 10.0, 2: 10.0}
    big = Order(1, +1, 95, days[0])  # 950 € dejaría 50 € de liquidez < 10 % de 1000
    ok = Order(2, +1, 40, days[0])
    approved, vetoed = risk_check(cfg, [big, ok], {}, prices, 1000.0, 1000.0)
    assert approved == [ok] and vetoed[0].order is big and vetoed[0].reason == "liquidez mínima"
    heavy = Order(2, +1, 60, days[0])  # 600 € = 60 % > 50 % por instrumento
    _, vetoed = risk_check(cfg, [heavy], {}, prices, 1000.0, 1000.0)
    assert vetoed[0].reason == "peso máximo por instrumento"


def test_engine_keeps_min_liquidity_and_never_sells_in_contribution_mode() -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 6, 30))
    m = Market(info={1: etf(1)}, bars={1: stepped(days, {days[60]: 30.0}, 10.0)})
    res = run(
        m,
        FixedWeights({1: 1.0}),
        min_liquidity=0.2,
        order_policy=OrderPolicy.APORTACIONES,
        monthly_contribution=250.0,
        costs=False,
    )
    assert all(t.side > 0 for t in res.trades)
    # Cada día con compra, la liquidez que queda cubre el 20 % del patrimonio de la víspera
    # (antes solo se comprobaba cash >= 0: auditoría 2026-12-02).
    trade_days = {t.day for t in res.trades}
    for prev, r in zip(res.records, res.records[1:], strict=False):
        if r.day in trade_days:
            assert r.cash >= 0.2 * prev.nav - 1e-6, r.day


# --- 13. Dividendos e intereses: reinvertir, dejar en liquidez o retirar (decisión del titular)


@pytest.mark.parametrize("policy", ["reinvertir", "liquidez", "retirar"])
def test_case_13_income_policy(policy: str) -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 2, 28))
    ex = days[10]
    m = Market(
        info={1: etf(1)},
        bars={1: flat_bars(days, 10.0)},
        distributions={1: {ex: (1.0, "EUR")}},  # 100 títulos × 1 € = 100 € (Irlanda: sin retención)
    )
    res = run(
        m,
        FixedWeights({1: 1.0}),
        order_policy=OrderPolicy.APORTACIONES,
        costs=False,
        distributions=policy,
    )
    feb_buys = [t for t in res.trades if t.day.month == 2]
    last = res.records[-1]
    if policy == "reinvertir":
        # Invertible en febrero: 100 € − 19 € reservados para el IRPF del año = 81 € → 8 títulos.
        assert [t.qty for t in feb_buys] == [8]
        assert last.nav == pytest.approx(1100) and last.cash == pytest.approx(20)
    elif policy == "liquidez":
        assert (
            feb_buys == []
            and last.cash == pytest.approx(100)
            and last.set_aside == pytest.approx(100)
        )
        assert last.nav == pytest.approx(1100)
    else:
        assert (
            feb_buys == []
            and last.cash == pytest.approx(0)
            and last.withdrawn == pytest.approx(100)
        )
        assert last.nav == pytest.approx(1000)
        assert (ex, pytest.approx(100.0)) in [(d, v) for d, v in res.flows if v > 0]
    # El IRPF es el mismo en las tres: 19 % de 100 €.
    assert res.latent_tax == pytest.approx(19)
    # La rentabilidad de la estrategia (TWR) no depende de qué se haga con el dividendo.
    on_ex = next(r for r in res.records if r.day == ex)
    assert on_ex.unit_value == pytest.approx(1.1)


# --- Regresiones de la revisión independiente (2026-12-02) ---------------------------------------


def test_contribution_does_not_dilute_twr() -> None:
    """Una aportación el día que el mercado sube un 10 % no debe participar de esa subida."""
    days = weekdays(date(2023, 1, 2), date(2023, 2, 28))
    feb1 = next(d for d in days if d.month == 2)
    m = Market(info={1: etf(1)}, bars={1: stepped(days, {feb1: 11.0}, 10.0)})
    res = run(
        m,
        FixedWeights({1: 1.0}),
        monthly_contribution=1000.0,
        order_policy=OrderPolicy.APORTACIONES,
        fractional=True,
        costs=False,
    )
    rec = next(r for r in res.records if r.day == feb1)
    assert rec.nav == pytest.approx(2100)  # 100 títulos × 11 + 1000 de liquidez nueva
    assert rec.unit_value == pytest.approx(1.10)  # la cartera subió un 10 %, no un 5 %
    assert res.vetoes == []  # las fracciones se redondean hacia abajo: sin vetos espurios


@pytest.mark.parametrize(
    ("isin", "withheld_rate", "credit_rate"),
    [("US0000000001", 0.15, 0.15), ("DE0000000001", 0.26375, 0.15), ("ES0000000001", 0.19, 0.0)],
)
def test_stock_dividend_withholding_and_treaty_limit(
    isin: str, withheld_rate: float, credit_rate: float
) -> None:
    days = weekdays(date(2023, 1, 2), date(2023, 2, 28))
    stock = InstrumentInfo(1, "EUR", "accion", "XETRA", isin)
    m = Market(
        info={1: stock},
        bars={1: flat_bars(days, 10.0)},
        distributions={1: {days[10]: (1.0, "EUR")}},
    )
    res = run(m, Scripted({days[0]: {1: 1.0}}), costs=False)
    gross = 100.0
    assert res.records[-1].cash == pytest.approx(gross * (1 - withheld_rate))
    # Cuota 19 % − deducción (extranjera: hasta el 15 % del convenio) − pago a cuenta (español).
    prepaid = gross * withheld_rate if isin.startswith("ES") else 0.0
    assert res.latent_tax == pytest.approx(gross * 0.19 - gross * credit_rate - prepaid)


def test_split_rescales_pending_loss() -> None:
    book = TaxBook(TAX)
    book.buy(1, date(2023, 1, 2), 10, 1000)
    rec = book.sell(1, date(2023, 5, 2), 10, 800)  # pérdida −200 pendiente de recompras
    book.apply_split(1, 2.0)  # 10 títulos vendidos equivalen ahora a 20
    book.buy(1, date(2023, 6, 1), 10, 400)  # recompra la mitad (10 de 20 títulos nuevos)
    assert rec.deferred == pytest.approx(-100)


def test_affordable_qty_always_terminates() -> None:
    """Regresión: con fracciones diminutas el redondeo repetía la cantidad (bucle infinito)."""
    from inversion.backtest.engine import affordable_qty

    def cost(q: float) -> float:
        return (
            q * 50.0 + 1e-7
        )  # coste fijo minúsculo: nunca cabe la cantidad pedida con la liquidez justa

    assert affordable_qty(0.000003, 0.00015, cost, fractional=True) == pytest.approx(0.000002)
    assert affordable_qty(0.000001, 0.00001, cost, fractional=True) == 0.0
    assert affordable_qty(10, 260.0, lambda q: q * 50.0 + 3, fractional=False) == 5
    assert affordable_qty(10.5, -1.0, cost, fractional=True) == 0.0  # liquidez negativa


# --- 14. Aportaciones con banda (plan de la Fase 1, revisión 4) -----------------------------------


def _band_case(price_after: float) -> BacktestResult:
    days = weekdays(date(2023, 1, 2), date(2023, 3, 31))
    m = Market(
        info={1: etf(1), 2: etf(2)},
        bars={1: stepped(days, {days[20]: price_after}, 10.0), 2: stepped(days, {}, 10.0)},
    )
    plan = {days[0]: {1: 0.5, 2: 0.5}, days[30]: {1: 0.5, 2: 0.5}}
    return run(
        m,
        Scripted(plan),
        order_policy=OrderPolicy.APORTACIONES_CON_BANDA,
        rebalance_band=0.075,
        max_orders_per_rebalance=2,
        fractional=True,
        costs=False,
    )


def test_case_14a_inside_band_never_sells() -> None:
    # 1 sube a 12: pesa 600 / 1100 = 54,5 %, 4,5 pp sobre el objetivo (< 7,5): no se vende.
    res = _band_case(12.0)
    assert all(t.side > 0 for t in res.trades)


def test_case_14b_outside_band_sells_back_to_target_and_buys_the_laggard() -> None:
    # 1 sube a 15: pesa 750 / 1250 = 60 %, 10 pp sobre el objetivo → vende 0,10 × 1250 = 125 €
    # (8,3333 títulos, ganancia 8,3333 × 5 = 41,67 €). Con lo obtenido compra 2, apartando antes el
    # IRPF de esa ganancia (19 % = 7,92 €) y con el margen del 0,1 % de `affordable_qty`:
    # (125 − 7,9167) × 0,999 / 10 = 11,6966 títulos.
    res = _band_case(15.0)
    sale = next(t for t in res.trades if t.side < 0)
    assert sale.iid == 1 and sale.qty == pytest.approx(125 / 15, abs=1e-5)
    assert sale.realized_gain == pytest.approx(125 / 15 * 5, abs=1e-3)
    rebuy = [t for t in res.trades if t.side > 0 and t.iid == 2 and t.day >= sale.day]
    tax = 0.19 * 125 / 15 * 5
    assert rebuy[-1].qty == pytest.approx((125 - tax) * 0.999 / 10, abs=1e-4)
    # Impuesto latente: el 19 % de toda la ganancia, vendida (41,67) y sin vender (41,67 × 5).
    assert res.latent_tax == pytest.approx(0.19 * (50 * 5), abs=1e-3)


@pytest.mark.parametrize(
    "policy", [OrderPolicy.APORTACIONES_CON_BANDA, OrderPolicy.APORTACIONES, OrderPolicy.COMPLETO]
)
def test_case_14c_every_policy_keeps_target_cash(policy: OrderPolicy) -> None:
    # Objetivo 75 % en un ETF y 25 % de liquidez: compra 750 €, no 1000.
    days = weekdays(date(2023, 1, 2), date(2023, 1, 31))
    m = Market(info={1: etf(1)}, bars={1: stepped(days, {}, 10.0)})
    res = run(
        m,
        Scripted({days[0]: {1: 0.75}}),
        order_policy=policy,
        rebalance_band=0.075,
        fractional=True,
        costs=False,
    )
    assert res.trades[0].qty == pytest.approx(75.0, abs=1e-5)
    assert res.records[-1].cash == pytest.approx(250.0, abs=1e-3)
