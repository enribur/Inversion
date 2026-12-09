"""Avisos por email (hito 2.6, decisión D4 del titular: email).

- Urgentes: en cuanto aparecen en la tabla `alert` (nivel «urgente»), en un solo correo.
- Resumen diario: todas las alertas del día y, por cuenta, el patrimonio, el plan y los envíos.
- Resumen mensual: el mes de cada cuenta (aportado, patrimonio, operaciones, decisiones de riesgo).

Cada envío se apunta en `notification` (solo altas) DESPUÉS de enviarse: si el correo falla, se
reintenta en la siguiente pasada (mejor un aviso repetido que uno perdido). La configuración SMTP
vive en `.env` (la introduce el titular; nunca se registra ni se muestra la contraseña). Sin
configuración, `NotConfigured`: el trabajo falla a la vista en Dagster y en la señal de vida.
"""

from __future__ import annotations

import os
import smtplib
import ssl
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from email.message import EmailMessage
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from inversion.db.schema import alert, notification, order_plan, order_submission, portfolio_event

MAD = ZoneInfo("Europe/Madrid")
PREFIX = "[Inversión]"


class NotConfigured(RuntimeError):
    """Falta la configuración del correo en el entorno."""


class Mailer(Protocol):
    def send(self, subject: str, body: str) -> None: ...


@dataclass(frozen=True)
class SmtpMailer:
    host: str
    port: int
    user: str
    password: str
    to: str

    @classmethod
    def from_env(cls) -> SmtpMailer:
        need = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "ALERT_TO")
        missing = [k for k in need if not os.environ.get(k)]
        if missing:
            raise NotConfigured(f"faltan en el entorno: {', '.join(missing)} (ver "
                                "docs/operacion_diaria.md)")  # fmt: skip
        return cls(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")),
                   os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"],
                   os.environ["ALERT_TO"])  # fmt: skip

    def __repr__(self) -> str:  # nunca la contraseña
        return f"SmtpMailer({self.host}:{self.port})"

    def send(self, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, self.user, self.to
        msg.set_content(body)
        with smtplib.SMTP(self.host, self.port, timeout=30) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(self.user, self.password)
            s.send_message(msg)


def _sent(conn: sa.Connection, key: str) -> bool:
    q = sa.select(sa.func.count()).select_from(notification).where(notification.c.key == key)
    return bool(conn.execute(q).scalar())


def _mark(conn: sa.Connection, keys: Sequence[str], now: datetime, detail: str = "") -> None:
    for k in keys:
        conn.execute(notification.insert().values(key=k, channel="email", detail=detail, at=now))


def _local(at: datetime) -> str:
    at = at if at.tzinfo else at.replace(tzinfo=UTC)
    return at.astimezone(MAD).strftime("%d-%m-%Y %H:%M")


def dispatch_urgent(engine: sa.Engine, mailer: Mailer, now: datetime) -> int:
    """Envía las alertas urgentes aún no avisadas; devuelve cuántas."""
    with engine.connect() as conn:
        rows = conn.execute(sa.select(alert).where(alert.c.level == "urgente")
                            .order_by(alert.c.id)).all()  # fmt: skip
        sent = {k for (k,) in conn.execute(sa.select(notification.c.key))}
    new = [r for r in rows if f"alerta:{r.id}" not in sent]
    if not new:
        return 0
    body = "\n\n".join(f"{_local(r.at)} · {r.account} · {r.kind}\n{r.message}" for r in new)
    mailer.send(f"{PREFIX} URGENTE: {len(new)} alerta{'s' if len(new) > 1 else ''}",
                body + "\n\nRevisa el panel de Dagster y el registro de alertas.")  # fmt: skip
    with engine.begin() as conn:
        _mark(conn, [f"alerta:{r.id}" for r in new], now)
    return len(new)


def _account_lines(conn: sa.Connection, start: datetime, end: datetime) -> list[str]:
    out = []
    accounts = sorted({a for (a,) in conn.execute(sa.select(portfolio_event.c.account).distinct())})
    for acc in accounts:
        evs = conn.execute(sa.select(portfolio_event).where(
            portfolio_event.c.account == acc, portfolio_event.c.known_at < end)).all()  # fmt: skip
        cash = sum(float(e.cash_eur) for e in evs)
        trades = [e for e in evs if e.kind in ("compra", "venta") and start <= _aware(e.known_at)]
        contrib = sum(float(e.cash_eur) for e in evs
                      if e.kind == "aportacion" and start <= _aware(e.known_at))  # fmt: skip
        plan = conn.execute(sa.select(order_plan).where(order_plan.c.account == acc)
                            .order_by(order_plan.c.id.desc()).limit(1)).first()  # fmt: skip
        subs = conn.execute(sa.select(order_submission).where(
            order_submission.c.account == acc, order_submission.c.recorded_at >= start,
            order_submission.c.recorded_at < end)).all()  # fmt: skip
        lines = [f"Cuenta {acc}:",
                 f"  caja {_es(cash)} € · aportado en el periodo {_es(contrib)} €"
                 f" · operaciones {len(trades)}"]  # fmt: skip
        if plan is not None:
            what = plan.abstain or f"{len(plan.orders)} órdenes"
            lines.append(f"  último plan: {plan.day} ({plan.month}): {what}; patrimonio "
                         f"{_es(float(plan.nav))} €")  # fmt: skip
        if subs:
            lines.append(_submissions_line(subs))
        out += lines
    return out


def _es(x: float) -> str:
    """Importe con el formato español (1.234,56): solo el número, no el resto de la línea."""
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _submissions_line(subs: Sequence[Any]) -> str:
    """Envíos por ORDEN con su último estado: cada orden se apunta antes «enviando» y después
    con su estado final, y contar anotaciones hacía creer que había órdenes en el aire. Los
    intentos rechazados de una orden que acabó enviada se cuentan aparte."""
    last: dict[tuple[str, Any], str] = {}
    for r in sorted(subs, key=lambda r: r.id):
        last[(r.order_ref, r.day)] = r.status
    by: dict[str, int] = {}
    for st in last.values():
        by[st] = by.get(st, 0) + 1
    retried = sum(r.status == "rechazada" for r in subs) - by.get("rechazada", 0)
    text = "  órdenes: " + ", ".join(f"{k} {v}" for k, v in sorted(by.items()))
    return text + (f" (antes, {retried} intentos rechazados)" if retried else "")


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _digest(engine: sa.Engine, mailer: Mailer, key: str, title: str, start: datetime,
            end: datetime, now: datetime) -> bool:  # fmt: skip
    with engine.connect() as conn:
        if _sent(conn, key):
            return False
        rows = conn.execute(sa.select(alert).where(alert.c.at >= start, alert.c.at < end)
                            .order_by(alert.c.id)).all()  # fmt: skip
        accounts = _account_lines(conn, start, end)
    parts = [title, ""]
    parts += accounts or ["Sin cuentas con movimientos."]
    parts += ["", f"Alertas ({len(rows)}):"]
    parts += [f"  {_local(r.at)} [{r.level}] {r.account} · {r.kind}: {r.message}" for r in rows]
    if not rows:
        parts.append("  ninguna")
    mailer.send(f"{PREFIX} {title}", "\n".join(parts))
    with engine.begin() as conn:
        _mark(conn, [key], now)
    return True


def daily_digest(engine: sa.Engine, mailer: Mailer, day: date, now: datetime) -> bool:
    start = datetime.combine(day, time(0), MAD)
    return _digest(engine, mailer, f"diario:{day}", f"Resumen del {day:%d-%m-%Y}", start,
                   start + timedelta(days=1), now)  # fmt: skip


def monthly_digest(engine: sa.Engine, mailer: Mailer, month: date, now: datetime) -> bool:
    """`month`: cualquier día del mes resumido."""
    start = datetime.combine(month.replace(day=1), time(0), MAD)
    nxt = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return _digest(engine, mailer, f"mensual:{month:%Y-%m}", f"Resumen de {month:%m-%Y}",
                   start, datetime.combine(nxt, time(0), MAD), now)  # fmt: skip
