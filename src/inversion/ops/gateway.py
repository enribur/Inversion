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

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from inversion.broker.ibkr import IbkrConfig, connect, load_ibkr_config
from inversion.calendar.exchanges import is_session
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


def _account(engine: sa.Engine, cfg: IbkrConfig) -> str:
    from inversion.runtime import ibkr_drill as D
    from inversion.runtime.ibkr_paper import ACCOUNT

    return D.ACCOUNT if D.active(engine, cfg) else ACCOUNT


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
            K.raise_alert(conn, _account(engine, cfg), "urgente", "broker_caido", msg, now)
        return msg
    return "IB Gateway con sesión iniciada"
