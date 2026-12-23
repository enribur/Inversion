"""Operación diaria en Dagster (hito 2.6): horarios en días laborables, hora de Madrid.

- sombra_manana (07:30 L-V): cierra la sesión anterior (ejecuciones, aportaciones) y decide el
  plan; señal de vida.
- sombra_envio (11:00 L-V): envía el plan por el circuito real (antes de la subasta de cierre).
- ibkr_manana (cada media hora de 07:00 a 10:30 L-V) e ibkr_envio (11:00 L-V): lo mismo con la
  cuenta paper de IBKR (extracto Flex e IB Gateway); en pausa hasta que el titular configure Flex.
- ibkr_gateway (10:05 L-V): comprueba que IB Gateway tiene la sesión iniciada; si no, alerta
  urgente a tiempo de abrirla antes del envío de las 11:00 (ops.gateway).
- avisos_urgentes (cada 10 min): email de las alertas urgentes nuevas.
- resumen_diario (21:00 L-V) y resumen_mensual (día 1, 08:00): emails.
- informe_mensual (día 1, 08:30): evaluación del mes y, al cerrar trimestre, del trimestre (3.2).
- salud (06:00) y calidad_datos (06:15 L-V): espacio en disco y MLflow; controles de calidad de
  datos con aviso si bloquean un dato de las ETFs del sistema (hito 3.0).
- copia_seguridad (03:30): base de datos, raw y MLflow al disco externo.
- prueba_restauracion (domingo 05:00): restaura la última copia en una base temporal.

Los datos de EODHD (23:00 L-V, 2-3 h) llegan antes de `sombra_manana`; si no, el Risk Engine se
abstiene por datos atrasados. Cualquier fallo de un trabajo crea una alerta urgente (sensor) y
avisa a la señal de vida externa con `/fail`.
"""

import os
from datetime import UTC, datetime, timedelta
from typing import Any

import dagster as dg

from inversion.broker import flex as F
from inversion.calendar.exchanges import is_session
from inversion.core.config import data_dir
from inversion.guard import killswitch as K
from inversion.ops import data_quality as DQ
from inversion.ops import gateway as GW
from inversion.ops import health as HL
from inversion.ops import heartbeat as H
from inversion.ops import notify as N
from inversion.ops import recovery_drill as RD
from inversion.ops.backup import backup, restore_test
from inversion.runtime import ibkr_paper as IB
from inversion.runtime import shadow as SH

TZ = "Europe/Madrid"


def _engine(context: dg.OpExecutionContext):  # type: ignore[no-untyped-def]
    from inversion.orchestration.definitions import _engine as eng

    return eng("INVERSION_DATABASE_URL")


@dg.op
def op_sombra_manana(context: dg.OpExecutionContext) -> None:
    out = SH.morning(_engine(context), datetime.now(UTC))
    context.log.info(f"mañana: {out}")
    context.log.info(f"señal de vida: {H.ping('ok')}")


@dg.op
def op_sombra_envio(context: dg.OpExecutionContext) -> None:
    out = SH.submit_window(_engine(context), datetime.now(UTC))
    context.log.info(f"envío: {out}")


@dg.op
def op_ibkr_manana(context: dg.OpExecutionContext) -> None:
    now = datetime.now(UTC)
    local = now.astimezone(N.MAD)
    out = IB.morning(_engine(context), now, last_try=(local.hour, local.minute) >= (10, 30))
    context.log.info(f"IBKR mañana: {out}")


@dg.op
def op_ibkr_envio(context: dg.OpExecutionContext) -> None:
    out = IB.submit_window(_engine(context), datetime.now(UTC))
    context.log.info(f"IBKR envío: {out}")


@dg.op
def op_ibkr_gateway(context: dg.OpExecutionContext) -> None:
    context.log.info(f"IB Gateway: {GW.check(_engine(context), datetime.now(UTC))}")


@dg.op
def op_ibkr_semana(context: dg.OpExecutionContext) -> None:
    context.log.info(f"IB Gateway (semana): {GW.weekly(_engine(context), datetime.now(UTC))}")


@dg.op
def op_calidad_datos(context: dg.OpExecutionContext) -> None:
    context.log.info(f"calidad: {DQ.run(_engine(context), datetime.now(UTC))}")


@dg.op
def op_salud(context: dg.OpExecutionContext) -> None:
    context.log.info(f"salud: {HL.check(_engine(context), datetime.now(UTC))}")


@dg.op
def op_avisos_urgentes(context: dg.OpExecutionContext) -> None:
    n = N.dispatch_urgent(_engine(context), N.SmtpMailer.from_env(), datetime.now(UTC))
    context.log.info(f"avisos urgentes enviados: {n}")


@dg.op
def op_resumen_diario(context: dg.OpExecutionContext) -> None:
    now = datetime.now(UTC)
    day = now.astimezone(N.MAD).date()
    context.log.info(
        f"resumen: {N.daily_digest(_engine(context), N.SmtpMailer.from_env(), day, now)}"
    )


@dg.op
def op_resumen_mensual(context: dg.OpExecutionContext) -> None:
    now = datetime.now(UTC)
    last_month = now.astimezone(N.MAD).date().replace(day=1) - timedelta(days=1)
    sent = N.monthly_digest(_engine(context), N.SmtpMailer.from_env(), last_month, now)
    context.log.info(f"resumen mensual: {sent}")


@dg.op
def op_informe_mensual(context: dg.OpExecutionContext) -> None:
    from inversion.evaluation.render import send_report

    now = datetime.now(UTC)
    last_month = now.astimezone(N.MAD).date().replace(day=1) - timedelta(days=1)
    sent = send_report(_engine(context), N.SmtpMailer.from_env(), last_month, now)
    context.log.info(f"informes de evaluación enviados: {sent or 'ninguno (ya enviados)'}")


@dg.op
def op_noticias(context: dg.OpExecutionContext) -> None:
    """Noticias para el panel (solo las lee el titular). Nunca falla el trabajo: un fallo de las
    noticias no debe dar una alerta urgente; se anota en el registro de Dagster."""
    from inversion.providers import news as NW

    try:
        items, errors = NW.fetch_all(os.environ.get("EODHD_API_KEY"))
        with _engine(context).begin() as conn:
            n = NW.store(conn, items, datetime.now(UTC))
        context.log.info(f"noticias: {len(items)} leídas, {n} nuevas")
        for e in errors:
            context.log.warning(f"noticias: {e}")
    except Exception as e:
        context.log.warning(f"noticias: sin actualizar ({type(e).__name__})")


@dg.op
def op_copia_seguridad(context: dg.OpExecutionContext) -> None:
    url = os.environ["INVERSION_DATABASE_URL"]
    dirs = [("raw", data_dir() / "raw"), ("mlflow", data_dir() / "mlflow")]
    res = backup(_engine(context), url, datetime.now(UTC).astimezone(N.MAD).date(), dirs)
    context.log.info(f"copia: {res.dump.name} sha256 {res.sha256[:12]} recuentos {res.counts} "
                     f"raw {res.raw_files} ficheros ({res.linked} enlazados)")  # fmt: skip


@dg.op
def op_prueba_restauracion(context: dg.OpExecutionContext) -> None:
    out = restore_test(_engine(context), os.environ["INVERSION_DATABASE_URL"])
    context.log.info(f"restauración correcta: {out}")


@dg.op
def op_simulacro_recuperacion(context: dg.OpExecutionContext) -> None:
    """Hito 3.5: restaurar la última copia en una base aparte, migrarla y repetir sin red la mañana
    de las dos cuentas; falla (y alerta) si la decisión, el libro o la conciliación no coinciden."""
    now = datetime.now(UTC)
    if not is_session(now.date()):
        context.log.info(f"{now.date()}: sin sesión; el simulacro repite una mañana de sesión")
        return
    try:
        rep = RD.drill(_engine(context), os.environ["INVERSION_DATABASE_URL"],
                       F.default_archive().root, now)  # fmt: skip
    except RD.OrderDrillActive as err:  # omitido, sin alerta: vuelve el miércoles siguiente
        context.log.info(f"simulacro de recuperación omitido: {err}")
        return
    for line in RD.lines(rep):
        context.log.info(line)
    if not rep["superado"]:
        raise RuntimeError("simulacro de recuperación no superado: " + RD.lines(rep)[0])


JOBS = {
    "sombra_manana": (op_sombra_manana, "30 7 * * 1-5"),
    "sombra_envio": (op_sombra_envio, "0 11 * * 1-5"),
    # IBKR genera el extracto Flex de madrugada: se intenta cada media hora hasta las 10:30.
    "ibkr_manana": (op_ibkr_manana, "*/30 7-10 * * 1-5"),
    "ibkr_envio": (op_ibkr_envio, "0 11 * * 1-5"),
    # A las 10:05 (después del intento de las 10:00 de la mañana): casi una hora para abrir sesión.
    "ibkr_gateway": (op_ibkr_gateway, "5 10 * * 1-5"),
    "ibkr_semana": (op_ibkr_semana, "0 19 * * 0"),  # domingo: sesión del Gateway y token
    # Después de EODHD (23:00, 2-3 h) y antes de la mañana de IBKR (07:00); unos 4 minutos.
    "calidad_datos": (op_calidad_datos, "15 6 * * 1-5"),
    "salud": (op_salud, "0 6 * * *"),  # disco y MLflow
    "avisos_urgentes": (op_avisos_urgentes, "*/10 * * * *"),
    "resumen_diario": (op_resumen_diario, "0 21 * * 1-5"),
    "resumen_mensual": (op_resumen_mensual, "0 8 1 * *"),
    # Evaluación del mes (y del trimestre en enero, abril, julio y octubre): hito 3.2.
    "informe_mensual": (op_informe_mensual, "30 8 1 * *"),
    "noticias": (op_noticias, "20 7-23/2 * * *"),  # cada 2 h; ≈ 9 consultas a EODHD por vez
    "copia_seguridad": (op_copia_seguridad, "30 3 * * *"),
    "prueba_restauracion": (op_prueba_restauracion, "0 5 * * 0"),
    # Hito 3.5: después de la mañana de las dos cuentas (unos 2 minutos, base aparte).
    "simulacro_recuperacion": (op_simulacro_recuperacion, "30 12 * * 3"),
}


def _job_of(name: str, op: dg.OpDefinition) -> dg.JobDefinition:
    # Los trabajos de un mismo bróker, de uno en uno (límite por etiqueta en dagster.yaml; además,
    # bloqueo en la base de datos: runtime.ibkr_paper.exclusive). Auditoría 2026-12-08, O2.
    tags = {"inversion/operacion": "2.6"}
    if name.startswith("ibkr_"):
        tags["inversion/broker"] = "ibkr"
    elif name.startswith("sombra_"):
        tags["inversion/broker"] = "sombra"

    @dg.job(name=name, tags=tags)
    def _job() -> None:
        op()

    return _job


def build_jobs() -> list[dg.JobDefinition]:
    return [_job_of(name, op) for name, (op, _cron) in JOBS.items()]


MAIL = ("avisos_urgentes", "resumen_diario", "resumen_mensual", "informe_mensual")
BACKUP = ("copia_seguridad", "prueba_restauracion", "simulacro_recuperacion")
IBKR = ("ibkr_manana", "ibkr_envio", "ibkr_gateway", "ibkr_semana")


def paused() -> set[str]:
    """Horarios en pausa por falta de configuración (si no, fallarían una y otra vez y cada fallo
    sería otra alerta): el correo sin SMTP y las copias sin disco definido."""
    out: set[str] = set()
    try:
        N.SmtpMailer.from_env()
    except N.NotConfigured:
        out |= set(MAIL)
    if not os.environ.get("INVERSION_BACKUP_DIR"):
        out |= set(BACKUP)
    if not (os.environ.get("IBKR_FLEX_TOKEN") and os.environ.get("IBKR_FLEX_QUERY")):
        out |= set(IBKR)
    return out


def build_schedules(jobs: list[dg.JobDefinition]) -> list[dg.ScheduleDefinition]:
    by, off = {j.name: j for j in jobs}, paused()
    return [dg.ScheduleDefinition(
        name=f"{n}_horario", job=by[n], cron_schedule=cron, execution_timezone=TZ,
        default_status=dg.DefaultScheduleStatus.STOPPED if n in off
        else dg.DefaultScheduleStatus.RUNNING) for n, (_op, cron) in JOBS.items()]  # fmt: skip


@dg.run_failure_sensor(name="fallo_de_trabajo", default_status=dg.DefaultSensorStatus.RUNNING,
                       monitor_all_code_locations=False)  # fmt: skip
def fallo_de_trabajo(context: dg.RunFailureSensorContext) -> None:
    """Un trabajo falló: alerta urgente (sale por email) y `/fail` a la señal de vida externa (por
    si el fallo es el propio correo)."""
    run = context.dagster_run
    msg = f"falló el trabajo {run.job_name} (ejecución {run.run_id[:8]}): " + (
        context.failure_event.message or "sin detalle")[:500]  # fmt: skip
    report_failure(msg, context.log)


def report_failure(msg: str, log: Any) -> None:
    """Primero la señal externa (`/fail`): si el fallo es la propia base de datos, la alerta no
    se puede escribir y la señal tiene que salir igual (segunda revisión independiente
    2026-12-16, 4); después, la alerta urgente (sale por email)."""
    from inversion.orchestration.definitions import _engine as eng

    log.info(f"señal de vida (fallo): {H.ping('fail')}")
    try:
        with eng("INVERSION_DATABASE_URL").begin() as conn:
            K.raise_alert(conn, "sistema", "urgente", "dagster", msg, datetime.now(UTC))
    except Exception as err:
        log.error(f"alerta sin escribir en la base ({type(err).__name__}): {msg}")
