"""Costes de una operación (plan_hito_0_6.md §2): comisión, spread, slippage, divisa e ITF."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from inversion.backtest.config import CostConfig, Tariff
from inversion.backtest.market import Market


@dataclass(frozen=True)
class TradeCosts:
    commission: float  # EUR
    spread_slippage: float  # EUR (ya incluido en el precio de ejecución)
    fx: float  # EUR
    itf: float  # EUR
    fill_price: float  # divisa local, con medio spread y slippage

    @property
    def explicit(self) -> float:
        """Costes que se pagan aparte del precio."""
        return self.commission + self.fx + self.itf

    @property
    def total(self) -> float:
        return self.explicit + self.spread_slippage


def spread_bp(costs: CostConfig, market: Market, iid: int, day: date) -> float:
    """Spread completo estimado en pb: suelo por tramo de negociado × multiplicador de volatilidad.

    Solo usa sesiones anteriores a `day`. Sin historia suficiente, el tramo más caro y sin
    multiplicador.
    """
    info = market.info[iid]
    traded = market.traded_value_median(iid, day)
    tiers = costs.spread_bp_por_tramo
    if traded is None:
        base = tiers[-1].bp
    else:
        traded_eur = market.to_eur(traded, info.currency, day)
        base = next(t.bp for t in tiers if traded_eur >= t.min_negociado_eur)
    ratio = market.vol_ratio(iid, day)
    band = costs.spread_mult_volatilidad
    mult = 1.0 if ratio is None else min(max(ratio, band.min), band.max)
    return base * mult


def commission(costs: CostConfig, tariff: Tariff, exchange: str, value_eur: float) -> float:
    spec = costs.tarifas[tariff.value]
    if tariff is Tariff.ESCALONADA and exchange in spec.sin_escalonada:
        spec = costs.tarifas[Tariff.FIJA.value]
    return max(spec.min_eur, spec.rate * value_eur)


def trade_costs(
    costs: CostConfig,
    market: Market,
    tariff: Tariff,
    iid: int,
    day: date,
    side: int,  # +1 compra, −1 venta
    qty: float,
    ref_price: float,  # precio de mercado (cierre o apertura), divisa local
    multiplier: float = 1.0,
) -> TradeCosts:
    info = market.info[iid]
    half = spread_bp(costs, market, iid, day) / 2 + costs.slippage_bp
    fill = ref_price * (1 + side * half * multiplier / 10_000)
    value_local = qty * fill
    value_eur = market.to_eur(value_local, info.currency, day)
    spread_eur = market.to_eur(qty * abs(fill - ref_price), info.currency, day)
    comm = commission(costs, tariff, info.exchange, value_eur) * multiplier
    fx_cost = 0.0
    if info.currency != "EUR":
        fx_cost = (
            max(costs.cambio_divisa.min_eur, costs.cambio_divisa.rate * value_eur) * multiplier
        )
    itf = 0.0
    if side > 0 and day >= costs.itf.desde and market.itf_applies(iid, day):
        itf = costs.itf.rate * market.to_eur(
            qty * ref_price, info.currency, day
        )  # impuesto: sin multiplicador
    return TradeCosts(
        commission=comm, spread_slippage=spread_eur, fx=fx_cost, itf=itf, fill_price=fill
    )


ZERO_COSTS = TradeCosts(0.0, 0.0, 0.0, 0.0, 0.0)
