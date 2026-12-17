"""El diario de decisiones como una sola secuencia (hito 3.1): lo que hoy está repartido en varias
tablas de solo altas, ordenado por hora y explicado en una frase, para el panel y los informes.

Fuentes: decisiones del Risk Engine (con su foto de entradas), planes de órdenes, envíos,
movimientos del libro, congelaciones y descongelaciones, alertas y decisiones del titular. Cada
entrada dice su naturaleza: «hecho» (lo que pasó o se decidió) o «estimación» (costes previstos,
valoraciones con el último cierre). El diario no guarda nada propio: se recompone desde tablas que
no admiten cambios, así que tampoco se puede editar.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa

from inversion.db.schema import (
    alert,
    decision_input,
    guard_event,
    human_decision,
    order_plan,
    order_submission,
    portfolio_event,
    risk_decision,
)


@dataclass(frozen=True)
class Entry:
    at: datetime
    account: str | None
    kind: str  # decision | plan | envio | movimiento | congelacion | alerta | titular
    title: str
    detail: str
    actor: str  # sistema | titular | bróker
    nature: str = "hecho"
    ref: str | None = None


def _utc(v: datetime) -> datetime:
    return v.replace(tzinfo=UTC) if v.tzinfo is None else v


def _pct(targets: dict[str, Any]) -> str:
    return ", ".join(f"{k} {float(v) * 100:.0f} %" for k, v in sorted(targets.items()))


def _decision(r: Any, i: Any | None) -> Entry:
    if r["abstain"]:
        title = f"El Risk Engine se abstiene ({r['day']})"
        detail = str(r["abstain"])
    elif r["month"]:
        title = f"Decisión mensual {r['month']}: escalón {r['step']}" + (
            " (cambia)" if r["changed"] else " (sin cambio)"
        )
        detail = f"{r['reason']}. Objetivos: {_pct(r['targets'])}"
    else:
        title = f"Revisión diaria ({r['day']}): sin decisión mensual pendiente"
        detail = str(r["reason"])
    if r["vetoes"]:
        detail += ". Vetos: " + "; ".join(r["vetoes"])
    if i is not None:
        p = i["data"]["precios"]
        when = ", ".join(f"{c} {v['fecha']}" for c, v in sorted(p.items()))
        detail += (
            f". Entradas: precios hasta {when}; caída previa {i['drawdown_prev']:.3f}; "
            f"código {i['code_rev']}; configuración {str(r['config_sha'])[:8]}"
        )
    return Entry(
        _utc(r["recorded_at"]),
        r["account"],
        "decision",
        title,
        detail,
        "sistema",
        ref=f"risk_decision:{r['id']}",
    )


def _plan(r: Any) -> Entry:
    orders = r["orders"] or []
    if r["abstain"]:
        title, detail = f"Plan de órdenes {r['month']}: no sale", str(r["abstain"])
    else:
        title = f"Plan de órdenes {r['month']}: {len(orders)} orden(es)"
        detail = (
            "; ".join(
                f"{'compra' if o.get('side') == 1 else 'venta'} {o.get('qty'):g} de "
                f"{o.get('asset_class')} (≈ {o.get('est_value_eur', 0):.2f} €, costes previstos "
                f"{o.get('est_costs_eur', 0):.2f} €)"
                for o in orders
            )
            or "sin órdenes (nada que comprar ni vender)"
        )
    if r["notes"]:
        detail += ". Notas: " + "; ".join(map(str, r["notes"]))
    detail += f". Caja {float(r['cash']):.2f} €, valor {float(r['nav']):.2f} €"
    return Entry(
        _utc(r["recorded_at"]),
        r["account"],
        "plan",
        title,
        detail,
        "sistema",
        ref=f"order_plan:{r['id']}",
    )


def _submission(r: Any) -> Entry:
    title = f"Envío {r['status']}: {r['order_ref']}"
    return Entry(
        _utc(r["recorded_at"]),
        r["account"],
        "envio",
        title,
        str(r["detail"] or ""),
        "sistema",
        ref=f"order_submission:{r['id']}",
    )


def _event(r: Any) -> Entry:
    kind = str(r["kind"])
    title = f"{kind.capitalize()} {r['valid_from']}: {float(r['cash_eur']):+.2f} €"
    bits = []
    if r["instrument_id"] is not None and float(r["qty"] or 0):
        bits.append(f"{float(r['qty']):g} títulos del instrumento {r['instrument_id']}")
    if float(r["fee_eur"] or 0):
        bits.append(f"comisión {float(r['fee_eur']):.2f} €")
    if r["note"]:
        bits.append(str(r["note"]))
    actor = "bróker" if kind in ("compra", "venta", "dividendo", "comision") else "sistema"
    return Entry(
        _utc(r["known_at"]),
        r["account"],
        "movimiento",
        title,
        "; ".join(bits),
        actor,
        ref=f"portfolio_event:{r['ref']}",
    )


def _guard(r: Any) -> Entry:
    title = {
        "congelar": "Cuenta congelada",
        "congelar_riesgo": "Congelación de riesgo",
        "descongelar": "Cuenta descongelada",
    }[str(r["kind"])]
    actor = "sistema" if r["by"] == "sistema" else "titular"
    return Entry(
        _utc(r["at"]),
        r["account"],
        "congelacion",
        title,
        str(r["reason"]),
        actor,
        ref=f"guard_event:{r['id']}",
    )


def _alert(r: Any) -> Entry:
    title = f"Alerta {r['level']}: {r['kind']}"
    return Entry(
        _utc(r["at"]),
        r["account"],
        "alerta",
        title,
        str(r["message"]),
        "sistema",
        ref=f"alert:{r['id']}",
    )


def _human(r: Any) -> Entry:
    detail = f"Motivo: {r['reason']}" + (f" (ref. {r['ref']})" if r["ref"] else "")
    return Entry(
        _utc(r["at"]),
        r["account"],
        "titular",
        f"Decisión del titular ({r['kind']}): {r['summary']}",
        detail,
        "titular",
        ref=f"human_decision:{r['id']}",
    )


def entries(
    conn: sa.Connection,
    account: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    daily: bool = True,
    alert_levels: tuple[str, ...] = ("aviso", "urgente"),
) -> list[Entry]:
    """Diario entre `start` y `end` (por hora de registro). `account`: una cuenta (las decisiones
    del titular sin cuenta y las alertas del «sistema» salen siempre). `daily=False` quita las
    revisiones diarias sin decisión mensual (muchas y casi siempre iguales)."""

    def acc(col: Any, shared: bool = False) -> Any:
        if account is None:
            return sa.true()
        return (
            sa.or_(col == account, col.is_(None), col == "sistema") if shared else (col == account)
        )

    out: list[Entry] = []
    inputs = {
        r["risk_decision_id"]: r
        for r in conn.execute(
            sa.select(decision_input).where(acc(decision_input.c.account))
        ).mappings()
    }
    for r in conn.execute(sa.select(risk_decision).where(acc(risk_decision.c.account))).mappings():
        if daily or r["month"] or r["abstain"] or r["vetoes"]:
            out.append(_decision(r, inputs.get(r["id"])))
    out += [
        _plan(r)
        for r in conn.execute(sa.select(order_plan).where(acc(order_plan.c.account))).mappings()
    ]
    out += [
        _submission(r)
        for r in conn.execute(
            sa.select(order_submission).where(acc(order_submission.c.account))
        ).mappings()
    ]
    out += [
        _event(r)
        for r in conn.execute(
            sa.select(portfolio_event).where(acc(portfolio_event.c.account))
        ).mappings()
    ]
    out += [
        _guard(r)
        for r in conn.execute(
            sa.select(guard_event).where(acc(guard_event.c.account), guard_event.c.kind != "vida")
        ).mappings()
    ]
    out += [
        _alert(r)
        for r in conn.execute(
            sa.select(alert).where(
                acc(alert.c.account, shared=True), alert.c.level.in_(alert_levels)
            )
        ).mappings()
    ]
    out += [
        _human(r)
        for r in conn.execute(
            sa.select(human_decision).where(acc(human_decision.c.account, shared=True))
        ).mappings()
    ]
    if start is not None:
        out = [e for e in out if e.at >= start]
    if end is not None:
        out = [e for e in out if e.at < end]
    return sorted(out, key=lambda e: (e.at, e.kind, e.ref or ""))
