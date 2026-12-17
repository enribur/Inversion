"""Tope mensual de gasto del agente (decisión D3 de la Fase 3: 20 €/mes) que el código hace cumplir.

Antes de cada llamada se suma lo gastado en el mes (hora de Madrid) según `agent_call` y el coste
MÁXIMO posible de la llamada (tokens de entrada estimados por lo alto y todos los `max_tokens` de
salida, que incluyen el razonamiento). Si la suma pasa del tope, la llamada no se hace: el banco se
para con estado `sin_presupuesto` y el núcleo sigue funcionando sin agente (degradación controlada).

El tope solo se puede BAJAR con `INVERSION_AGENTE_TOPE_EUR`; nunca subir por encima de 20 €.
Los precios del proveedor están en dólares; se pasan a euros con un factor prudente (1,05 € por
dólar, por encima del cambio real desde 2002 salvo semanas de 2022), para no quedarse cortos.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from inversion.db.schema import agent_call

CAP_EUR = 20.0
CAP_ENV = "INVERSION_AGENTE_TOPE_EUR"
EUR_PER_USD = 1.05
MADRID = ZoneInfo("Europe/Madrid")

# Dólares por millón de tokens (entrada, salida), precios de la API de Anthropic (2026-11).
PRICES_USD: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


class BudgetExceeded(RuntimeError):
    """La llamada haría pasar el gasto del mes por encima del tope."""


def cap_eur() -> float:
    raw = os.environ.get(CAP_ENV, "")
    if not raw:
        return CAP_EUR
    return max(0.0, min(CAP_EUR, float(raw)))


def cost_eur(model: str, input_tokens: int, output_tokens: int) -> float:
    if model not in PRICES_USD:
        raise KeyError(f"sin precio para {model}: no se llama a un modelo sin coste conocido")
    pin, pout = PRICES_USD[model]
    return (input_tokens * pin + output_tokens * pout) / 1e6 * EUR_PER_USD


def max_cost_eur(model: str, chars: int, max_tokens: int) -> float:
    """Cota superior del coste: un token por cada 2 caracteres de entrada (por lo alto)."""
    return cost_eur(model, chars // 2 + 1, max_tokens)


def month_bounds(now: datetime) -> tuple[datetime, datetime]:
    local = now.astimezone(MADRID)
    start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    return start, end


def spent_eur(conn: sa.Connection, now: datetime) -> float:
    start, end = month_bounds(now)
    q = sa.select(sa.func.coalesce(sa.func.sum(agent_call.c.cost_eur), 0.0)).where(
        agent_call.c.started_at >= start, agent_call.c.started_at < end
    )
    return float(conn.execute(q).scalar_one())


@dataclass(frozen=True)
class Budget:
    engine: sa.Engine
    cap: float

    def check(self, model: str, chars: int, max_tokens: int, now: datetime) -> float:
        """Lanza BudgetExceeded si la llamada podría pasar del tope. Devuelve lo gastado."""
        with self.engine.connect() as conn:
            spent = spent_eur(conn, now)
        worst = max_cost_eur(model, chars, max_tokens)
        if spent + worst > self.cap + 1e-12:
            raise BudgetExceeded(
                f"gastado {spent:.4f} € + máximo de la llamada {worst:.4f} €"
                f" > tope {self.cap:.2f} €"
            )
        return spent
