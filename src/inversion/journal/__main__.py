"""Diario de decisiones desde la línea de órdenes (hito 3.1).

    uv run python -m inversion.journal ver --cuenta ibkr_paper --dias 7
    uv run python -m inversion.journal reconstruir --cuenta ibkr_paper
    uv run python -m inversion.journal registrar --tipo config --fecha 2026-12-16T18:00+01:00 \\
        --resumen "..." --motivo "..." --ref 43a066a

`registrar` apunta una decisión del TITULAR (la toma él; Claude solo la apunta cuando él la ha
dado por escrito). Solo altas: una corrección es otra decisión que lo dice.
"""

from __future__ import annotations

import argparse
import os
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from inversion.journal.reconstruct import reconstruct_all
from inversion.journal.record import record_human
from inversion.journal.view import entries
from inversion.risk.system import load_system

MAD = ZoneInfo("Europe/Madrid")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="inversion.journal")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("ver")
    v.add_argument("--cuenta")
    v.add_argument("--dias", type=int, default=7)
    v.add_argument("--sin-diarias", action="store_true")
    r = sub.add_parser("reconstruir")
    r.add_argument("--cuenta", required=True)
    g = sub.add_parser("registrar")
    g.add_argument("--tipo", required=True)
    g.add_argument("--fecha", required=True, help="ISO con zona, p. ej. 2026-12-16T18:00+01:00")
    g.add_argument("--resumen", required=True)
    g.add_argument("--motivo", required=True)
    g.add_argument("--cuenta")
    g.add_argument("--ref")
    g.add_argument("--apunta", default="claude")
    a = ap.parse_args(argv)
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    if a.cmd == "ver":
        start = datetime.now(UTC) - timedelta(days=a.dias)
        with engine.connect() as conn:
            for e in entries(conn, a.cuenta, start, daily=not a.sin_diarias):
                when = e.at.astimezone(MAD)
                print(f"{when:%Y-%m-%d %H:%M} [{e.account or '-'}] {e.title} — {e.detail}")
    elif a.cmd == "reconstruir":
        with engine.connect() as conn:
            checks = reconstruct_all(conn, a.cuenta, load_system())
        for c in checks:
            print(f"{c.day} decisión {c.decision_id}: {c.status} — {c.detail}")
        return 1 if any(c.status == "difiere" for c in checks) else 0
    else:
        with engine.begin() as conn:
            n = record_human(
                conn,
                at=datetime.fromisoformat(a.fecha),
                kind=a.tipo,
                summary=a.resumen,
                reason=a.motivo,
                account=a.cuenta,
                ref=a.ref,
                recorded_by=a.apunta,
            )
        print(f"decisión del titular apuntada: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
