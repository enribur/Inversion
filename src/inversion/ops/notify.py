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
from email.utils import formataddr
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from inversion.backtest.config import load_tax
from inversion.db.schema import alert, notification, order_plan, order_submission, portfolio_event
from inversion.ops import alert_guide as G
from inversion.ops import mail_html as H
from inversion.ops.mail_html import AccountView, AlertView
from inversion.portfolio.ledger import Event, Kind, load, ordered, replay

MAD = ZoneInfo("Europe/Madrid")
PREFIX = "[Inversión]"
_es = H.es
SENDER_NAME = "Inversión"  # nombre visible del remitente (la cuenta que envía no cambia)


class NotConfigured(RuntimeError):
    """Falta la configuración del correo en el entorno."""


class Mailer(Protocol):
    def send(self, subject: str, body: str, html: str | None = None) -> None: ...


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

    def send(self, subject: str, body: str, html: str | None = None) -> None:
        """Texto siempre; con `html`, multiparte (el cliente elige el HTML si lo muestra)."""
        msg = EmailMessage()
        msg["Subject"], msg["To"] = subject, self.to
        msg["From"] = formataddr((SENDER_NAME, self.user))
        msg.set_content(body)
        if html is not None:
            msg.add_alternative(html, subtype="html")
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
    views = [_alert_view(r) for r in new]
    body = "\n\n".join(f"{a.at} · {H.label(a.account)} · {G.guide(a.kind).what}\n{a.message}"
                       for a in views)  # fmt: skip
    mailer.send(f"{PREFIX} URGENTE: {len(new)} alerta{'s' if len(new) > 1 else ''}",
                body + "\n\n" + _todo_text(views), H.urgent_html(views))  # fmt: skip
    with engine.begin() as conn:
        _mark(conn, [f"alerta:{r.id}" for r in new], now)
    return len(new)


def _todo_text(views: Sequence[AlertView], levels: Sequence[str] = ("urgente", "aviso",
               "info")) -> str:  # fmt: skip
    kinds = H.kinds_by_severity(views, levels)
    if not kinds:
        return ""
    return "Qué hacer:\n" + "\n".join(f"- {G.guide(k).what} {G.guide(k).todo}" for k in kinds)


def _alert_view(r: Any) -> AlertView:
    return AlertView(_local(r.at), r.level, r.account, r.kind, H.clean(str(r.message)))


def _accounts(conn: sa.Connection, start: datetime, end: datetime) -> list[AccountView]:
    out = []
    accounts = sorted({a for (a,) in conn.execute(sa.select(portfolio_event.c.account).distinct())})
    for acc in accounts:
        # El libro como lo lee el resto del sistema: sin los movimientos anulados (antes se
        # sumaba la caja de todas las filas, también de las anuladas).
        evs = ordered(load(conn, acc, end - timedelta(microseconds=1)))
        cash, positions = _book(evs)
        trades = [e for e in evs if e.kind in (Kind.COMPRA, Kind.VENTA)
                  and start <= _aware(e.known_at)]  # fmt: skip
        contrib = sum(e.cash_eur for e in evs
                      if e.kind == Kind.APORTACION and start <= _aware(e.known_at))  # fmt: skip
        plan = conn.execute(sa.select(order_plan).where(order_plan.c.account == acc)
                            .order_by(order_plan.c.id.desc()).limit(1)).first()  # fmt: skip
        subs = conn.execute(sa.select(order_submission).where(
            order_submission.c.account == acc, order_submission.c.recorded_at >= start,
            order_submission.c.recorded_at < end)).all()  # fmt: skip
        plan_txt = plan_short = None
        if plan is not None:
            n = len(plan.orders)
            what = plan.abstain or f"{n} órdenes"
            plan_txt = f"{plan.day} ({plan.month}): {what}; patrimonio {_es(float(plan.nav))} €"
            short = plan.abstain or ("sin órdenes" if n == 0 else f"{n} órdenes")
            plan_short = (f"Último plan ({plan.month}): {short} · patrimonio "
                          f"{_es(float(plan.nav))} €")  # fmt: skip
        by, retried = _last_status(subs)
        out.append(AccountView(acc, cash, contrib, len(trades), by, retried, plan_txt,
                               plan_short, positions))  # fmt: skip
    return out


def _book(evs: Sequence[Event]) -> tuple[float, int]:
    """(caja, instrumentos en cartera). Si el libro no se puede reproducir, la suma de caja de
    los movimientos vigentes y ninguna posición: el resumen sale igual (el fallo lo detecta la
    conciliación, que congela)."""
    try:
        st = replay(evs, load_tax())
    except Exception:  # el resumen no debe dejar de enviarse por esto
        return sum(e.cash_eur for e in evs), 0
    return st.cash, len(st.positions())


def _account_lines(views: Sequence[AccountView]) -> list[str]:
    out = []
    for a in views:
        ops = f"{a.trades}" + (" (las ejecuciones llegan con el extracto de IBKR)"
                               if a.fills_pending else "")  # fmt: skip
        out += [f"{H.label(a.account)} ({a.account}):",
                f"  caja {_es(a.cash)} € · aportado en el periodo {_es(a.contributed)} €"
                f" · operaciones {ops}"]  # fmt: skip
        if a.positions:
            out.append(f"  posiciones: {a.positions}")
        if a.plan:
            out.append(f"  último plan: {a.plan}")
        if a.orders:
            text = "  órdenes: " + ", ".join(f"{k} {v}" for k, v in sorted(a.orders.items()))
            out.append(text + (f" (antes, {a.retried} intentos rechazados)" if a.retried else ""))
    return out


def _last_status(subs: Sequence[Any]) -> tuple[dict[str, int], int]:
    """Envíos por ORDEN con su último estado: cada orden se apunta antes «enviando» y después
    con su estado final, y contar anotaciones hacía creer que había órdenes en el aire. Los
    intentos rechazados de una orden que acabó en otro estado se cuentan aparte."""
    last: dict[tuple[str, Any], str] = {}
    for r in sorted(subs, key=lambda r: r.id):
        last[(r.order_ref, r.day)] = r.status
    by: dict[str, int] = {}
    for st in last.values():
        by[st] = by.get(st, 0) + 1
    retried = sum(r.status == "rechazada" for r in subs) - by.get("rechazada", 0)
    return by, retried


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _digest(engine: sa.Engine, mailer: Mailer, key: str, title: str, kicker: str, heading: str,
            start: datetime, end: datetime, now: datetime, period: str) -> bool:  # fmt: skip
    with engine.connect() as conn:
        if _sent(conn, key):
            return False
        rows = conn.execute(sa.select(alert).where(alert.c.at >= start, alert.c.at < end)
                            .order_by(alert.c.id)).all()  # fmt: skip
        views = _accounts(conn, start, end)
    alerts = [_alert_view(r) for r in rows]
    head = H.status(alerts)[2]
    parts = [title, head, ""]
    parts += _account_lines(views) or ["Sin cuentas con movimientos."]
    parts += ["", f"Alertas ({len(rows)}):"]
    parts += [f"  {a.at} [{a.level}] {H.label(a.account)} · {G.guide(a.kind).what} {a.message}"
              for a in alerts]  # fmt: skip
    if not rows:
        parts.append("  ninguna")
    if todo := _todo_text(alerts, ("urgente", "aviso")):
        parts += ["", todo]
    mailer.send(f"{PREFIX} {title} · {head}", "\n".join(parts),
                H.digest_html(kicker, heading, views, alerts, period))  # fmt: skip
    with engine.begin() as conn:
        _mark(conn, [key], now)
    return True


GAP_MAX = timedelta(days=7)


def _since_last_daily(engine: sa.Engine, day: date) -> datetime:
    """Desde el último resumen diario enviado (antes, solo el día natural: las alertas de 21:00 a
    24:00, las del fin de semana y las de un día sin correo no salían en ningún resumen). Sin
    resumen previo, o si es de hace más de una semana, desde el comienzo del día."""
    floor = datetime.combine(day, time(0), MAD)
    with engine.connect() as conn:
        last = conn.execute(sa.select(sa.func.max(notification.c.at))
                            .where(notification.c.key.like("diario:%"))).scalar()  # fmt: skip
    if last is None:
        return floor
    last = _aware(last)
    return last if floor - GAP_MAX <= last < floor + timedelta(days=1) else floor


def daily_digest(engine: sa.Engine, mailer: Mailer, day: date, now: datetime) -> bool:
    start = _since_last_daily(engine, day)
    end = max(now, datetime.combine(day, time(0), MAD) + timedelta(days=1))
    return _digest(engine, mailer, f"diario:{day}", f"Resumen del {day:%d-%m-%Y}",
                   "INVERSIÓN · RESUMEN DIARIO", H.long_date(day, year=False).capitalize(),
                   start, end, now, "hoy")  # fmt: skip


def monthly_digest(engine: sa.Engine, mailer: Mailer, month: date, now: datetime) -> bool:
    """`month`: cualquier día del mes resumido."""
    start = datetime.combine(month.replace(day=1), time(0), MAD)
    nxt = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return _digest(engine, mailer, f"mensual:{month:%Y-%m}", f"Resumen de {month:%m-%Y}",
                   "INVERSIÓN · RESUMEN MENSUAL",
                   f"{H.MONTHS[month.month - 1].capitalize()} de {month.year}", start,
                   datetime.combine(nxt, time(0), MAD), now, "este mes")  # fmt: skip
