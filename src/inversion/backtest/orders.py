"""De pesos objetivo a órdenes, y Risk Engine básico con veto (docs/plan_hito_0_6.md §1-2).

Política "aportaciones" (por defecto con poco capital): nunca vende; compra con la liquidez
invertible el instrumento más por debajo de su peso, como máximo `max_orders_per_rebalance`
órdenes y cada una de al menos `min_order_eur`. Si ninguna llega al mínimo, se acumula liquidez.

Política "completo": vende lo que supera su peso en más de la banda y compra lo que falta.

Política "aportaciones con banda" (plan de la Fase 1, revisión 4): vende como "completo" lo que
supera su peso en más de la banda, hasta el objetivo, y compra como "aportaciones" (sin banda en las
compras), con la liquidez invertible más lo obtenido en la venta.

Bandas dentro de un grupo (`share_caps`, preregistro 2.7): un instrumento con peso máximo dentro de
su grupo (España dentro de la renta variable) solo se compra hasta ese máximo; si lo que cabe no
llega a la compra mínima, la compra va al siguiente más rezagado. Si lo supera en más de la banda,
se vende hasta su objetivo.

Máximos en las compras (`buy_caps_from`, preregistro 2.7b): desde ese patrimonio, ninguna compra
lleva su clase por encima de su límite exterior ni su grupo por encima del suyo; si lo que cabe no
llega a la compra mínima, la compra va a la siguiente más rezagada.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from inversion.backtest.config import BacktestConfig, OrderPolicy


@dataclass
class Order:
    iid: int
    side: int  # +1 compra, −1 venta
    qty: float
    decided: date
    reason: str = "rebalanceo"
    sessions_waited: int = 0


@dataclass(frozen=True)
class Veto:
    order: Order
    reason: str


def _units(amount: float, price: float, fractional: bool) -> float:
    if price <= 0:
        return 0.0
    q = amount / price
    # Siempre hacia abajo: redondear al alza podría costar más que la liquidez disponible.
    return math.floor(q * 1e6) / 1e6 if fractional else float(math.floor(q + 1e-9))


def _share(iid: int, members: tuple[int, ...], values: dict[int, float]) -> float:
    """Peso de `iid` dentro de su grupo (0 si el grupo está vacío)."""
    group = sum(values.get(m, 0.0) for m in members)
    return values.get(iid, 0.0) / group if group > 0 else 0.0


def make_orders(
    cfg: BacktestConfig,
    day: date,
    targets: dict[int, float],
    values: dict[int, float],  # valor actual en EUR por instrumento
    qty: dict[int, float],
    prices_eur: dict[int, float],  # precio de referencia por título en EUR (conocido al decidir)
    cash: float,
    nav: float,
    reserve: float,  # liquidez que no se invierte (impuestos pendientes)
    cost_buffer: float,  # holgura por orden para comisión y spread
    no_buy: frozenset[int] = frozenset(),  # Risk Engine (1.5b): instrumentos que no se compran
    force_sell: frozenset[
        int
    ] = frozenset(),  # se venden hasta su objetivo aunque no pasen la banda
) -> list[Order]:
    orders: list[Order] = []
    # La liquidez objetivo de la mezcla (1 − suma de pesos: el 25 % de la cartera permanente, o lo
    # que la tendencia pasa a liquidez) también se guarda. Sin esto, con una sola orden toda la
    # liquidez invertible iba a la clase más rezagada y anulaba ese objetivo (validación del hito
    # 1.2; corregido en todas las políticas el 2026-12-02, errata en el informe 0.8).
    keep_share = max(cfg.min_liquidity, 1.0 - sum(targets.values()))
    keep = keep_share * nav + reserve
    investable = cash - keep
    after = dict(values)  # valores tras las ventas de este reequilibrio
    if cfg.order_policy in (OrderPolicy.COMPLETO, OrderPolicy.APORTACIONES_CON_BANDA):
        weight = {
            i: (values.get(i, 0.0) / nav if nav > 0 else 0.0) for i in set(values) | set(targets)
        }
        # Grupos que pasan su límite: venden los miembros que están por encima de su objetivo.
        group_over: set[int] = set()
        slack = cfg.rebalance_band if cfg.cap_sell_band else 0.0  # preregistro 2.7c
        for members, cap in cfg.group_caps:
            if sum(weight.get(i, 0.0) for i in members) > cap + slack + 1e-12:
                group_over |= {i for i in members if weight.get(i, 0.0) > targets.get(i, 0.0)}
        share_over = {i for i, members, cap in cfg.share_caps
                      if _share(i, members, values) > cap + cfg.rebalance_band + 1e-12}  # fmt: skip
        for iid in sorted(set(values) | set(targets)):
            w = weight[iid]
            excess = w - targets.get(iid, 0.0)
            over = (
                excess > cfg.rebalance_band
                or w > cfg.caps.get(iid, 1.0) + slack + 1e-12
                or iid in group_over
                or iid in share_over
                or iid in force_sell
            )
            sell_eur = excess * nav
            if iid in share_over:  # hasta su objetivo DENTRO del grupo (10 % de la renta variable)
                members = next(m for i, m, _c in cfg.share_caps if i == iid)
                tg_group = sum(targets.get(m, 0.0) for m in members)
                ts = targets.get(iid, 0.0) / tg_group if tg_group > 0 else 0.0
                group = sum(values.get(m, 0.0) for m in members)
                sell_eur = max(sell_eur, (values.get(iid, 0.0) - ts * group) / (1 - ts))
                excess = max(excess, sell_eur / nav if nav > 0 else 0.0)
            if over and excess > 0 and iid in prices_eur:
                q = min(qty.get(iid, 0.0), _units(sell_eur, prices_eur[iid], cfg.fractional))
                if q > 0:
                    orders.append(Order(iid, -1, q, day))
                    investable += q * prices_eur[iid]
                    after[iid] = after.get(iid, 0.0) - q * prices_eur[iid]
    deficits = sorted(
        (
            (targets[i] * nav - values.get(i, 0.0), i)
            for i in targets
            if i in prices_eur and targets[i] > 0
        ),
        reverse=True,
    )
    buys = 0
    liq_bought = 0.0  # monetario comprado en este reequilibrio (cuenta como liquidez)
    for deficit, iid in deficits:
        if buys >= cfg.max_orders_per_rebalance or investable <= 0:
            break
        if cfg.order_policy is OrderPolicy.COMPLETO and deficit < cfg.rebalance_band * nav:
            continue
        if deficit <= 0 or iid in no_buy:
            continue
        # Con una sola orden por aportación se compra el más rezagado con toda la liquidez
        # invertible.
        amount = investable if cfg.max_orders_per_rebalance == 1 else min(deficit, investable)
        # Tope del peso máximo: recortar la orden en vez de dejar que el Risk Engine la vete entera.
        amount = min(amount, cfg.max_weight_per_instrument * nav - values.get(iid, 0.0))
        # Banda dentro del grupo (España en la renta variable): solo hasta su máximo.
        for i, members, cap in cfg.share_caps:
            if i == iid:  # con los valores tras las ventas del mismo reequilibrio
                group = sum(after.get(m, 0.0) for m in members)
                amount = min(amount, (cap * group - after.get(iid, 0.0)) / (1 - cap) + cost_buffer)
        # Máximo de la clase y de su grupo (preregistro 2.7b), con los valores tras las ventas.
        if cfg.buy_caps_from is not None and nav >= cfg.buy_caps_from:
            if iid in cfg.caps:
                amount = min(amount, cfg.caps[iid] * nav - after.get(iid, 0.0) + cost_buffer)
            for members, cap in cfg.group_caps:
                if iid in members:
                    used = sum(after.get(m, 0.0) for m in members)
                    amount = min(amount, cap * nav - used + cost_buffer)
        # Liquidez mínima siempre (O4): lo que no es liquidez deja caja + monetario ≥ el suelo.
        if cfg.liquidity_floor > 0 and iid not in cfg.liquidity_ids:
            liq = sum(after.get(i, 0.0) for i in cfg.liquidity_ids) + liq_bought
            amount = min(amount, investable + keep_share * nav + liq - cfg.liquidity_floor * nav)
        amount -= cost_buffer
        if amount < cfg.min_order_eur or amount <= 0:
            continue
        q = _units(amount, prices_eur[iid], cfg.fractional)
        if q <= 0:
            continue
        if iid in cfg.liquidity_ids:
            liq_bought += q * prices_eur[iid]
        orders.append(Order(iid, +1, q, day))
        investable -= q * prices_eur[iid] + cost_buffer
        buys += 1
    return orders


def risk_check(
    cfg: BacktestConfig,
    orders: list[Order],
    values: dict[int, float],
    prices_eur: dict[int, float],
    cash: float,
    nav: float,
) -> tuple[list[Order], list[Veto]]:
    """Veto por liquidez mínima tras las compras y peso máximo por instrumento."""
    approved: list[Order] = []
    vetoes: list[Veto] = []
    cash_after = cash + sum(o.qty * prices_eur[o.iid] for o in orders if o.side < 0)
    sold = {o.iid: o.qty * prices_eur[o.iid] for o in orders if o.side < 0}
    liq = sum(values.get(i, 0.0) - sold.get(i, 0.0) for i in cfg.liquidity_ids)
    for o in orders:
        if o.side < 0:
            approved.append(o)
            continue
        cost = o.qty * prices_eur[o.iid]
        weight = (values.get(o.iid, 0.0) + cost) / nav if nav > 0 else 1.0
        floor_hit = (cfg.liquidity_floor > 0 and o.iid not in cfg.liquidity_ids
                     and cash_after - cost + liq < cfg.liquidity_floor * nav - 1e-9)  # fmt: skip
        if cash_after - cost < cfg.min_liquidity * nav - 1e-9:
            vetoes.append(Veto(o, "liquidez mínima"))
        elif floor_hit:
            vetoes.append(Veto(o, "liquidez mínima (caja + monetario)"))
        elif weight > cfg.max_weight_per_instrument + 1e-9:
            vetoes.append(Veto(o, "peso máximo por instrumento"))
        else:
            approved.append(o)
            cash_after -= cost
            if o.iid in cfg.liquidity_ids:
                liq += cost
    return approved, vetoes
