"""Trabajos de Dagster del 2.6: se cargan, sus horarios y la pausa sin configuración."""

from __future__ import annotations

from typing import Any

import dagster as dg
import pytest

from inversion.orchestration import operacion as OP


def _status(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> dict[str, Any]:
    for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "ALERT_TO", "INVERSION_BACKUP_DIR",
              "IBKR_FLEX_TOKEN", "IBKR_FLEX_QUERY"):  # fmt: skip
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return {s.name: s.default_status for s in OP.build_schedules(OP.build_jobs())}


def test_every_job_has_a_madrid_schedule() -> None:
    sch = OP.build_schedules(OP.build_jobs())
    assert {s.name for s in sch} == {f"{n}_horario" for n in OP.JOBS}
    assert all(s.execution_timezone == "Europe/Madrid" for s in sch)
    by = {s.name: s.cron_schedule for s in sch}
    # El envío, antes de la subasta de cierre (17:30) y después de la decisión de la mañana.
    assert (
        by["sombra_manana_horario"] == "30 7 * * 1-5"
        and by["sombra_envio_horario"] == "0 11 * * 1-5"
    )


def test_mail_backup_and_ibkr_schedules_wait_for_their_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    off = _status(monkeypatch, {})
    stopped = {n for n, st in off.items() if st == dg.DefaultScheduleStatus.STOPPED}
    assert stopped == {f"{n}_horario" for n in (*OP.MAIL, *OP.BACKUP, *OP.IBKR)}
    on = _status(monkeypatch, {"SMTP_HOST": "h", "SMTP_USER": "u", "SMTP_PASSWORD": "p",
                               "ALERT_TO": "t", "INVERSION_BACKUP_DIR": "/backup",
                               "IBKR_FLEX_TOKEN": "x", "IBKR_FLEX_QUERY": "1"})  # fmt: skip
    assert all(st == dg.DefaultScheduleStatus.RUNNING for st in on.values())


def test_the_morning_job_runs_the_shadow_cycle_and_pings(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(OP.SH, "morning", lambda engine, now: calls.append("mañana") or "ok")
    monkeypatch.setattr(OP.H, "ping", lambda status="ok": calls.append(f"ping:{status}") or "x")
    monkeypatch.setattr(OP, "_engine", lambda context: None)
    job = {j.name: j for j in OP.build_jobs()}["sombra_manana"]
    assert job.execute_in_process().success
    assert calls == ["mañana", "ping:ok"]


def test_the_ibkr_morning_alerts_only_on_its_last_try() -> None:
    by = {s.name: s.cron_schedule for s in OP.build_schedules(OP.build_jobs())}
    assert by["ibkr_manana_horario"] == "*/30 7-10 * * 1-5"  # último intento: 10:30
    assert by["ibkr_envio_horario"] == "0 11 * * 1-5"


def test_a_failure_pings_outside_even_when_the_database_is_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Con PostgreSQL caído la alerta no se puede escribir: la señal externa `/fail` sale antes y
    sale igual (segunda revisión independiente 2026-12-16, 4)."""
    import inversion.orchestration.definitions as D

    calls: list[str] = []
    monkeypatch.setattr(OP.H, "ping", lambda status="ok": calls.append(f"ping:{status}") or "x")

    def down(_url: str) -> Any:
        raise ConnectionError("base de datos caída")

    monkeypatch.setattr(D, "_engine", down)
    logged: list[str] = []
    log = type("L", (), {"info": lambda self, m: logged.append(m),
                         "error": lambda self, m: logged.append("E:" + m)})()  # fmt: skip
    OP.report_failure("falló x", log)
    assert calls == ["ping:fail"] and any(m.startswith("E:") for m in logged)
