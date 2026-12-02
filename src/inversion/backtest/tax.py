"""IRPF del ahorro para el backtester (docs/plan_hito_0_6.md §2, config/tax.yaml).

- Lotes FIFO por instrumento (valores homogéneos). Coste de adquisición y de transmisión incluidos
  (art. 35).
- Regla de los dos meses (art. 33.5.f): una pérdida no se computa si se compraron valores homogéneos
  en los dos
  meses anteriores o posteriores a la venta; se integra cuando se venden esos valores. Se reparte en
  proporción a
  los títulos recomprados (si se recompra la mitad, se difiere la mitad).
- Liquidación anual: ganancias y rendimientos por separado, compensación cruzada (25 % desde 2018),
  arrastre de
  saldos negativos 4 años; cuota marginal sobre los otros ingresos del ahorro del titular; pagos a
  cuenta (retención
  española) y deducción por doble imposición internacional, con límite.

Simplificaciones declaradas: valores homogéneos = mismo instrumento (no se agrupan cotizaciones del
mismo ISIN en
varias bolsas); el arrastre aplica primero los saldos más antiguos.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from inversion.backtest.config import TaxConfig, tax_on


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    days = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, days))


@dataclass
class Lot:
    qty: float
    cost_eur: float  # coste total del lote, con gastos de compra
    bought: date
    deferred_loss: float = 0.0  # pérdida diferida por la regla de los dos meses (≤ 0)

    def take(self, qty: float) -> Lot:
        """Separa `qty` títulos del lote (proporcional) y los devuelve."""
        f = qty / self.qty
        part = Lot(qty, self.cost_eur * f, self.bought, self.deferred_loss * f)
        self.qty -= qty
        self.cost_eur -= part.cost_eur
        self.deferred_loss -= part.deferred_loss
        return part


@dataclass
class PendingLoss:
    """Pérdida de una venta todavía expuesta a recompras posteriores (dos meses)."""

    iid: int
    sold: date
    year: int
    qty_left: float  # títulos vendidos aún no "cubiertos" por recompras
    loss_per_share: float  # < 0


@dataclass
class Realized:
    day: date
    iid: int
    qty: float
    proceeds: float
    cost: float
    gain: float  # computable en el año (tras diferir)
    deferred: float  # parte diferida por recompra (≤ 0, no computa ahora)


@dataclass
class YearTax:
    year: int
    gains: float
    income: float
    base: float
    quota: float
    prepaid: float
    foreign_credit: float
    payable: float
    assumed_rules: bool


@dataclass
class TaxBook:
    cfg: TaxConfig
    other_income: float = 0.0
    lots: dict[int, list[Lot]] = field(default_factory=lambda: defaultdict(list))
    gains: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    income: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    prepaid: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    foreign_tax: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    foreign_income: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    pending: list[PendingLoss] = field(default_factory=list)
    carry_gains: list[tuple[int, float]] = field(default_factory=list)  # (año de origen, saldo < 0)
    carry_income: list[tuple[int, float]] = field(default_factory=list)
    realized: list[Realized] = field(default_factory=list)
    settled: list[YearTax] = field(default_factory=list)

    # --- Posiciones ------------------------------------------------------------------------------

    def qty(self, iid: int) -> float:
        return sum(lot.qty for lot in self.lots.get(iid, []))

    def cost_basis(self, iid: int) -> float:
        return sum(lot.cost_eur for lot in self.lots.get(iid, []))

    def buy(self, iid: int, day: date, qty: float, cost_eur: float) -> None:
        lot = Lot(qty, cost_eur, day)
        # Recompra dentro de los dos meses posteriores a una venta con pérdida: se difiere esa
        # pérdida.
        window = self.cfg.regla_recompra_meses
        remaining = qty
        for p in self.pending:
            if p.iid != iid or p.qty_left <= 0 or remaining <= 0:
                continue
            # El mismo día cuenta: el motor ejecuta las ventas antes que las compras de una sesión.
            if not (p.sold <= day <= add_months(p.sold, window)):
                continue
            covered = min(p.qty_left, remaining)
            amount = covered * p.loss_per_share
            self.gains[p.year] -= amount  # deja de computar en el año de la venta
            lot.deferred_loss += amount
            p.qty_left -= covered
            remaining -= covered
            for r in reversed(self.realized):
                if r.iid == iid and r.day == p.sold:
                    r.gain -= amount
                    r.deferred += amount
                    break
        self.lots[iid].append(lot)

    def apply_split(self, iid: int, ratio: float) -> None:
        for lot in self.lots.get(iid, []):
            lot.qty *= ratio
        for p in self.pending:  # las pérdidas pendientes se expresan en títulos nuevos
            if p.iid == iid:
                p.qty_left *= ratio
                p.loss_per_share /= ratio

    def sell(self, iid: int, day: date, qty: float, proceeds_eur: float) -> Realized:
        """Venta FIFO; `proceeds_eur` neto de gastos de venta."""
        lots = self.lots[iid]
        held = sum(lot.qty for lot in lots)
        if qty > held + 1e-9:
            raise ValueError(f"venta de {qty} títulos de {iid} con {held} en cartera")
        taken: list[Lot] = []
        left = qty
        while left > 1e-12:
            first = lots[0]
            if first.qty <= left + 1e-12:
                taken.append(lots.pop(0))
                left -= taken[-1].qty
            else:
                taken.append(first.take(left))
                left = 0.0
        cost = sum(lot.cost_eur for lot in taken)
        released = sum(lot.deferred_loss for lot in taken)  # pérdidas diferidas que ahora computan
        gain = proceeds_eur - cost
        deferred = 0.0
        if gain < 0:
            # Recompras en los dos meses ANTERIORES que siguen en cartera.
            since = add_months(day, -self.cfg.regla_recompra_meses)
            recent = sum(lot.qty for lot in lots if since <= lot.bought < day)
            covered = min(recent, qty)
            if covered > 0:
                per_share = gain / qty
                deferred = per_share * covered
                to_assign = covered
                for lot in reversed(lots):  # los más recientes primero
                    if to_assign <= 0:
                        break
                    if since <= lot.bought < day:
                        n = min(lot.qty, to_assign)
                        lot.deferred_loss += per_share * n
                        to_assign -= n
            uncovered = qty - covered
            if uncovered > 0:
                self.pending.append(PendingLoss(iid, day, day.year, uncovered, gain / qty))
        computable = gain - deferred + released
        self.gains[day.year] += computable
        rec = Realized(day, iid, qty, proceeds_eur, cost, computable, deferred)
        self.realized.append(rec)
        return rec

    # --- Rendimientos ----------------------------------------------------------------------------

    def add_income(
        self,
        day: date,
        gross_eur: float,
        withheld_eur: float,
        domestic: bool,
        treaty_limit: float = 1.0,
    ) -> None:
        """Rendimiento del capital mobiliario. La retención extranjera solo es deducible hasta
        el tipo del convenio (el exceso se reclama al otro país: aquí se da por perdido)."""
        self.income[day.year] += gross_eur
        if domestic:
            self.prepaid[day.year] += withheld_eur
        else:
            self.foreign_tax[day.year] += min(withheld_eur, treaty_limit * gross_eur)
            self.foreign_income[day.year] += gross_eur

    # --- Liquidación anual -----------------------------------------------------------------------

    def settle(self, year: int, commit: bool = True) -> YearTax:
        """Cuota del año atribuible a la cartera (marginal sobre los otros ingresos del ahorro)."""
        g, r = self.gains.get(year, 0.0), self.income.get(year, 0.0)
        pct = self.cfg.cross_offset(year)
        cap_g = pct * max(
            r, 0.0
        )  # cuánto de los rendimientos pueden absorber pérdidas patrimoniales
        cap_r = pct * max(g, 0.0)
        if g < 0 < r:
            used = min(-g, cap_g)
            g, r, cap_g = g + used, r - used, cap_g - used
        elif r < 0 < g:
            used = min(-r, cap_r)
            r, g, cap_r = r + used, g - used, cap_r - used
        horizon = self.cfg.anos_arrastre
        carry_g = [(y, v) for y, v in self.carry_gains if year - y <= horizon]
        carry_r = [(y, v) for y, v in self.carry_income if year - y <= horizon]
        new_g: list[tuple[int, float]] = []
        for y, v in sorted(carry_g):
            if g > 0:
                use = min(-v, g)
                g, v = g - use, v + use
            if v < 0 and r > 0 and cap_g > 0:
                use = min(-v, cap_g, r)
                r, v, cap_g = r - use, v + use, cap_g - use
            if v < -1e-9:
                new_g.append((y, v))
        new_r: list[tuple[int, float]] = []
        for y, v in sorted(carry_r):
            if r > 0:
                use = min(-v, r)
                r, v = r - use, v + use
            if v < 0 and g > 0 and cap_r > 0:
                use = min(-v, cap_r, g)
                g, v, cap_r = g - use, v + use, cap_r - use
            if v < -1e-9:
                new_r.append((y, v))
        if g < 0:
            new_g.append((year, g))
        if r < 0:
            new_r.append((year, r))
        base = max(g, 0.0) + max(r, 0.0)
        scale, assumed = self.cfg.scale(year)
        quota = tax_on(base + self.other_income, scale) - tax_on(self.other_income, scale)
        avg_rate = quota / base if base > 0 else 0.0
        credit = min(self.foreign_tax.get(year, 0.0), avg_rate * self.foreign_income.get(year, 0.0))
        prepaid = self.prepaid.get(year, 0.0)
        payable = quota - credit - prepaid
        res = YearTax(year, g, r, base, quota, prepaid, credit, payable, assumed)
        if commit:
            self.carry_gains, self.carry_income = new_g, new_r
            self.settled.append(res)
            self.pending = [p for p in self.pending if p.year > year]
        return res

    def liquidation_tax(self, day: date, values_eur: dict[int, float]) -> float:
        """Impuesto latente: el que se pagaría vendiendo todo el `day` (no compromete nada)."""
        g_extra = 0.0
        for iid, value in values_eur.items():
            lots = self.lots.get(iid, [])
            g_extra += (
                value - sum(lot.cost_eur for lot in lots) + sum(lot.deferred_loss for lot in lots)
            )
        self.gains[day.year] += g_extra
        try:
            return self.settle(day.year, commit=False).payable
        finally:
            self.gains[day.year] -= g_extra
