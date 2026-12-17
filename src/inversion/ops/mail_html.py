"""Formato visual de los correos de aviso (petición del titular, 2026-12-09).

Correo HTML con estilos en línea y maquetado con tablas, porque Outlook y Gmail en el móvil
ignoran las hojas de estilo y el CSS moderno. Arriba, una franja de estado: verde si no hay
alertas, ámbar si hay avisos y rojo si alguna es urgente. Debajo, una tarjeta por cuenta con la
caja en grande y las alertas con su etiqueta de color. Los colores de fondo llevan texto blanco u
oscuro fijo para que el modo oscuro no los vuelva ilegibles. Solo da formato: los datos los
calcula `notify` y van también en la parte de texto del mismo correo.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from html import escape

from inversion.ops.alert_guide import guide

LABELS = {
    "sombra": "Cartera del sistema",
    "ibkr_prueba": "Simulacro IBKR",
    "ibkr_repaso": "Repaso IBKR",
    "ibkr_paper": "Cuenta paper IBKR",
    "sistema": "Sistema",
}
LEVELS = {  # color de la etiqueta, texto
    "urgente": ("#C5221F", "URGENTE"),
    "aviso": ("#B06000", "AVISO"),
    "info": ("#5F6368", "INFO"),
}
GREEN, AMBER, RED = "#188038", "#B06000", "#C5221F"
DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre")  # fmt: skip
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
BRIEF = 240  # caracteres de cada alerta en el HTML (el texto completo, en la parte de texto)
MAX_ALERTS = 8  # alertas en el HTML; las demás, contadas (todas en la parte de texto)


@dataclass(frozen=True)
class AccountView:
    account: str
    cash: float
    contributed: float
    trades: int
    orders: dict[str, int]  # último estado de cada orden del periodo → cuántas
    retried: int  # intentos rechazados de órdenes que acabaron en otro estado
    plan: str | None  # «2026-12-03 (2026-12): 0 órdenes; patrimonio 100,00 €»
    plan_short: str | None  # para la tarjeta: «Plan 2026-12: sin órdenes»
    positions: int = 0  # instrumentos en cartera según el libro (la caja sola no es el total)

    @property
    def fills_pending(self) -> bool:
        """Órdenes enviadas y aún ninguna operación: las ejecuciones llegan con el extracto
        Flex de la mañana siguiente (se apuntan cuando se conocen, no cuando ocurren)."""
        return self.orders.get("enviada", 0) > 0 and self.trades == 0


@dataclass(frozen=True)
class AlertView:
    at: str  # «09-12-2026 11:00», hora de Madrid
    level: str
    account: str
    kind: str
    message: str  # ya limpio (clean)


def label(account: str) -> str:
    return LABELS.get(account, account)


_ESC = re.compile(r"\\u([0-9a-fA-F]{4})")
_EMPTY_IBKR = re.compile(r"IBKR:\s*(?=;|\(|$)")


def clean(message: str) -> str:
    """Texto legible de una alerta: IB Gateway manda los acentos como «\\u00e1» y los errores
    guardados antes del 2026-12-09 llegaban vacíos («IBKR: ;»)."""
    text = _ESC.sub(lambda m: chr(int(m.group(1), 16)), message)
    text = _EMPTY_IBKR.sub("IBKR: sin detalle ", text)
    return re.sub(r"\s+", " ", text).replace(" ;", ";").strip()


def brief(message: str, n: int = BRIEF) -> str:
    return message if len(message) <= n else message[: n - 1].rstrip() + "…"


def es(x: float) -> str:
    """Importe con el formato español (1.234,56)."""
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def short_eur(x: float) -> str:
    """Sin céntimos si son cero (2.000 €): cabe en las cajitas del móvil."""
    return es(x)[:-3] if round(x, 2) == round(x) else es(x)


def long_date(d: date, year: bool = True) -> str:
    text = f"{DAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]}"
    return f"{text} de {d.year}" if year else text


def status(alerts: Sequence[AlertView]) -> tuple[str, str, str, str]:
    """(color, emoji, titular, subtítulo) de la franja de estado."""
    urgent = sum(a.level == "urgente" for a in alerts)
    warn = sum(a.level == "aviso" for a in alerts)
    if urgent:
        s = "s" if urgent > 1 else ""
        return RED, "🔴", f"{urgent} alerta{s} urgente{s}", "Mira abajo qué ha pasado."
    if warn:
        s = "s" if warn > 1 else ""
        return AMBER, "⚠️", f"{warn} aviso{s}", "Nada urgente, pero conviene echarle un vistazo."
    return GREEN, "✅", "Todo en orden", "Sin alertas en el periodo."


def _page(inner: str, preheader: str) -> str:
    return (
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        '<meta name="supported-color-schemes" content="light dark"></head>'
        f'<body style="margin:0;padding:0;background:#F1F3F4;font-family:{FONT};">'
        f'<div style="display:none;max-height:0;overflow:hidden;">{escape(preheader)}</div>'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="background:#F1F3F4;"><tr><td align="center" style="padding:20px 12px;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="max-width:560px;">{inner}</table></td></tr></table></body></html>'
    )


def _row(cell: str, pad: str = "0 0 12px 0") -> str:
    return f'<tr><td style="padding:{pad};">{cell}</td></tr>'


def _header(kicker: str, title: str) -> str:
    return _row(
        f'<div style="font-size:12px;letter-spacing:1.5px;color:#5F6368;font-weight:600;">'
        f"{escape(kicker)}</div>"
        f'<div style="font-size:22px;font-weight:700;color:#202124;margin-top:2px;">'
        f"{escape(title)}</div>",
        "0 4px 14px 4px",
    )


def _band(alerts: Sequence[AlertView]) -> str:
    color, emoji, head, sub = status(alerts)
    return _row(
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="background:{color};border-radius:16px;"><tr>'
        '<td width="56" style="padding:18px 0 18px 20px;font-size:34px;line-height:1;">'
        f"{emoji}</td>"
        f'<td style="padding:18px 20px 18px 12px;color:#FFFFFF;">'
        f'<div style="font-size:22px;font-weight:700;">{escape(head)}</div>'
        f'<div style="font-size:14px;opacity:.9;margin-top:2px;">{escape(sub)}</div>'
        "</td></tr></table>"
    )


def _card(body: str) -> str:
    return _row(
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="background:#FFFFFF;border-radius:16px;border:1px solid #E0E3E7;"><tr>'
        f'<td style="padding:18px 20px;color:#202124;">{body}</td></tr></table>'
    )


def _chip(value: str, caption: str) -> str:
    return (
        '<td width="33%" valign="top" style="padding:10px 8px;background:#F1F3F4;'
        'border-radius:10px;text-align:center;">'
        f'<div style="font-size:17px;font-weight:700;color:#202124;white-space:nowrap;">'
        f"{escape(value)}</div>"
        f'<div style="font-size:11px;color:#5F6368;margin-top:2px;">{escape(caption)}</div></td>'
    )


def _orders_chip(a: AccountView, period: str) -> tuple[str, str]:
    if not a.orders:
        return "0", f"órdenes {period}"
    sent = a.orders.get("enviada", 0)
    value = str(sent) if sent else str(sum(a.orders.values()))
    others = [f"{v} {k}" for k, v in sorted(a.orders.items()) if k != "enviada"]
    caption = "enviadas" if sent else "órdenes"
    if others and sent:
        caption += " · " + ", ".join(others)
    if a.retried:
        caption += f" · {a.retried} reintentos"
    return value, caption


def holdings(a: AccountView) -> str:
    """Cuántas posiciones hay («» sin ninguna): el número grande es la caja, no el patrimonio
    (el patrimonio valorado sale en la línea del último plan). Va en su propia línea, debajo: junto
    al número, en el móvil, se partía a media frase (resumen del 2026-12-10)."""
    if not a.positions:
        return ""
    return f"y {a.positions} " + ("posición" if a.positions == 1 else "posiciones")


def account_card(a: AccountView, period: str = "hoy") -> str:
    trades = ("⏳", "ejecuciones: pendientes del extracto") if a.fills_pending else (
        str(a.trades), "operaciones")  # fmt: skip
    chips = (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="4" border="0" '
        'style="margin-top:12px;"><tr>'
        + _chip(f"{short_eur(a.contributed)} €", "aportado")
        + _chip(*trades)
        + _chip(*_orders_chip(a, period))
        + "</tr></table>"
    )
    plan = (f'<div style="font-size:13px;color:#5F6368;margin-top:12px;">🗓️ '
            f"{escape(a.plan_short)}</div>") if a.plan_short else ""  # fmt: skip
    return _card(
        f'<div style="font-size:13px;color:#5F6368;font-weight:600;">{escape(label(a.account))}'
        "</div>"
        f'<div style="font-size:32px;font-weight:700;margin-top:4px;color:#202124;">'
        f'{es(a.cash)} €<span style="font-size:14px;font-weight:400;color:#5F6368;'
        'white-space:nowrap;"> en caja</span></div>'
        + (
            f'<div style="font-size:14px;color:#5F6368;">{escape(pos)}</div>'
            if (pos := holdings(a))
            else ""
        )
        + f"{chips}{plan}"
    )


SEVERITY = {"urgente": 0, "aviso": 1, "info": 2}


def alert_rows(alerts: Sequence[AlertView]) -> str:
    """Las urgentes primero (en orden de hora dentro de cada nivel) y como mucho MAX_ALERTS: un
    día con muchas alertas no debe esconder la importante al final del correo."""
    if not alerts:
        return ""
    ranked = sorted(enumerate(alerts), key=lambda t: (SEVERITY.get(t[1].level, 3), t[0]))
    shown = [x for _, x in ranked[:MAX_ALERTS]]
    rows = []
    for x in shown:
        color, tag = LEVELS.get(x.level, LEVELS["info"])
        rows.append(
            f'<tr><td style="padding:12px 0 12px 14px;border-left:4px solid {color};">'
            f'<span style="display:inline-block;background:{color};color:#FFFFFF;font-size:11px;'
            f'font-weight:700;letter-spacing:.5px;padding:2px 8px;border-radius:10px;">{tag}</span>'
            f'<span style="font-size:12px;color:#5F6368;"> &nbsp;{escape(x.at)} · '
            f"{escape(label(x.account))}</span>"
            f'<div style="font-size:14px;font-weight:600;color:#202124;margin-top:6px;'
            f'line-height:1.4;">{escape(guide(x.kind).what)}</div>'
            f'<div style="font-size:13px;color:#3C4043;margin-top:2px;line-height:1.4;">'
            f"{escape(brief(x.message))}</div></td></tr>"
        )
    spacer = '<tr><td style="height:8px;font-size:0;">&nbsp;</td></tr>'
    rest = len(alerts) - len(shown)
    more = (f'<div style="font-size:13px;color:#5F6368;margin-top:10px;">… y {rest} más '
            "(todas, en la versión de texto de este correo y en Dagster)</div>"
            if rest else "")  # fmt: skip
    return _card(
        f'<div style="font-size:15px;font-weight:700;margin-bottom:6px;">Alertas ({len(alerts)})'
        '</div><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'border="0">{spacer.join(rows)}</table>{more}'
    )


def _footer(text: str) -> str:
    return _row(
        f'<div style="font-size:12px;color:#80868B;text-align:center;line-height:1.5;">'
        f"{escape(text)}</div>",
        "6px 8px 0 8px",
    )


FOOTER = "Paper trading · el detalle completo, en Dagster y en el registro de alertas."


def digest_html(kicker: str, title: str, accounts: Sequence[AccountView],
                alerts: Sequence[AlertView], period: str = "hoy") -> str:  # fmt: skip
    cards = "".join(account_card(a, period) for a in accounts) or _card(
        '<div style="color:#5F6368;">Sin cuentas con movimientos.</div>')  # fmt: skip
    head = status(alerts)[2]
    return _page(_header(kicker, title) + _band(alerts) + cards + alert_rows(alerts)
                 + todo_card(alerts, ("urgente", "aviso")) + _footer(FOOTER),
                 f"{head} · {title}")  # fmt: skip


def kinds_by_severity(alerts: Sequence[AlertView], levels: Sequence[str] = ("urgente", "aviso",
                      "info")) -> list[str]:  # fmt: skip
    """Los tipos de alerta presentes, sin repetir, los más graves primero."""
    ranked = sorted(enumerate(alerts), key=lambda t: (SEVERITY.get(t[1].level, 3), t[0]))
    out: list[str] = []
    for _, x in ranked:
        if x.level in levels and x.kind not in out:
            out.append(x.kind)
    return out


def todo_card(alerts: Sequence[AlertView], levels: Sequence[str] = ("urgente", "aviso",
              "info")) -> str:  # fmt: skip
    """«Qué hacer», un apartado por tipo de alerta (antes, un texto genérico igual para todas)."""
    kinds = kinds_by_severity(alerts, levels)
    if not kinds:
        return ""
    items = "".join(
        f'<div style="margin-top:10px;"><div style="font-size:14px;font-weight:600;'
        f'color:#202124;">{escape(guide(k).what)}</div><div style="font-size:14px;'
        f'color:#202124;line-height:1.5;margin-top:2px;">{escape(guide(k).todo)}</div></div>'
        for k in kinds
    )
    return _card(f'<div style="font-size:15px;font-weight:700;">Qué hacer</div>{items}')


def urgent_html(alerts: Sequence[AlertView]) -> str:
    return _page(_header("INVERSIÓN · AVISO URGENTE", "Hay que mirar algo") + _band(alerts)
                 + alert_rows(alerts) + todo_card(alerts) + _footer(FOOTER),
                 status(alerts)[2])  # fmt: skip
