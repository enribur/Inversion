"""Kill switches y alertas (hito 2.4; preregistro_fase2.yaml, simulacros).

Cada uno con su acción preregistrada:
- reconciliación fallida y tasa de rechazos → **congelar del todo** y alerta (no sabemos qué
  tenemos o el envío falla: ninguna orden);
- pérdida diaria > 4σ → **congelar sin riesgo nuevo** (diseno.md §15.5) y alerta. Siguen las
  ventas y las compras de liquidez: una congelación en plena caída no puede bloquear las reducciones
  de la regla de supervivencia validada. La σ es la EX ANTE de la cartera actual (pesos de ayer ×
  covarianza de sus instrumentos), no la de la historia de la cartera: con el arranque la
  composición cambia y una σ histórica dispara en falso (lo destapó el simulacro);
- hombre muerto (sin señal de vida del proceso diario) → ninguna orden nueva y alerta;
- datos corruptos → abstención y alerta (`data_anomalies`, en el proceso diario).

Congelar no vende nada: impide órdenes. **Solo el titular descongela** (§15.4.5: el sistema no
puede desactivar sus guardarraíles); `unfreeze` exige un nombre distinto de «sistema».
"""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import sqlalchemy as sa
import yaml

from inversion.core.config import config_dir
from inversion.db.schema import alert, guard_event, order_submission

SYSTEM = "sistema"


@dataclass(frozen=True)
class GuardConfig:
    loss_sigmas: float
    loss_window: int
    loss_min_obs: int
    max_rejections: int
    rejection_window: int
    dead_man_hours: float
    qty_tol: float
    cash_tol: float
    jump: float
    limit_price: float
    retry_sessions: int
    max_age_sessions: int = 0  # datos.antiguedad_maxima_sesiones: antigüedad admitida del precio


def load_guard_config(directory: Path | None = None) -> GuardConfig:
    doc = yaml.safe_load(((directory or config_dir()) / "operacion.yaml").read_text("utf-8"))
    k, v = doc["kill_switches"], doc["verificador"]
    return GuardConfig(
        loss_sigmas=float(k["perdida_diaria_sigmas"]), loss_window=int(k["perdida_diaria_ventana"]),
        loss_min_obs=int(k["perdida_diaria_minimo_datos"]),
        max_rejections=int(k["rechazos_maximos"]),
        rejection_window=int(k["rechazos_ventana"]), dead_man_hours=float(k["hombre_muerto_horas"]),
        qty_tol=float(k["conciliacion"]["titulos"]), cash_tol=float(k["conciliacion"]["caja_eur"]),
        jump=float(v["salto_maximo_cierre"]), limit_price=float(v["limite_precio"]),
        retry_sessions=int(k["ventana_reintento_sesiones"]),
        max_age_sessions=_max_age(doc),
    )  # fmt: skip


def _max_age(doc: dict[str, Any]) -> int:
    """`datos.antiguedad_maxima_sesiones` (antes no se leía: el código usaba siempre 0; segunda
    revisión independiente 2026-12-16, 8). Entero ≥ 0; un valor ilegible no arranca."""
    v = (doc.get("datos") or {}).get("antiguedad_maxima_sesiones", 0)
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise ValueError(f"datos.antiguedad_maxima_sesiones: entero ≥ 0, no {v!r}")
    return v


# --- Registro -----------------------------------------------------------------------------------


def raise_alert(conn: sa.Connection, account: str, level: str, kind: str, message: str,
                at: datetime) -> None:  # fmt: skip
    conn.execute(alert.insert().values(account=account, level=level, kind=kind, message=message,
                                       at=at))  # fmt: skip


def raise_alert_once(conn: sa.Connection, account: str, level: str, kind: str, message: str,
                     at: datetime, within: timedelta = timedelta(hours=20)) -> bool:  # fmt: skip
    """Como `raise_alert`, salvo que la misma alerta (cuenta, tipo y texto) ya saliera en las
    últimas `within` horas: la mañana reintenta cada media hora y repetía el mismo aviso urgente
    hasta 8 veces (revisión independiente 2026-12-16, 11). Devuelve si la dio de alta."""
    seen = conn.execute(sa.select(sa.func.count()).select_from(alert).where(
        alert.c.account == account, alert.c.kind == kind, alert.c.message == message,
        alert.c.at > at - within, alert.c.at <= at)).scalar()  # fmt: skip
    if seen:
        return False
    raise_alert(conn, account, level, kind, message, at)
    return True


TOTAL, RISK = "congelar", "congelar_riesgo"


def freeze(conn: sa.Connection, account: str, reason: str, at: datetime,
           mode: str = TOTAL) -> None:  # fmt: skip
    if mode not in (TOTAL, RISK):
        raise ValueError(mode)
    conn.execute(guard_event.insert().values(account=account, kind=mode, reason=reason,
                                             by=SYSTEM, at=at))  # fmt: skip
    raise_alert(conn, account, "urgente", "congelado", reason, at)


def unfreeze(conn: sa.Connection, account: str, by: str, reason: str, at: datetime) -> None:
    """Descongelar: solo el titular, con su nombre y el motivo (queda registrado)."""
    if not by or by.strip().lower() == SYSTEM:
        raise PermissionError("solo el titular puede descongelar")
    conn.execute(guard_event.insert().values(account=account, kind="descongelar", reason=reason,
                                             by=by, at=at))  # fmt: skip
    raise_alert(conn, account, "aviso", "descongelado", f"{by}: {reason}", at)


def heartbeat(
    conn: sa.Connection, account: str, at: datetime, what: str = "proceso diario"
) -> None:
    conn.execute(guard_event.insert().values(account=account, kind="vida", reason=what, by=SYSTEM,
                                             at=at))  # fmt: skip


def freeze_state(conn: sa.Connection, account: str) -> tuple[str, str] | None:
    """(modo, motivo) de la congelación vigente; la total manda sobre la de riesgo. Un
    `descongelar` del titular levanta todas las anteriores."""
    kinds = (TOTAL, RISK, "descongelar")
    rows = conn.execute(sa.select(guard_event.c.kind, guard_event.c.reason).where(
        guard_event.c.account == account, guard_event.c.kind.in_(kinds))
        .order_by(guard_event.c.id)).all()  # fmt: skip
    active: dict[str, str] = {}
    for kind, why in rows:
        if kind == "descongelar":
            active.clear()
        else:
            active[kind] = why
    if TOTAL in active:
        return TOTAL, active[TOTAL]
    if RISK in active:
        return RISK, active[RISK]
    return None


def frozen(conn: sa.Connection, account: str) -> str | None:
    """Motivo de cualquier congelación vigente."""
    st = freeze_state(conn, account)
    return None if st is None else st[1]


def dead_man(
    conn: sa.Connection, account: str, now: datetime, hours: float, prev_session: date | None = None
) -> str | None:
    """Sin señal de vida reciente del proceso diario. Con `prev_session` (auditoría 2026-12-04,
    I3): hace falta una señal desde el comienzo de la sesión anterior (el proceso corrió para ella),
    y el plazo de `hours` se alarga con los días sin sesión entre medias (fin de semana, festivo),
    para no bloquear cada lunes. Una hora sin zona se toma como UTC."""
    last = conn.execute(sa.select(sa.func.max(guard_event.c.at)).where(
        guard_event.c.account == account, guard_event.c.kind == "vida")).scalar()  # fmt: skip
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=UTC)
    allowed = timedelta(hours=hours)
    if prev_session is not None:
        gap = (now.astimezone(UTC).date() - prev_session).days - 1
        allowed += timedelta(days=max(gap, 0))
        start = datetime(prev_session.year, prev_session.month, prev_session.day, tzinfo=UTC)
        if last is not None and last < start:
            return f"hombre muerto: el proceso diario no corrió para la sesión {prev_session}"
    if last is None or now - last > allowed:
        return f"hombre muerto: sin señal de vida del proceso diario desde {last}"
    return None


# --- Comprobaciones -----------------------------------------------------------------------------


def reconcile(ledger_positions: Mapping[str, float], ledger_cash: float,
              broker_positions: Mapping[str, float], broker_cash: float,
              cfg: GuardConfig) -> list[str]:  # fmt: skip
    """Diferencias entre el libro y el bróker (por símbolo). Vacía si cuadran."""
    out = []
    for sym in sorted(set(ledger_positions) | set(broker_positions)):
        a, b = ledger_positions.get(sym, 0.0), broker_positions.get(sym, 0.0)
        if abs(a - b) > cfg.qty_tol + 1e-9:
            out.append(f"{sym}: libro {a:g} títulos, bróker {b:g}")
    if abs(ledger_cash - broker_cash) > cfg.cash_tol + 1e-9:
        out.append(f"caja: libro {ledger_cash:.2f} €, bróker {broker_cash:.2f} €")
    return out


def daily_loss(day_return: float, weights: Mapping[str, float], returns: pd.DataFrame,
               cfg: GuardConfig) -> str | None:  # fmt: skip
    """Pérdida del día de la cartera real mayor que k σ EX ANTE: la de los pesos de ayer con la
    covarianza de sus instrumentos en las últimas sesiones (`returns`: sesiones × instrumento, hasta
    ayer). Con menos historia que el mínimo, no se evalúa."""
    cols = [c for c, w in weights.items() if abs(w) > 1e-12]
    if not cols:
        return None
    hist = returns[cols].dropna().iloc[-cfg.loss_window :]
    if len(hist) < cfg.loss_min_obs:
        return None
    w = np.array([weights[c] for c in cols], dtype=float)
    cov = hist.to_numpy(dtype=float)
    sigma = float(np.sqrt(w @ np.cov(cov, rowvar=False).reshape(len(cols), len(cols)) @ w))
    if sigma > 0 and day_return < -cfg.loss_sigmas * sigma:
        return (f"pérdida diaria de {day_return:.2%}: más de {cfg.loss_sigmas:g}σ ex ante "
                f"(σ = {sigma:.2%} con los pesos de ayer)")  # fmt: skip
    return None


def rejections(conn: sa.Connection, account: str, since: date, cfg: GuardConfig) -> str | None:
    """Rechazos del bróker en la ventana, solo los posteriores al último `descongelar`: los que
    ya revisó el titular al descongelar no vuelven a congelar la cuenta en cada envío (segunda
    revisión independiente 2026-12-16, 1)."""
    thawed = conn.execute(sa.select(sa.func.max(guard_event.c.at)).where(
        guard_event.c.account == account,
        guard_event.c.kind == "descongelar")).scalar()  # fmt: skip
    q = sa.select(sa.func.count()).where(
        order_submission.c.account == account, order_submission.c.status == "rechazada",
        order_submission.c.day >= since)  # fmt: skip
    if thawed is not None:
        q = q.where(order_submission.c.recorded_at > thawed)
    n = conn.execute(q).scalar() or 0
    if n >= cfg.max_rejections:
        return f"tasa de rechazos: {n} órdenes rechazadas por el bróker desde el {since}"
    return None


def data_anomalies(closes: Mapping[str, Sequence[tuple[date, float]]], day: date,
                   cfg: GuardConfig) -> list[str]:  # fmt: skip
    """Datos corruptos del día: cierre no positivo o con un salto mayor que el permitido frente a
    la mediana de las 5 sesiones anteriores (sin split conocido). Vacía si todo cuadra."""
    out = []
    for name, series in closes.items():
        today = [p for d, p in series if d == day]
        prior = [p for d, p in series if d < day][-5:]
        if not today:
            continue
        p = today[-1]
        if not p > 0:
            out.append(f"{name}: cierre no válido {p} el {day}")
        elif prior and abs(p / statistics.median(prior) - 1) > cfg.jump:
            out.append(
                f"{name}: cierre {p} el {day} frente a la mediana {statistics.median(prior)}"
            )
    return out
