"""Texto y HTML del informe de evaluación (hito 3.2), y su envío (día 1, 08:30)."""

from __future__ import annotations

from datetime import date, datetime
from html import escape

import sqlalchemy as sa

from inversion.evaluation.report import (
    MAD,
    ExecMeasures,
    Period,
    Report,
    build,
    month_period,
    quarter_period,
)
from inversion.ops import mail_html as H
from inversion.ops import notify as N

LABELS = {"ibkr_paper": "Subcuenta paper (IBKR)", "sombra": "Sombra"}


def _p(x: float | None, digits: int = 2) -> str:
    return "—" if x is None else f"{x * 100:+.{digits}f} %".replace(".", ",")


def _e(x: float | None) -> str:
    return "—" if x is None else f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _bp(v: float | None) -> str:
    return "sin dato" if v is None else f"{v:+.1f} pb"


def _exec_lines(x: ExecMeasures) -> list[str]:
    """Fase 4 (plan 4.4): ejecución de lo enviado al bróker."""
    if not x.sent and not x.fills:
        return ["  Ejecución: ninguna orden enviada al bróker en el periodo (nada que medir)."]
    return [
        f"  Ejecución: {x.sent} enviadas; {x.filled} completas, {x.partial} parciales, "
        f"{x.unfilled} sin ejecutar, {x.rejected} con rechazo, {x.warn_2161} con aviso 2161",
        f"  Precio frente al cierre anterior al envío {_bp(x.shortfall_prev_close_bp)} y frente "
        f"al cierre del día {_bp(x.shortfall_close_bp)} (> 0 = peor; modelo "
        f"{x.model_slippage_bp:.0f} pb; {x.fills} ejecuciones); comisiones reales "
        f"{_e(x.fees_real)} frente a {_e(x.fees_model)} del modelo",
    ]


def lines(r: Report, quarterly: bool = False) -> list[str]:
    kind = "trimestral" if quarterly else "mensual"
    out = [f"Informe {kind} de evaluación · {r.period.label}", ""]
    out.append(
        "Qué mide: si el sistema hace lo que dice y si el resultado es normal para su riesgo. "
        "No ajusta nada: una idea que salga de aquí se preregistra antes de probarla."
    )
    out += ["", "Sistema (ESTIMACIÓN: series mensuales empalmadas, sin costes)"]
    out.append(f"  Mezcla de referencia (escalón 0, benchmark): {_p(r.benchmark)}")
    if r.expected is not None:
        lo, mid, hi = r.expected
        where = ""
        if r.benchmark is not None:
            where = (
                " → dentro del intervalo"
                if lo <= r.benchmark <= hi
                else " → FUERA del intervalo (raro, no necesariamente malo)"
            )
        out.append(
            f"  Intervalo esperado para {r.period.months} mes(es): {_p(lo)} a {_p(hi)} "
            f"(mediana {_p(mid)}; 90 % de {r.windows} ventanas históricas){where}"
        )
    for c, v in sorted(r.benchmark_classes.items()):
        out.append(f"    {c}: {_p(v)}")
    for a in r.accounts:
        out += ["", f"{LABELS.get(a.account, a.account)} (HECHOS del libro)"]
        if a.nav_end is None and not a.monthly and not a.alerts:
            out.append("  Sin movimientos ni decisiones en el periodo (la cuenta aún no operaba).")
            continue
        out.append(f"  Valor: {_e(a.nav_start)} → {_e(a.nav_end)}; aportaciones {_e(a.flows)}")
        out.append(
            f"  Rentabilidad (TWR): {_p(a.twr)}; caída máxima {_p(a.max_dd)}; "
            f"en títulos al cierre {_p(a.invested, 0)}"
        )
        if a.weights:
            out.append(
                "  Pesos reales: "
                + ", ".join(f"{k} {v * 100:.1f} %" for k, v in sorted(a.weights.items()))
            )
        out.append(
            f"  Órdenes: {a.orders_planned} planeadas, {a.fills} ejecutadas; costes "
            f"previstos {_e(a.costs_planned)}, reales {_e(a.costs_real)}"
        )
        out.append(
            f"  Abstenciones {a.abstentions}, vetos {a.vetoes}, congelaciones {a.freezes}; "
            "alertas " + (", ".join(f"{k} {n}" for k, n in sorted(a.alerts.items())) or "ninguna")
        )
        if a.execution is not None:
            out += _exec_lines(a.execution)
        for m, (step, _t) in sorted(a.monthly.items()):
            out.append(f"  Decisión mensual {m}: escalón {step}")
    if r.fidelity:
        out += ["", "Fidelidad (paper frente a sombra)"] + [f"  {x}" for x in r.fidelity]
    if r.attribution:
        out += [
            "",
            "Atribución del trimestre (peso × rentabilidad de cada clase; la suma difiere "
            "algo de la mezcla porque esta se reequilibra cada mes)",
        ]
        out += [f"  {c}: {_p(v)}" for c, v in sorted(r.attribution.items())]
    out += ["", "Decisiones del titular en el periodo"]
    out += [f"  {e.at.astimezone(MAD):%d-%m %H:%M} {e.title}" for e in r.human] or ["  ninguna"]
    if r.notes:
        out += ["", "A tener en cuenta"] + [f"  · {n}" for n in r.notes]
    return out


def html(r: Report, quarterly: bool = False) -> str:
    text = lines(r, quarterly)
    blocks: list[list[str]] = [[]]
    for ln in text[2:]:
        if ln == "":
            blocks.append([])
        else:
            blocks[-1].append(ln)
    cards = []
    for b in blocks:
        if not b:
            continue
        head, rest = b[0], b[1:]
        title = '<div style="font-size:15px;font-weight:700;margin-bottom:6px;">'
        body = f"{title}{escape(head)}</div>" + "".join(
            f'<div style="font-size:13px;line-height:1.5;color:#3C4043;">{escape(x.strip())}</div>'
            for x in rest
        )
        cards.append(H._card(body))
    kind = "TRIMESTRAL" if quarterly else "MENSUAL"
    return H._page(
        H._header(f"INVERSIÓN · INFORME {kind}", r.period.label) + "".join(cards), text[0]
    )


def send_report(engine: sa.Engine, mailer: N.Mailer, month: date, now: datetime) -> list[str]:
    """Informe del mes de `month` y, si cierra trimestre, también el trimestral (una vez cada
    uno)."""
    from inversion.runtime.context import build_context
    from inversion.simulation.inputs import load_history

    jobs = [(f"informe:{month:%Y-%m}", month_period(month), False)]
    if month.month % 3 == 0:
        jobs.append((f"informe:{month:%Y}-T{month.month // 3}", quarter_period(month), True))
    with engine.connect() as conn:
        jobs = [j for j in jobs if not N._sent(conn, j[0])]
    if not jobs:
        return []
    system, ctx = build_context(engine, now.date(), now)
    history = load_history(engine, ctx.reader, now).returns
    sent = []
    for key, period, quarterly in jobs:
        rep = build(engine, system, ctx, history, period, now=now, quarterly=quarterly)
        kind = "trimestral" if quarterly else "mensual"
        mailer.send(
            f"{N.PREFIX} Informe {kind} · {period.label}",
            "\n".join(lines(rep, quarterly)),
            html(rep, quarterly),
        )
        with engine.begin() as conn:
            N._mark(conn, [key], now)
        sent.append(key)
    return sent


__all__ = ["Period", "html", "lines", "send_report"]
