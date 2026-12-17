"""Parámetros del backtester (docs/plan_hito_0_6.md §2): costes, fiscalidad y deslistados."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from pathlib import Path

from pydantic import Field

from inversion.core.config import FrozenModel, _load_yaml, config_dir


class Execution(StrEnum):
    CIERRE_SIGUIENTE = "cierre_siguiente"  # subasta de cierre de la sesión siguiente (por defecto)
    APERTURA_SIGUIENTE = "apertura_siguiente"  # prueba de sensibilidad
    # Limitada del día a las 11:00 (preregistro 2.7f). Solo hay apertura y cierre diarios: el precio
    # de las 11:00 se aproxima con el peor de los dos para la operación (compra: el mayor; venta: el
    # menor), o con su media.
    SESION_PEOR = "sesion_peor"
    SESION_MEDIA = "sesion_media"


def session_price(open_: float | None, close: float, execution: str, side: int) -> float:
    """Precio de ejecución en la sesión según la ejecución (sin apertura, el cierre)."""
    if execution in (Execution.APERTURA_SIGUIENTE, "apertura"):
        return float(open_) if open_ is not None else float(close)
    if execution in (Execution.SESION_PEOR, "sesion_peor"):
        if open_ is None:
            return float(close)
        return float(max(open_, close) if side > 0 else min(open_, close))
    if execution in (Execution.SESION_MEDIA, "sesion_media"):
        return float(close) if open_ is None else (float(open_) + float(close)) / 2
    if execution in (Execution.CIERRE_SIGUIENTE, "cierre"):
        return float(close)
    raise ValueError(f"ejecución desconocida: {execution}")


class OrderPolicy(StrEnum):
    APORTACIONES = "aportaciones"  # solo compra con la liquidez disponible; nunca vende
    COMPLETO = "completo"  # vende y compra hasta los pesos objetivo, con banda
    # Plan de la Fase 1, revisión 4: compra como "aportaciones" y vende solo lo que supera su
    # objetivo en más de la banda, hasta volver a él (con lo obtenido compra lo más rezagado).
    APORTACIONES_CON_BANDA = "aportaciones_con_banda"


class IncomePolicy(StrEnum):
    """Qué hacer con dividendos/distribuciones e intereses (decisión del titular, 2026-12-02)."""

    REINVERTIR = "reinvertir"  # vuelven a la liquidez invertible
    LIQUIDEZ = "liquidez"  # se quedan en la cuenta como liquidez, sin invertir
    RETIRAR = "retirar"  # salen de la cartera (al titular)


class Tariff(StrEnum):
    FIJA = "ibkr_fija"
    ESCALONADA = "ibkr_escalonada"


class BacktestConfig(FrozenModel):
    start: date
    end: date
    initial_capital: float = Field(default=100.0, ge=0)
    monthly_contribution: float = Field(default=250.0, ge=0)
    execution: Execution = Execution.CIERRE_SIGUIENTE
    order_policy: OrderPolicy = OrderPolicy.APORTACIONES
    tariff: Tariff = Tariff.FIJA
    min_order_eur: float = Field(default=0.0, ge=0)  # por debajo se acumula liquidez
    max_orders_per_rebalance: int = Field(default=1, ge=1)
    rebalance_band: float = Field(default=0.05, ge=0)  # "completo" y "aportaciones_con_banda"
    fractional: bool = False  # IBKR no admite fracciones por API: solo como opción manual
    min_liquidity: float = Field(default=0.0, ge=0, lt=1)
    # Auditoría 2026-12-08, O4 (liquidez mínima siempre): una compra de lo que no es liquidez deja
    # caja (menos el IRPF reservado) + monetario (`liquidity_ids`) ≥ este peso del patrimonio.
    # 0 = sin control (lo validado en la Fase 1).
    liquidity_floor: float = Field(default=0.0, ge=0, lt=1)
    liquidity_ids: tuple[int, ...] = ()
    max_weight_per_instrument: float = Field(default=1.0, gt=0, le=1)
    # Límites exteriores sobre el peso REAL (plan de la Fase 1, rev. 4; hito 1.4): con las políticas
    # con banda, lo que pasa su límite se vende hasta su objetivo, igual que en el simulador
    # (policy.simulate, paso 3). Por instrumento y por grupo (renta variable global + España).
    caps: dict[int, float] = Field(default_factory=dict)
    group_caps: tuple[tuple[tuple[int, ...], float], ...] = ()
    # Banda de un instrumento DENTRO de su grupo (España dentro de la renta variable, preregistro
    # 2.7): (instrumento, miembros del grupo, peso máximo en el grupo). Las compras no la pasan; si
    # la supera en más de la banda, se vende hasta su objetivo.
    share_caps: tuple[tuple[int, tuple[int, ...], float], ...] = ()
    # Preregistro 2.7b: desde este patrimonio (EUR), las compras no pasan el máximo de su clase
    # (`caps`) ni de su grupo (`group_caps`); None = sin recorte.
    buy_caps_from: float | None = Field(default=None, ge=0)
    # Preregistro 2.7c: la venta por límite exterior se dispara por encima del máximo + la banda
    # (como dice risk_limits.yaml), no del máximo exacto.
    cap_sell_band: bool = False
    costs: bool = True
    cost_multiplier: float = Field(default=1.0, ge=0)
    taxes: bool = True
    other_savings_income: float = Field(default=0.0, ge=0)  # otros ingresos del ahorro del titular
    # Tributan igual en las tres políticas: el IRPF grava el dividendo aunque no se reinvierta.
    distributions: IncomePolicy = IncomePolicy.REINVERTIR
    interest: IncomePolicy = IncomePolicy.REINVERTIR
    order_expiry_sessions: int = Field(default=5, ge=1)


# --- Costes --------------------------------------------------------------------------------------


class TariffSpec(FrozenModel):
    rate: float
    min_eur: float
    fee_eur: float = 0.0  # tasa fija por orden (bolsa y compensación) que se suma a la comisión
    sin_escalonada: tuple[str, ...] = ()
    verificado: bool = False


class FxCost(FrozenModel):
    rate: float
    min_eur: float
    verificado: bool = False


class SpreadTier(FrozenModel):
    min_negociado_eur: float
    bp: float


class Band(FrozenModel):
    min: float
    max: float


class ItfSpec(FrozenModel):
    rate: float
    desde: date


class CashInterest(FrozenModel):
    umbral_eur: float
    patrimonio_completo_eur: float
    diferencial: float
    verificado: bool = False


class ImpactSpec(FrozenModel):
    y: float = Field(ge=0.0)
    vol_diaria_min: float = Field(ge=0.0)
    sesiones_vol: int = Field(ge=10)


class CostConfig(FrozenModel):
    consultado: date
    tarifas: dict[str, TariffSpec]
    cambio_divisa: FxCost
    spread_bp_por_tramo: tuple[SpreadTier, ...]
    spread_mult_volatilidad: Band
    slippage_bp: float
    impacto: ImpactSpec
    itf: ItfSpec
    interes_liquidez: CashInterest


def load_costs(path: Path | None = None) -> CostConfig:
    cfg = CostConfig.model_validate(_load_yaml(path or config_dir() / "costes.yaml"))
    tiers = [t.min_negociado_eur for t in cfg.spread_bp_por_tramo]
    if tiers != sorted(tiers, reverse=True) or tiers[-1] != 0:
        raise ValueError("spread_bp_por_tramo: tramos de mayor a menor y el último con mínimo 0")
    return cfg


# --- Fiscalidad ----------------------------------------------------------------------------------


class TaxConfig(FrozenModel):
    verificado: bool
    escalas: dict[int, tuple[tuple[float | None, float], ...]]
    compensacion_cruzada: dict[int, float]
    anos_arrastre: int
    regla_recompra_meses: int
    mes_pago: int
    retencion_origen: dict[str, dict[str, float]]  # tipo de instrumento → país del ISIN → tipo
    retencion_por_defecto: dict[str, float]  # tipo de instrumento → tipo
    limite_convenio: float  # deducción máxima por doble imposición (convenios: 15 % habitual)

    def _latest(self, table: dict[int, object], year: int) -> tuple[int, bool]:
        """Año de la tabla aplicable a `year` y si es un supuesto (año anterior al primero)."""
        years = sorted(table)
        usable = [y for y in years if y <= year]
        return (usable[-1], False) if usable else (years[0], True)

    def scale(self, year: int) -> tuple[tuple[tuple[float | None, float], ...], bool]:
        y, assumed = self._latest(dict(self.escalas), year)
        return self.escalas[y], assumed

    def cross_offset(self, year: int) -> float:
        y, _ = self._latest(dict(self.compensacion_cruzada), year)
        return self.compensacion_cruzada[y]

    def withholding(self, isin: str | None, kind: str = "etf") -> float:
        kind = kind if kind in self.retencion_origen else "etf"
        default = self.retencion_por_defecto.get(kind, 0.0)
        if not isin:
            return default
        return self.retencion_origen[kind].get(isin[:2], default)

    @property
    def treaty_limit(self) -> float:
        return self.limite_convenio


def load_tax(path: Path | None = None) -> TaxConfig:
    return TaxConfig.model_validate(_load_yaml(path or config_dir() / "tax.yaml"))


def tax_on(base: float, scale: tuple[tuple[float | None, float], ...]) -> float:
    """Cuota de la escala sobre una base (progresiva por tramos)."""
    tax, lower = 0.0, 0.0
    for upper, rate in scale:
        top = base if upper is None else min(base, upper)
        if top > lower:
            tax += (top - lower) * rate
        if upper is None or base <= upper:
            break
        lower = upper
    return tax


# --- Deslistados ---------------------------------------------------------------------------------


class DelistingConfig(FrozenModel):
    dias_sin_precio: int
    descuento_por_defecto: dict[str, float]
    manual: dict[int, float] = Field(default_factory=dict)

    def final_fraction(self, instrument_id: int, kind: str) -> float:
        if instrument_id in self.manual:
            return self.manual[instrument_id]
        return 1.0 - self.descuento_por_defecto.get(kind, 0.0)


def load_delisting(path: Path | None = None) -> DelistingConfig:
    return DelistingConfig.model_validate(_load_yaml(path or config_dir() / "deslistados.yaml"))
