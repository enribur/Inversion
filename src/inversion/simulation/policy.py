"""Política del titular mes a mes, vectorizada sobre trayectorias (docs/plan_hito_1_2.md §3).

Cada mes, en este orden (como el motor diario: aportación y decisión al inicio del mes, ejecución
y rentabilidad del mes después):
1. Junio: se paga el IRPF del año anterior. Si falta liquidez, se vende de la clase más grande.
2. Aportación (`initial` el primer mes, `monthly` los demás).
3. Venta por banda: la clase que supera su objetivo en más de `band`, o su límite exterior (propio o
   de su grupo), se vende hasta el objetivo.
4. Una compra: toda la liquidez invertible a la clase más por debajo de su objetivo. Invertible =
   liquidez − máx(liquidez mínima, objetivo de liquidez) × patrimonio − IRPF reservado.
5. Rentabilidad del mes; distribuciones (España) a la liquidez; intereses de la liquidez (IBKR).

IRPF por lotes FIFO, como exige la ley y aplica el motor: cada mes hay a lo sumo una compra por
trayectoria, así que los lotes son una matriz (trayectoria, mes, clase) y vender los más antiguos
es una suma acumulada. (La revisión 2 del plan proponía coste medio; la validación frente al motor
mostró que con precios al alza infravalora el IRPF: 844 € frente a 2.090 € en la cartera
permanente.) Base del ahorro anual = máx(ganancias realizadas netas, 0) +
máx(distribuciones + intereses, 0): sin compensación entre las dos (la ley la limita al 25 %), sin
arrastre de pérdidas y sin regla de los dos meses. Declarado: algo más pesimista.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class CashRule:
    """Intereses de IBKR (`config/costes.yaml`): máx(€STR − diferencial, 0) sobre la liquidez que
    pasa del umbral, prorrateado si el patrimonio es menor que `full_nav`."""

    threshold: float = 10_000.0
    full_nav: float = 100_000.0
    spread: float = 0.005


@dataclass(frozen=True)
class PolicySpec:
    targets: Array  # (K,) pesos objetivo de las clases con riesgo; liquidez = 1 − suma
    band: float = 0.075
    caps: Array | None = None  # (K,) límite exterior de cada clase; None = sin límite
    # Límites exteriores de grupos (p. ej. renta variable = global + España ≤ 50 %): si el grupo los
    # supera, cada miembro por encima de su objetivo se vende hasta él.
    group_caps: tuple[tuple[tuple[int, ...], float], ...] = ()
    # Banda de una clase DENTRO de su grupo (España en la renta variable, preregistro 2.7): (clase,
    # miembros del grupo, peso máximo en el grupo). Como `share_caps` del motor.
    share_caps: tuple[tuple[int, tuple[int, ...], float], ...] = ()
    # Preregistro 2.7b: desde este patrimonio, las compras no pasan `caps` ni `group_caps`.
    buy_caps_from: float | None = None
    cap_sell_band: bool = False  # preregistro 2.7c: venta por límite por encima de máximo + banda
    min_liquidity: float = 0.05
    initial: float = 100.0
    monthly: float = 250.0
    commission_rate: float = 0.0005
    commission_min: float = 3.0
    half_spread_bp: Array | None = None  # (K,) medio spread + slippage en pb
    distribution_yield: Array | None = None  # (K,) distribución anual (tributa cada año)
    taxes: bool = True
    scale: tuple[tuple[float | None, float], ...] = ((6000.0, 0.19), (50000.0, 0.21), (None, 0.23))
    cash_rule: CashRule = field(default_factory=CashRule)
    # Umbral de compra (hito 1.4), como `min_order_eur` del motor: si lo invertible no llega, no se
    # compra y la liquidez se acumula. Las ventas por banda o por límite se revisan cada mes igual.
    min_order: float = 0.0
    commission_fee: float = 0.0  # tasa fija por orden, como `fee_eur` de la tarifa del motor
    # Clases con otra tarifa (índice, porcentaje, mínimo, tasa fija), como `sin_escalonada` del
    # motor: con la escalonada, España (Madrid) paga la fija.
    class_commission: tuple[tuple[int, float, float, float], ...] = ()
    risk_overlay: SimLadder | None = None  # regla de supervivencia del 1.5b


@dataclass(frozen=True)
class SimLadder:
    """Regla de supervivencia del 1.5b (revisión 4) en el simulador mensual. A principio de cada
    mes, con la caída desde el máximo (diario si hay recorridos), se busca el escalón más arriesgado
    cuya peor caída histórica S cabe en el colchón y se avanza hacia él sin pasar de `max_change`
    por clase. Lo que baja de objetivo se vende hasta él."""

    steps: tuple[tuple[float, ...], ...]  # (L, K) pesos de cada escalón; el 0 = la política
    s: tuple[float, ...]  # (L,) peor caída histórica de cada escalón
    max_dd: float = 0.25
    max_change: float = 0.10


@dataclass(frozen=True)
class SimResult:
    nav: Array  # (P, M+1) patrimonio a fin de cada mes; columna 0 = antes de empezar
    twr: Array  # (P, M) rentabilidad mensual sin el efecto de las aportaciones
    contributed: Array  # (P, M+1)
    taxes_paid: Array  # (P,)
    costs: Array  # (P,)
    final_net: Array  # (P,) patrimonio tras vender todo y pagar el IRPF pendiente y latente
    negative_cash_months: Array  # (P,) meses con liquidez negativa tras pagar el IRPF
    # (P,) caída máxima del TWR con los recorridos diarios de cada mes (plan 1.3 §3); None sin ellos
    daily_dd: Array | None = None
    reduced_months: Array | None = None  # (P,) meses por debajo del escalón 0 (regla del 1.5b)
    max_step: Array | None = None  # (P,) escalón más bajo alcanzado


def tax_on(base: Array, scale: tuple[tuple[float | None, float], ...]) -> Array:
    """Escala progresiva del ahorro, vectorizada. Bases negativas: 0 (sin arrastre)."""
    b = np.maximum(base, 0.0)
    tax = np.zeros_like(b)
    lower = 0.0
    for upper, rate in scale:
        top = b if upper is None else np.minimum(b, upper)
        tax += np.maximum(top - lower, 0.0) * rate
        if upper is None:
            break
        lower = upper
    return tax


def base(gain: Array, income: Array) -> Array:
    """Base del ahorro sin compensación entre ganancias y rendimientos (simplificación prudente)."""
    out: Array = np.maximum(gain, 0.0) + np.maximum(income, 0.0)
    return out


def simulate(
    returns: Array,  # (P, M, K) rentabilidades mensuales de las clases con riesgo
    spec: PolicySpec,
    cash_rate: Array | float,  # tipo anual de la liquidez (€STR): escalar, (M,) o (P, M)
    start_month: int = 1,  # mes natural del primer mes simulado (para el pago de junio)
    initial_values: Array | None = None,  # (K,) estado inicial (escenarios de crisis)
    initial_cash: float = 0.0,
    shapes: tuple[Array, Array, NDArray[np.intp]] | None = None,
) -> SimResult:
    """`shapes` = (dev (T, D, K), frac (T, D, K), filas (P, M)): forma diaria de cada mes histórico
    y qué mes histórico usa cada trayectoria en cada mes (ver `simulation.daily`). Dentro del mes
    no se opera: la cartera es de comprar y mantener y su valor diario es exacto."""
    p, m, k = returns.shape
    tg = np.asarray(spec.targets, dtype=float)
    cash_target = 1.0 - tg.sum()
    if cash_target < -1e-9:
        raise ValueError("los pesos objetivo suman más de 1")
    keep_share = max(spec.min_liquidity, cash_target)
    caps = np.ones(k) if spec.caps is None else np.asarray(spec.caps, dtype=float)
    hs = np.zeros(k) if spec.half_spread_bp is None else np.asarray(spec.half_spread_bp) / 1e4
    dy = np.zeros(k) if spec.distribution_yield is None else np.asarray(spec.distribution_yield)
    cr = np.asarray(cash_rate, dtype=float)
    rate = np.broadcast_to(cr[None, :] if cr.ndim == 1 else cr, (p, m))

    # Lotes: unidades y coste por unidad, con precio índice 1 al empezar. Lote 0 = estado inicial.
    price = np.ones((p, k))
    units = np.zeros((p, m + 1, k))
    unit_cost = np.zeros((p, m + 1, k))
    if initial_values is not None:
        units[:, 0, :] = np.asarray(initial_values, dtype=float)
        unit_cost[:, 0, :] = 1.0

    def values() -> Array:
        out: Array = units.sum(1) * price
        return out

    v = values()
    cash = np.full(p, float(initial_cash))
    year_gain = np.zeros(p)  # ganancias realizadas del año en curso
    year_income = np.zeros(p)  # distribuciones e intereses del año en curso
    due = np.zeros(p)  # IRPF del año anterior, se paga en junio
    taxes_paid = np.zeros(p)
    costs = np.zeros(p)
    negative = np.zeros(p)
    nav = np.zeros((p, m + 1))
    nav[:, 0] = v.sum(1) + cash
    twr = np.zeros((p, m))
    contributed = np.zeros((p, m + 1))
    rows = np.arange(p)
    level = np.ones(p)  # índice TWR a fin del mes anterior
    peak = np.ones(p)
    daily_dd = np.zeros(p)
    ov = spec.risk_overlay
    tg2 = np.broadcast_to(tg, (p, k)).copy()
    step = np.zeros(p, dtype=int)
    reduced_months = np.zeros(p)
    max_step = np.zeros(p, dtype=int)
    if ov:
        lad = np.asarray(ov.steps, dtype=float)
        s_tab = np.asarray(ov.s, dtype=float)
        if lad.shape != (len(ov.s), k) or not np.allclose(lad[0], tg):
            raise ValueError("la escalera no encaja con la política (escalón 0 = objetivos)")
        from inversion.risk.survival import check_ladder

        check_ladder(list(lad), ov.max_change)

    c_rate, c_min, c_fee = (np.full(k, x) for x in (spec.commission_rate, spec.commission_min,
                                                       spec.commission_fee))  # fmt: skip
    for j, rate_j, min_j, fee_j in spec.class_commission:
        c_rate[j], c_min[j], c_fee[j] = rate_j, min_j, fee_j

    def commission(amount: Array, j: int | NDArray[np.intp]) -> Array:
        return np.where(amount > 0, np.maximum(c_min[j], c_rate[j] * amount) + c_fee[j], 0.0)

    def sell_class(j: int, amount: Array) -> None:
        """Vende `amount` (EUR de valor; 0 = nada) de la clase j, lotes más antiguos primero."""
        nonlocal cash, year_gain, costs, v
        held = v[:, j]
        amount = np.clip(amount, 0.0, held)
        q = amount / price[:, j]
        lots = units[:, :, j]
        cum = np.cumsum(lots, axis=1)
        left = np.maximum(cum - q[:, None], 0.0)
        new = np.diff(left, axis=1, prepend=0.0)
        cost_sold = ((lots - new) * unit_cost[:, :, j]).sum(1)
        units[:, :, j] = new
        spread = amount * hs[j]
        comm = commission(amount, j)
        proceeds = amount - spread - comm
        year_gain += np.where(amount > 0, proceeds - cost_sold, 0.0)
        cash += proceeds
        costs += spread + comm
        v = values()

    def sell(idx: NDArray[np.intp], amount: Array) -> None:
        for j in np.unique(idx):
            sell_class(int(j), np.where(idx == j, amount, 0.0))

    month = start_month
    for t in range(m):
        # 1. IRPF del año anterior en junio.
        if spec.taxes and month == 6:
            cash -= due
            taxes_paid += due
            due = np.zeros(p)
            short = cash < 0
            if short.any():
                negative += short
                biggest = np.argmax(v, axis=1)
                fee = np.maximum(c_min[biggest], c_rate[biggest] * -cash) + c_fee[biggest]
                need = np.where(short, -cash / (1 - hs[biggest]) + fee, 0.0)
                sell(biggest, need)
        # 2. Aportación.
        flow = spec.initial if t == 0 else spec.monthly
        cash += flow
        contributed[:, t + 1] = contributed[:, t] + flow
        # Base del TWR: patrimonio del mes anterior + aportación. El IRPF pagado en junio cuenta
        # como pérdida, no como salida de dinero, igual que en el motor diario.
        start_nav = nav[:, t] + flow
        # 2 bis. Regla de supervivencia (1.5b): escalón con la caída a fin del mes anterior.
        forced = np.zeros((p, k), dtype=bool)
        if ov:
            from inversion.risk.survival import cushion

            c_now = cushion(1.0 - level / peak, ov.max_dd)
            fits = s_tab[None, :] <= np.asarray(c_now)[:, None] + 1e-12
            req = np.where(fits.any(axis=1), fits.argmax(axis=1), len(s_tab) - 1)
            used = np.zeros((p, k))
            before = step.copy()
            for _ in range(len(s_tab)):
                go = step != req
                if not go.any():
                    break
                nxt = np.where(req > step, step + 1, step - 1)
                delta = np.abs(lad[nxt] - lad[step])
                ok = go & (used + delta <= ov.max_change + 1e-12).all(axis=1)
                if not ok.any():
                    break
                used = np.where(ok[:, None], used + delta, used)
                step = np.where(ok, nxt, step)
            new_tg = lad[step]
            forced = new_tg < lad[before] - 1e-12
            tg2 = new_tg.copy()
            reduced_months += step > 0
            max_step = np.maximum(max_step, step)
        # 3. Venta por banda o por límite exterior (y la del oro forzada por la regla de caída).
        total = v.sum(1) + cash
        w = np.divide(v, total[:, None], out=np.zeros_like(v), where=total[:, None] > 0)
        slack = spec.band if spec.cap_sell_band else 0.0
        over = (w > tg2 + spec.band + 1e-12) | (w > caps + slack + 1e-12)
        over |= forced
        for members, cap in spec.group_caps:
            idx = list(members)
            breach = w[:, idx].sum(1) > cap + slack + 1e-12
            over[:, idx] |= breach[:, None] & (w[:, idx] > tg2[:, idx])
        share_sell = np.zeros_like(v)
        for j_s, members, cap in spec.share_caps:
            grp = v[:, list(members)].sum(1)
            share = np.divide(v[:, j_s], grp, out=np.zeros_like(grp), where=grp > 0)
            hit_s = share > cap + spec.band + 1e-12
            over[:, j_s] |= hit_s
            # Hasta su objetivo DENTRO del grupo (como el motor).
            tgg = tg2[:, list(members)].sum(1)
            ts = np.divide(tg2[:, j_s], tgg, out=np.zeros_like(tgg), where=tgg > 0)
            share_sell[:, j_s] = np.where(hit_s, np.maximum(v[:, j_s] - ts * grp, 0.0) / (1 - ts),
                                          0.0)  # fmt: skip
        for j in range(k):
            if over[:, j].any():
                amount = np.where(over[:, j], np.maximum(w[:, j] - tg2[:, j], 0.0) * total, 0.0)
                amount = np.maximum(amount, share_sell[:, j])
                sell_class(j, amount)
        # 4. Una compra a la clase más rezagada.
        total = v.sum(1) + cash
        reserve = due + (tax_on(base(year_gain, year_income), spec.scale) if spec.taxes else 0.0)
        investable = cash - keep_share * total - reserve
        deficit = tg2 * total[:, None] - v
        deficit[tg2 <= 0] = -np.inf
        # Lo que cabe en cada clase: banda dentro del grupo (España en la renta variable, 2.7) y,
        # desde `buy_caps_from`, el máximo de la clase y de su grupo (2.7b). Si lo que cabe no llega
        # a la compra mínima, la compra va a la siguiente más rezagada (como el motor).
        room = np.full((p, k), np.inf)
        for j_s, members, cap in spec.share_caps:
            grp = v[:, list(members)].sum(1)
            room[:, j_s] = np.minimum(
                room[:, j_s], np.maximum((cap * grp - v[:, j_s]) / (1 - cap), 0.0)
            )
        if spec.buy_caps_from is not None:
            on = (total >= spec.buy_caps_from)[:, None]
            room = np.where(on, np.minimum(room, np.maximum(caps * total[:, None] - v, 0.0)), room)
            for members, cap in spec.group_caps:
                idx = list(members)
                free = np.maximum(cap * total - v[:, idx].sum(1), 0.0)[:, None]
                room[:, idx] = np.where(on, np.minimum(room[:, idx], free), room[:, idx])
        d2 = deficit.copy()
        for _ in range(k):
            jb = np.argmax(d2, axis=1)
            ok = (investable > 0) & (d2[rows, jb] > 0)
            amount = np.where(ok, investable - commission(investable, jb), 0.0)
            hit = ok & (np.minimum(amount, room[rows, jb]) < max(spec.min_order, 1e-9))
            if not hit.any():
                break
            d2[rows[hit], jb[hit]] = -np.inf
        amount = np.minimum(amount, room[rows, jb])
        amount = np.where(amount >= spec.min_order, amount, 0.0)
        amount = np.maximum(amount, 0.0)
        comm = commission(amount, jb)
        spread = amount * hs[jb]
        bought = (amount - spread) / price[rows, jb]
        units[rows, t + 1, jb] += bought
        unit_cost[rows, t + 1, jb] = np.divide(
            amount + comm, bought, out=np.zeros_like(bought), where=bought > 0
        )
        cash -= amount + comm
        costs += spread + comm
        v = values()
        # 5. Rentabilidad, distribuciones e intereses.
        nav_before = v.sum(1) + cash
        if shapes is not None:
            dev_all, frac_all, which = shapes
            hist = which[:, t]
            logrel = frac_all[hist] * np.log1p(returns[:, t, :])[:, None, :] + dev_all[hist]
            value = np.einsum("pk,pdk->pd", v, np.exp(logrel)) + cash[:, None]
            base_nav = nav[:, t] + flow
            ratio = np.divide(value, base_nav[:, None], out=np.ones_like(value),
                              where=base_nav[:, None] > 0)  # fmt: skip
            days = level[:, None] * ratio
            running = np.maximum(peak[:, None], np.maximum.accumulate(days, axis=1))
            daily_dd = np.minimum(daily_dd, (days / running - 1.0).min(axis=1))
            peak = running[:, -1]
        price *= 1.0 + returns[:, t, :]
        v = values()
        dist = v * dy / 12.0
        price *= 1.0 - dy / 12.0  # la distribución sale del valor (el precio cae ex-cupón)
        v = values()
        income = dist.sum(1)
        cash += income
        r_cash = np.maximum(rate[:, t] - spec.cash_rule.spread, 0.0)
        share = np.minimum(1.0, np.maximum(nav_before, 0.0) / spec.cash_rule.full_nav)
        interest = r_cash * np.maximum(cash - spec.cash_rule.threshold, 0.0) * share / 12.0
        cash += interest
        income += interest
        year_income += income
        nav[:, t + 1] = v.sum(1) + cash
        twr[:, t] = np.divide(nav[:, t + 1], start_nav, out=np.ones(p), where=start_nav > 0) - 1.0
        level = level * (1.0 + twr[:, t])
        peak = np.maximum(peak, level)
        daily_dd = np.minimum(daily_dd, level / peak - 1.0)
        # Cierre del año: la base se convierte en IRPF a pagar en junio.
        if month == 12:
            if spec.taxes:
                due = due + tax_on(base(year_gain, year_income), spec.scale)
            year_gain = np.zeros(p)
            year_income = np.zeros(p)
        month = month % 12 + 1

    basis = (units * unit_cost).sum(axis=(1, 2))
    unrealized = year_gain + v.sum(1) - basis
    latent = tax_on(base(unrealized, year_income), spec.scale) if spec.taxes else np.zeros(p)
    final_net = nav[:, -1] - due - latent
    return SimResult(
        nav, twr, contributed, taxes_paid, costs, final_net, negative,
        daily_dd if shapes is not None else None,
        reduced_months if ov else None, max_step if ov else None,
    )  # fmt: skip


def max_drawdown(twr: Array) -> Array:
    """Caída máxima del índice de rentabilidad (TWR) de cada trayectoria, desde el inicio."""
    idx = np.cumprod(1.0 + twr, axis=1)
    idx = np.concatenate([np.ones((twr.shape[0], 1)), idx], axis=1)
    peak = np.maximum.accumulate(idx, axis=1)
    return (idx / peak - 1.0).min(axis=1)
