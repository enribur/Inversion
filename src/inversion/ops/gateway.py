"""Aviso temprano de IB Gateway caído (2026-12-10).

El envío a IBKR sale a las 11:00 y necesita IB Gateway con la sesión iniciada por el titular (con
2FA: el sistema nunca la abre). El 2026-12-10 el Gateway se había cerrado solo a las 23:45 de la
víspera y el aviso llegó a las 11:00, con el envío ya fallido. Esta comprobación, a las 10:05 de
cada sesión, se conecta en solo lectura (con otro número de cliente: no choca con el envío ni con
un relanzamiento manual), mira que haya una cuenta con la sesión confirmada y se desconecta. Si
no, deja una alerta urgente (sale por correo en menos de 10 minutos): el titular tiene casi una
hora para volver a abrir sesión. No envía, no consulta órdenes y no toca el libro.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from inversion.broker.ibkr import IbkrConfig, connect, load_ibkr_config
from inversion.calendar.exchanges import is_session, nth_session_after
from inversion.guard import killswitch as K
from inversion.runtime.submit import BrokerDown

MAD = ZoneInfo("Europe/Madrid")
CLIENT_OFFSET = 50  # número de cliente propio: el envío usa el de config/ibkr.yaml


def probe(cfg: IbkrConfig) -> None:
    """Conexión de solo lectura: falla con `BrokerDown` si el Gateway no responde o no tiene la
    sesión confirmada (sin cuenta)."""
    ib = connect(replace(cfg, client_id=cfg.client_id + CLIENT_OFFSET), readonly=True)
    try:
        if not ib.isConnected():
            raise BrokerDown("IB Gateway sin conexión o sin sesión iniciada (2FA pendiente)")
        if not list(ib.managedAccounts()):
            raise BrokerDown("IB Gateway sin cuenta: sesión sin confirmar")
    finally:
        ib.disconnect()


def _account(engine: sa.Engine, cfg: IbkrConfig, now: datetime) -> str:
    from inversion.runtime import ibkr_drill as D
    from inversion.runtime.ibkr_paper import ACCOUNT

    return D.account_of(cfg) if D.active(engine, cfg, now) else ACCOUNT


def check(engine: sa.Engine, now: datetime,
          probe: Callable[[IbkrConfig], Any] = probe,
          cfg: IbkrConfig | None = None) -> str:  # fmt: skip
    today = now.astimezone(UTC).date()
    if not is_session(today):
        return f"{today}: sin sesión"
    cfg = cfg or load_ibkr_config()
    try:
        probe(cfg)
    except BrokerDown as err:
        hour = now.astimezone(MAD).strftime("%H:%M")
        msg = (f"IB Gateway no responde a las {hour} ({err}): abre sesión antes del envío de "
               "las 11:00; si no, el envío de hoy no sale")  # fmt: skip
        with engine.begin() as conn:
            K.raise_alert(conn, _account(engine, cfg, now), "urgente", "broker_caido", msg, now)
        return msg
    return "IB Gateway con sesión iniciada"


TOKEN_EXPIRY_ENV = "IBKR_FLEX_TOKEN_CADUCA"  # fecha (aaaa-mm-dd) en .env; no es secreta
TOKEN_NOTICE_DAYS = 30


def token_expiry(today: date, env: dict[str, str] | None = None) -> str | None:
    """Aviso si el token del Flex caduca en `TOKEN_NOTICE_DAYS` días o menos (sin token no hay
    extractos y el sistema deja de decidir). Sin la fecha en `.env`, lo recuerda también."""
    raw = (env if env is not None else os.environ).get(TOKEN_EXPIRY_ENV, "").strip()
    if not raw:
        return (f"falta {TOKEN_EXPIRY_ENV} en .env (fecha de caducidad del token del Flex, "
                "aaaa-mm-dd): sin ella no se puede avisar antes de que caduque")  # fmt: skip
    try:
        when = date.fromisoformat(raw)
    except ValueError:
        return f"{TOKEN_EXPIRY_ENV} ilegible ({raw!r}): use aaaa-mm-dd"
    left = (when - today).days
    if left <= TOKEN_NOTICE_DAYS:
        return (
            f"el token del Flex caduca el {when:%d-%m-%Y} ({left} días): renuévalo en el "
            "Portal de IBKR (Informes → Flex Web Service) y cambia IBKR_FLEX_TOKEN en .env"
        )
    return None


def weekly(engine: sa.Engine, now: datetime,
           probe: Callable[[IbkrConfig], Any] = probe,
           cfg: IbkrConfig | None = None, env: dict[str, str] | None = None) -> str:  # fmt: skip
    """El domingo por la tarde: ¿tiene IB Gateway la sesión iniciada para el lunes? IBKR exige
    volver a iniciarla una vez por semana y el reinicio automático del fin de semana puede no
    conservarla (sábado 2026-12-12); a las 10:05 del lunes queda menos de una hora. Y la
    caducidad del token del Flex. Solo lectura, como `check`."""
    cfg = cfg or load_ibkr_config()
    out = []
    nxt = nth_session_after(now.astimezone(UTC).date(), 1)
    try:
        probe(cfg)
        out.append("IB Gateway con sesión iniciada")
    except BrokerDown as err:
        msg = (f"IB Gateway sin sesión ({err}): inicia sesión antes de la próxima sesión, el "
               f"{nxt:%d-%m-%Y} a las 10:05")  # fmt: skip
        with engine.begin() as conn:
            K.raise_alert(conn, _account(engine, cfg, now), "urgente", "broker_caido", msg, now)
        out.append(msg)
    if why := token_expiry(now.astimezone(MAD).date(), env):
        with engine.begin() as conn:
            K.raise_alert_once(conn, _account(engine, cfg, now), "urgente", "flex_token", why, now,
                               within=timedelta(days=6))  # fmt: skip
        out.append(why)
    return "; ".join(out)
