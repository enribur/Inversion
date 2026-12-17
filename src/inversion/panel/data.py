"""Datos del panel (hito 3.3): todo de solo lectura y probado aparte de la interfaz.

- La conexión abre transacciones de solo lectura (`default_transaction_read_only`): el panel no
  puede escribir en la base aunque un error de código lo intentara. Escucha solo en 127.0.0.1 (D1).
- Cada tabla dice su fecha de datos (`as_of`) y su naturaleza: HECHO (libro, decisiones, alertas),
  ESTIMACIÓN (valoración con el último cierre, intervalo esperado) o SIMULACIÓN (simulador).
- El simulador de límites (D2) trabaja sobre una COPIA temporal de la configuración: nunca toca
  `config/`. Para aplicar un cambio, el titular edita `config/risk_limits.yaml` (commit revisado,
  con las esperas de §15.1.1).
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import sqlalchemy as sa
import yaml

from inversion.core.config import config_dir
from inversion.db.schema import alert, news_item, notification, quality_issue
from inversion.evaluation.report import QUANTILES, mix_monthly
from inversion.guard import killswitch as K
from inversion.journal.view import entries
from inversion.portfolio.ledger import load, replay
from inversion.portfolio.performance import drawdown
from inversion.risk.risk_engine import RiskEngine
from inversion.risk.survival import cushion, required_step
from inversion.risk.system import System, load_system
from inversion.runtime.daily import Context, class_weights, last_close_eur, real_twr

MAD = ZoneInfo("Europe/Madrid")
ACCOUNTS = {"ibkr_paper": "Subcuenta paper (IBKR)", "sombra": "Sombra"}


def read_only_engine(url: str) -> sa.Engine:
    """Motor cuyas transacciones son de solo lectura en PostgreSQL."""
    return sa.create_engine(url, connect_args={"options": "-c default_transaction_read_only=on"})


@dataclass(frozen=True)
class Table:
    title: str
    as_of: str
    nature: str  # HECHO | ESTIMACIÓN | SIMULACIÓN
    frame: pd.DataFrame
    note: str = ""


# --- Cartera -------------------------------------------------------------------------------------


def portfolio(
    conn: sa.Connection, account: str, system: System, ctx: Context, day: date, now: datetime
) -> tuple[Table, dict[str, float]]:
    events = [e for e in load(conn, account, now) if e.valid_from <= day]
    state = replay(events, ctx.tax_cfg, until=day)
    targets = _targets(conn, account)
    prices = {i: last_close_eur(ctx.market, i, day) for i in ctx.ids.values()}
    _w, nav, spain = class_weights(system, state.positions(), state.cash, prices, ctx.ids)
    rows = []
    for c, iid in ctx.ids.items():
        qty = state.positions().get(iid, 0.0)
        px = prices.get(iid)
        value = qty * px if px is not None else None
        band = system.limits.outer_limits.get(system.limit_class[c])
        rows.append(
            {
                "clase": c,
                "instrumento": system.instruments[c],
                "títulos": qty,
                "precio €": px,
                "valor €": value,
                "peso": (value / nav) if value is not None and nav > 0 else None,
                "objetivo": targets.get(c),
                "banda de su clase": f"{band.min:.0%}-{band.max:.0%}" if band else "—",
            }
        )
    rows.append(
        {
            "clase": "caja",
            "instrumento": "efectivo",
            "títulos": None,
            "precio €": None,
            "valor €": state.cash,
            "peso": state.cash / nav if nav > 0 else None,
            "objetivo": None,
            "banda de su clase": "—",
        }
    )
    summary = {"patrimonio": nav, "caja": state.cash, "españa_en_rv": spain}
    return Table(
        f"Cartera de {ACCOUNTS.get(account, account)}",
        str(day),
        "HECHO (títulos y caja) · ESTIMACIÓN (valor con el último cierre)",
        pd.DataFrame(rows),
    ), summary


def _targets(conn: sa.Connection, account: str) -> dict[str, float]:
    from inversion.db.schema import risk_decision

    row = conn.execute(
        sa.select(risk_decision.c.targets)
        .where(risk_decision.c.account == account, risk_decision.c.targets != sa.null())
        .order_by(risk_decision.c.id.desc())
        .limit(1)
    ).scalar()
    return {k: float(v) for k, v in (row or {}).items()}


# --- Riesgos -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RiskView:
    step: int
    targets: dict[str, float]
    drawdown: float
    margin: float  # colchón de la regla: caída adicional que cabe hasta el límite
    required: int | None
    s_table: list[float] | None
    frozen: tuple[str, str] | None
    liquidity: float | None
    min_liquidity: float


def risks(
    conn: sa.Connection, account: str, system: System, ctx: Context, day: date, now: datetime
) -> RiskView:
    eng = RiskEngine.restore(system, conn, account, ctx.max_age_sessions)
    events = [e for e in load(conn, account, now) if e.valid_from <= day]
    idx = real_twr(events, ctx, day) if events else pd.Series(dtype=float)
    dd = drawdown(idx) if len(idx) else 0.0
    month = f"{day:%Y-%m}"
    s = ctx.s_tables.get(month)
    req = None if s is None else required_step(np.asarray(s), dd, system.max_dd)
    state = replay(events, ctx.tax_cfg, until=day)
    prices = {i: last_close_eur(ctx.market, i, day) for i in state.positions()}
    w, _nav, _ = class_weights(system, state.positions(), state.cash, prices, ctx.ids)
    return RiskView(
        eng.step,
        dict(eng.targets or {}),
        dd,
        float(cushion(dd, system.max_dd)),
        req,
        None if s is None else [float(x) for x in s],
        K.freeze_state(conn, account),
        w.get("liquidez") if w else None,
        system.limits.min_liquidity,
    )


# --- Rendimiento ---------------------------------------------------------------------------------


def performance(
    conn: sa.Connection,
    account: str,
    system: System,
    ctx: Context,
    history: pd.DataFrame,
    day: date,
    now: datetime,
) -> Table:
    """Índice TWR de la cuenta y, para cada fecha, el intervalo esperado de la mezcla de referencia
    para ese plazo (percentiles 5-95 de las ventanas históricas anteriores al inicio): el número
    suelto no se enseña sin su rango (plan §0.3)."""
    events = [e for e in load(conn, account, now) if e.valid_from <= day]
    idx = real_twr(events, ctx, day) if events else pd.Series(dtype=float)
    if not len(idx):
        return Table("Rendimiento", str(day), "HECHO", pd.DataFrame(), "Sin movimientos todavía.")
    start = idx.index[0]
    monthly = mix_monthly(history[history.index < start], system.weights(0))
    growth = np.log1p(monthly.to_numpy())
    rows = []
    for ts, v in zip(pd.DatetimeIndex(idx.index), idx.to_numpy(), strict=True):
        months = max(1, round((ts - start).days / 30.44))
        lo = hi = None
        if len(growth) > months + 12:
            roll = np.exp(np.convolve(growth, np.ones(months), "valid")) - 1.0
            lo, hi = (float(np.quantile(roll, q)) for q in (QUANTILES[0], QUANTILES[-1]))
        rows.append(
            {"fecha": ts.date(), "cuenta": float(v) - 1.0, "esperado p5": lo, "esperado p95": hi}
        )
    return Table(
        "Rendimiento acumulado (TWR) frente al intervalo esperado",
        str(day),
        "HECHO (cuenta) · ESTIMACIÓN (intervalo)",
        pd.DataFrame(rows),
    )


# --- Diario y operación --------------------------------------------------------------------------


def journal(
    conn: sa.Connection, account: str | None, days: int, daily: bool, now: datetime
) -> Table:
    rows = [
        {
            "hora": e.at,
            "cuenta": e.account or "—",
            "tipo": e.kind,
            "qué": e.title,
            "detalle": e.detail,
            "quién": e.actor,
        }
        for e in entries(conn, account, now - timedelta(days=days), daily=daily)
    ]
    return Table("Diario de decisiones", str(now.date()), "HECHO", pd.DataFrame(rows))


def operation(conn: sa.Connection, now: datetime, dagster: sa.Engine | None = None) -> list[Table]:
    out = []
    since = now - timedelta(days=7)
    al = conn.execute(
        sa.select(alert.c.at, alert.c.account, alert.c.level, alert.c.kind, alert.c.message)
        .where(alert.c.at >= since)
        .order_by(alert.c.at.desc())
    ).all()
    out.append(
        Table(
            "Alertas de los últimos 7 días",
            str(now.date()),
            "HECHO",
            pd.DataFrame(al, columns=["hora", "cuenta", "nivel", "tipo", "mensaje"]),
        )
    )
    sent = conn.execute(
        sa.select(notification.c.key, notification.c.at)
        .order_by(notification.c.at.desc())
        .limit(15)
    ).all()
    out.append(
        Table(
            "Últimos avisos enviados",
            str(now.date()),
            "HECHO",
            pd.DataFrame(sent, columns=["clave", "hora"]),
        )
    )
    q = conn.execute(
        sa.select(quality_issue.c.check_name, quality_issue.c.severity, sa.func.count())
        .where(quality_issue.c.resolved_at.is_(None))
        .group_by(quality_issue.c.check_name, quality_issue.c.severity)
    ).all()
    out.append(
        Table(
            "Incidencias de calidad abiertas",
            str(now.date()),
            "HECHO",
            pd.DataFrame(q, columns=["control", "gravedad", "incidencias"]),
        )
    )
    if dagster is not None:
        with dagster.connect() as d:
            runs = d.execute(
                sa.text(
                    "SELECT DISTINCT ON (pipeline_name) pipeline_name, status, update_timestamp"
                    " FROM runs ORDER BY pipeline_name, update_timestamp DESC"
                )
            ).all()
        out.append(
            Table(
                "Último resultado de cada trabajo",
                str(now.date()),
                "HECHO",
                pd.DataFrame(runs, columns=["trabajo", "estado", "hora (UTC)"]),
            )
        )
    return out


# --- Simulador de límites (D2: solo simula) ------------------------------------------------------


@dataclass(frozen=True)
class Simulation:
    ok: bool  # la configuración propuesta se puede cargar
    error: str
    ladder: pd.DataFrame  # por escalón: pesos, vetos con los límites actuales y con los propuestos
    required_now: tuple[int | None, int | None]  # escalón requerido hoy: actual, propuesto
    changes: list[str]  # qué cambiar en config/risk_limits.yaml para aplicarlo


def _set(doc: dict[str, Any], path: str, value: float) -> None:
    keys = path.split(".")
    cur = doc
    for k in keys[:-1]:
        cur = cur[k]
    cur[keys[-1]] = value


def _get(doc: Mapping[str, Any], path: str) -> Any:
    cur: Any = doc
    for k in path.split("."):
        cur = cur[k]
    return cur


EDITABLE = (
    "drawdown.max_drawdown",
    "min_liquidity",
    "max_monthly_change_per_class",
    "outer_limits.renta_variable.min",
    "outer_limits.renta_variable.max",
    "outer_limits.bonos_gobierno.max",
    "outer_limits.oro.max",
    "outer_limits.liquidez.min",
    "outer_limits.liquidez.max",
    "spain_band_within_equity.max",
)


def current_limits(root: Path | None = None) -> dict[str, float]:
    doc = yaml.safe_load(((root or config_dir()) / "risk_limits.yaml").read_text(encoding="utf-8"))
    return {p: float(_get(doc, p)) for p in EDITABLE}


def simulate_limits(
    proposed: Mapping[str, float], s_table: list[float] | None, dd: float, root: Path | None = None
) -> Simulation:
    """Carga el sistema con los límites propuestos en una copia temporal de la configuración y
    compara, escalón a escalón, los vetos del Risk Engine con los actuales; y el escalón que la
    regla exigiría hoy con la tabla S del mes y la caída real."""
    src = root or config_dir()
    now_sys = load_system(src)
    unknown = set(proposed) - set(EDITABLE)
    if unknown:
        raise ValueError(f"límites no editables en el simulador: {sorted(unknown)}")
    with tempfile.TemporaryDirectory(prefix="simulador-") as tmp:
        dst = Path(tmp)
        for p in src.glob("*.yaml"):
            shutil.copy(p, dst / p.name)
        lim = yaml.safe_load((dst / "risk_limits.yaml").read_text(encoding="utf-8"))
        changes = []
        for path, v in proposed.items():
            old = float(_get(lim, path))
            if abs(old - v) > 1e-12:
                changes.append(f"{path}: {old:g} → {v:g}")
            _set(lim, path, float(v))
        (dst / "risk_limits.yaml").write_text(yaml.safe_dump(lim, allow_unicode=True))
        sysdoc = yaml.safe_load((dst / "sistema_fase1.yaml").read_text(encoding="utf-8"))
        sysdoc["riesgo"]["caida_maxima"] = float(_get(lim, "drawdown.max_drawdown"))
        (dst / "sistema_fase1.yaml").write_text(yaml.safe_dump(sysdoc, allow_unicode=True))
        try:
            new_sys = load_system(dst)
        except (ValueError, KeyError) as err:
            return Simulation(False, str(err), pd.DataFrame(), (None, None), changes)
    rows = []
    for i in range(len(now_sys.steps)):
        w = now_sys.weights(i)
        a = RiskEngine(now_sys).check(w, i > 0, None)
        b = RiskEngine(new_sys).check(w, i > 0, None)
        rows.append(
            {
                "escalón": i,
                **{c: round(x, 4) for c, x in w.items()},
                "S (peor caída histórica)": None if s_table is None else s_table[i],
                "vetos hoy": "; ".join(a) or "—",
                "vetos propuestos": "; ".join(b) or "—",
            }
        )
    req: tuple[int | None, int | None] = (None, None)
    if s_table is not None:
        s = np.asarray(s_table)
        req = (required_step(s, dd, now_sys.max_dd), required_step(s, dd, new_sys.max_dd))
    return Simulation(True, "", pd.DataFrame(rows), req, changes)


def now_utc() -> datetime:
    return datetime.now(UTC)


def news(engine: sa.Engine, now: datetime, days: int = 3, topic: str | None = None) -> Table:
    """Noticias de los últimos días (solo lectura del titular; el sistema no las usa)."""
    from inversion.providers.news import SOURCE_NAMES

    q = (sa.select(news_item.c.published_at, news_item.c.topic, news_item.c.title,
                   news_item.c.sentiment, news_item.c.source, news_item.c.url)
         .where(news_item.c.published_at >= now - timedelta(days=days))
         .order_by(news_item.c.published_at.desc()).limit(300))  # fmt: skip
    if topic:
        q = q.where(news_item.c.topic == topic)
    with engine.connect() as conn:
        rows = conn.execute(q).all()
    frame = pd.DataFrame(
        [
            {
                "Hora": r.published_at.astimezone(MAD).strftime("%d-%m %H:%M"),
                "Tema": r.topic,
                "Titular": r.title,
                "Tono": None if r.sentiment is None else round(float(r.sentiment), 2),
                "Fuente": SOURCE_NAMES.get(r.source, r.source),
                "Enlace": r.url,
            }
            for r in rows
        ]
    )
    return Table("Noticias", str(now.astimezone(MAD).date()), "INFORMACIÓN (no la usa el sistema)",
                 frame, "Sin noticias en esos días." if frame.empty else
                 "Tono: polaridad del proveedor de −1 a 1 (estimación suya).")  # fmt: skip
