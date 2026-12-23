"""Simulacro de recuperación completa (hito 3.5, plan_fase3 §0.1).

La prueba semanal (`backup.restore_test`) solo compara recuentos de filas. Este simulacro comprueba
que con la copia se puede **volver a operar**:

1. Restaura la última copia (verificada por su sha256) en una base NUEVA y aparte
   (`inversion_simulacro`), con los pasos de TimescaleDB, y compara los recuentos.
2. Lleva la base restaurada al esquema del código (`alembic upgrade head`): una copia hecha antes
   de una migración no sirve tal cual al código nuevo (lo encontró el primer simulacro, 2026-12-17).
3. Sobre esa base corre la mañana de las dos cuentas para la sesión anterior a hoy, igual que en
   producción pero **sin red**: la sombra no sale nunca; la cuenta paper toma los extractos Flex de
   una COPIA temporal del archivo (no los descarga, no escribe en el archivo de producción, no se
   conecta a IB Gateway). Si el simulacro de órdenes de la Fase 2 estuviera activo, no corre.
4. Compara con producción: la decisión del día de cada cuenta (escalón, objetivos, abstención,
   vetos), el libro (caja y posiciones) y la conciliación de la cuenta paper (que no congele).
5. Borra la base del simulacro (nunca la de producción) y devuelve el informe con los tiempos.

Las alertas que la mañana escriba van a la base del simulacro: ni correos ni avisos reales.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.engine import make_url

from inversion.backtest.config import load_tax
from inversion.broker import flex as F
from inversion.broker.ibkr import load_ibkr_config
from inversion.calendar.exchanges import is_session, previous_session
from inversion.core.config import REPO_ROOT
from inversion.db.schema import alert, risk_decision
from inversion.guard import killswitch as K
from inversion.ops.backup import Runner, drop_database, latest_manifest, restore_into
from inversion.portfolio.ledger import load, replay
from inversion.runtime import ibkr_paper as IB
from inversion.runtime import shadow as SH
from inversion.runtime.submit import BrokerDown

MADRID = ZoneInfo("Europe/Madrid")

SCRATCH = "inversion_simulacro"
ACCOUNTS = (SH.ACCOUNT, IB.ACCOUNT)
FIELDS = ("step", "targets", "emergency", "abstain", "vetoes")
TOL_EUR = 0.005


class OrderDrillActive(RuntimeError):
    """El simulacro de órdenes usa el bróker: el de recuperación se omite (no es un fallo).
    Revisión 2026-12-23: antes saltaba como fallo y daba una alerta urgente falsa cada miércoles
    mientras duraba el repaso."""


def offline_fetch(root: Path) -> Callable[[date], bytes]:
    """Extracto Flex de una sesión tomado del archivo copiado: nunca descarga."""

    def fetch(day: date) -> bytes:
        path = root / f"{day.isoformat()}.xml"
        if not path.is_file():
            raise BrokerDown(f"simulacro sin red: no hay extracto archivado del {day}")
        return path.read_bytes()

    return fetch


def schema_version(engine: sa.Engine) -> str:
    with engine.connect() as conn:
        return str(conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one())


def migrate(url: str) -> None:
    """`alembic upgrade head` sobre la base del simulacro (nunca sobre la de producción)."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")


def decision(engine: sa.Engine, account: str, day: date) -> dict[str, Any] | None:
    """La última decisión de `account` para `day` (la que rige)."""
    q = (
        sa.select(*(risk_decision.c[f] for f in FIELDS))
        .where(risk_decision.c.account == account, risk_decision.c.day == day)
        .order_by(risk_decision.c.id.desc())
        .limit(1)
    )
    with engine.connect() as conn:
        row = conn.execute(q).mappings().first()
    return None if row is None else dict(row)


def book(engine: sa.Engine, account: str) -> tuple[float, dict[str, float]]:
    """Caja y posiciones del libro con todo lo conocido hasta hoy."""
    with engine.connect() as conn:
        events = load(conn, account, datetime.now(UTC))
    state = replay(events, load_tax())
    return round(state.cash, 2), {str(k): float(v) for k, v in state.positions().items() if v}


def same_decision(a: dict[str, Any] | None, b: dict[str, Any] | None) -> bool:
    if a is None or b is None:
        return False
    for f in FIELDS:
        x, y = a[f], b[f]
        if f == "targets":
            if set(x) != set(y) or any(abs(float(x[k]) - float(y[k])) > 1e-9 for k in x):
                return False
        elif f == "vetoes":
            if list(x or []) != list(y or []):
                return False
        elif x != y:
            return False
    return True


def drill(
    admin: sa.Engine,
    url: str,
    archive_root: Path,
    now: datetime | None = None,
    *,
    backup_root: str | Path | None = None,
    run: Runner = subprocess.run,
    scratch: str = SCRATCH,
    keep: bool = False,
) -> dict[str, Any]:
    """Simulacro completo. `admin` y `url` son los de producción (solo se leen); todo lo que se
    escribe va a `scratch`."""
    now = now or datetime.now(UTC)
    today = now.astimezone(UTC).date()
    if not is_session(today):
        raise RuntimeError(f"{today} no es sesión: el simulacro repite una mañana de sesión")
    if scratch == (make_url(url).database or ""):
        raise ValueError("la base del simulacro no puede ser la de producción")
    cfg = load_ibkr_config()
    from inversion.runtime import ibkr_drill as D

    if D.active(admin, cfg, now):  # programado (ronda 2 con fecha futura) o terminado: no estorba
        raise OrderDrillActive("el simulacro de órdenes está activo: la mañana usaría el bróker")
    day = previous_session(today)
    report: dict[str, Any] = {"hoy": today.isoformat(), "sesion": day.isoformat()}
    t0 = time.monotonic()
    man = latest_manifest(backup_root)
    report["copia"] = man["dump"]
    # Revisión 3.5 (I2): la copia debe ser la de esta madrugada, anterior a la mañana de hoy; una
    # copia vieja o hecha después de la mañana no prueba nada.
    madrid_today = now.astimezone(MADRID).date()
    report["copia_de_hoy"] = man.get("day") == madrid_today.isoformat()
    try:
        counts = restore_into(admin, url, man, scratch, run)
        report["restauracion_s"] = round(time.monotonic() - t0, 1)
        bad = {t: (n, counts.get(t)) for t, n in man["counts"].items() if counts.get(t) != n}
        report["recuentos"] = "coinciden" if not bad else f"distintos: {bad}"
        eng = sa.create_engine(make_url(url).set(database=scratch))
        try:
            before = schema_version(eng)
            migrate(make_url(url).set(database=scratch).render_as_string(hide_password=False))
            report["esquema"] = f"{before} → {schema_version(eng)}"
            # Si la copia ya tiene la decisión de `day`, la mañana no decide nada y todo
            # «coincide» por construcción.
            report["ya_decidido_en_copia"] = {
                a: decision(eng, a, day) is not None for a in ACCOUNTS
            }
            report.update(_mornings(admin, eng, archive_root, now, day))
        finally:
            eng.dispose()
    finally:
        if not keep:
            drop_database(admin, scratch)
    report["duracion_s"] = round(time.monotonic() - t0, 1)
    checks = [report["recuentos"] == "coinciden", report["copia_de_hoy"]]
    checks += [not v for v in report["ya_decidido_en_copia"].values()]
    checks.append(report["manana"][IB.ACCOUNT].startswith("Imported("))
    checks += [v["coincide"] for v in report["decisiones"].values()]
    checks += [v["coincide"] for v in report["libros"].values()]
    checks += [not report["congelada"][a] or report["congelada_produccion"][a] for a in ACCOUNTS]
    report["superado"] = all(checks)
    return report


def _mornings(
    prod: sa.Engine, eng: sa.Engine, archive_root: Path, now: datetime, day: date
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    t1 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="simulacro-flex-") as tmp:
        copy = Path(tmp) / "ibkr_flex"
        if archive_root.is_dir():
            shutil.copytree(archive_root, copy)
        else:
            copy.mkdir()
        out["manana"] = {
            SH.ACCOUNT: repr(SH.morning(eng, now)),
            IB.ACCOUNT: repr(
                IB.morning(
                    eng, now, fetch=offline_fetch(copy), archive=F.FlexArchive(copy), last_try=False
                )
            ),
        }
    out["manana_s"] = round(time.monotonic() - t1, 1)
    out["decisiones"], out["libros"] = {}, {}
    out["congelada"], out["congelada_produccion"] = {}, {}
    for a in ACCOUNTS:
        p, s = decision(prod, a, day), decision(eng, a, day)
        out["decisiones"][a] = {"produccion": p, "simulacro": s, "coincide": same_decision(p, s)}
        bp, bs = book(prod, a), book(eng, a)
        same = (
            abs(bp[0] - bs[0]) <= TOL_EUR
            and bp[1].keys() == bs[1].keys()
            and all(abs(bp[1][k] - bs[1][k]) < 1e-9 for k in bp[1])
        )
        out["libros"][a] = {"produccion": bp, "simulacro": bs, "coincide": same}
        with eng.connect() as conn:
            out["congelada"][a] = K.frozen(conn, a)
        with prod.connect() as conn:
            out["congelada_produccion"][a] = K.frozen(conn, a)
    with eng.connect() as conn:
        rows = conn.execute(
            sa.select(alert.c.account, alert.c.level, alert.c.kind, alert.c.message).where(
                alert.c.at >= now
            )
        ).all()
    out["alertas_simulacro"] = [f"{r.account} {r.level} {r.kind}: {r.message}" for r in rows]
    return out


def lines(report: dict[str, Any]) -> list[str]:
    r = report
    out = [
        f"Simulacro de recuperación: {'SUPERADO' if r['superado'] else 'NO SUPERADO'}",
        f"Copia {r['copia']} · restauración {r.get('restauracion_s')} s · mañana "
        f"{r.get('manana_s')} s · total {r['duracion_s']} s · recuentos {r['recuentos']}",
        f"Esquema de la copia → código: {r.get('esquema')}",
        f"Sesión repetida: {r['sesion']} (mañana del {r['hoy']})",
        f"Copia de esta madrugada: {'sí' if r.get('copia_de_hoy') else 'NO'} · decisión ya en la "
        f"copia: {r.get('ya_decidido_en_copia')}",
    ]
    for a in ACCOUNTS:
        d, b = r["decisiones"][a], r["libros"][a]
        out.append(f"{a}: mañana {r['manana'][a]}")
        out.append(
            f"  decisión {'coincide' if d['coincide'] else 'DIFIERE'}: "
            f"simulacro {d['simulacro']} · producción {d['produccion']}"
        )
        out.append(
            f"  libro {'coincide' if b['coincide'] else 'DIFIERE'}: caja "
            f"{b['simulacro'][0]:.2f} € (producción {b['produccion'][0]:.2f} €), "
            f"{len(b['simulacro'][1])} posiciones"
        )
        out.append(
            f"  congelada: simulacro {r['congelada'][a]} · producción "
            f"{r['congelada_produccion'][a]}"
        )
    if r["alertas_simulacro"]:
        out.append("Alertas escritas en la base del simulacro:")
        out += [f"  {x}" for x in r["alertas_simulacro"]]
    return out


def main() -> int:
    import os

    url = os.environ["INVERSION_DATABASE_URL"]
    admin = sa.create_engine(url)
    try:
        rep = drill(admin, url, F.default_archive().root)
    finally:
        admin.dispose()
    print("\n".join(lines(rep)))
    return 0 if rep["superado"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
