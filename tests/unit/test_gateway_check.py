"""Aviso temprano de IB Gateway caído (ops.gateway): a las 10:05, antes del envío de las 11:00."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
import sqlalchemy as sa

import inversion.ops.gateway as GW
from inversion.broker.ibkr import load_ibkr_config
from inversion.db.schema import alert
from inversion.orchestration import operacion as OP
from inversion.runtime.submit import BrokerDown

CFG = load_ibkr_config()
THU = datetime(2026, 12, 10, 9, 5, tzinfo=UTC)  # 10:05 en Madrid
SAT = datetime(2026, 12, 12, 9, 5, tzinfo=UTC)


def _db() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    alert.create(eng)
    return eng


def _alerts(eng: sa.Engine) -> list[Any]:
    with eng.connect() as conn:
        return conn.execute(sa.select(alert.c.account, alert.c.level, alert.c.kind,
                                      alert.c.message)).all()  # fmt: skip


def _ok(cfg: Any, engine: Any) -> None:
    return None


def _read_only(cfg: Any, engine: Any) -> str:
    return (
        "IB Gateway tiene la API en «solo lectura» (321 La interfaz API está en modo solo lectura)"
    )


def _down(cfg: Any) -> None:
    raise BrokerDown("sin conexión con IB Gateway en host:4002: ConnectionRefusedError")


@pytest.mark.parametrize(("drill", "account"), [(True, "ibkr_prueba"), (False, "ibkr_paper")])
def test_a_gateway_down_raises_one_urgent_alert_in_time(drill: bool, account: str) -> None:
    eng = _db()
    out = GW.check(eng, THU, probe=_down,
                   cfg=replace(CFG, drill=drill, drill_round=1, drill_from=None))  # fmt: skip
    [(acc, level, kind, msg)] = _alerts(eng)
    assert (acc, level, kind) == (account, "urgente", "broker_caido")
    assert "10:05" in msg and "11:00" in msg and "ConnectionRefusedError" in msg
    assert out == msg


def test_after_the_drill_the_alert_goes_to_the_paper_account() -> None:
    eng = _db()
    with eng.begin() as conn:
        conn.execute(alert.insert().values(account="ibkr_prueba", level="info", at=THU,
                                           kind="simulacro_fin", message="fin"))  # fmt: skip
    GW.check(eng, THU, probe=_down, cfg=replace(CFG, drill=True))
    assert _alerts(eng)[-1][0] == "ibkr_paper"


def test_a_gateway_up_or_a_day_without_session_leaves_no_alert() -> None:
    eng, seen = _db(), []
    assert GW.check(eng, THU, probe=seen.append, cfg=CFG,
                    trade=_ok) == "IB Gateway con sesión iniciada; API admite órdenes"  # fmt: skip
    assert GW.check(eng, SAT, probe=seen.append, cfg=CFG).endswith("sin sesión")
    assert len(seen) == 1 and not _alerts(eng)


class FakeIB:
    def __init__(self, connected: bool = True, accounts: tuple[str, ...] = ("DU0000000",)):
        self.connected, self.accounts, self.closed = connected, accounts, False

    def isConnected(self) -> bool:
        return self.connected

    def managedAccounts(self) -> list[str]:
        return list(self.accounts)

    def disconnect(self) -> None:
        self.closed = True


@pytest.mark.parametrize(("ib", "error"), [
    (FakeIB(), None),
    (FakeIB(connected=False), "sin conexión"),
    (FakeIB(accounts=()), "sin cuenta"),
])  # fmt: skip
def test_the_probe_is_read_only_with_its_own_client_and_always_disconnects(
    monkeypatch: pytest.MonkeyPatch, ib: FakeIB, error: str | None
) -> None:
    got: dict[str, Any] = {}

    def fake_connect(cfg: Any, readonly: bool = False) -> FakeIB:
        got.update(client=cfg.client_id, readonly=readonly)
        return ib

    monkeypatch.setattr(GW, "connect", fake_connect)
    if error:
        with pytest.raises(BrokerDown, match=error):
            GW.probe(CFG)
    else:
        GW.probe(CFG)
    assert got == {"client": CFG.client_id + GW.CLIENT_OFFSET, "readonly": True}
    assert ib.closed


def test_the_check_runs_at_10_05_on_weekdays_and_waits_for_the_ibkr_setup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    by = {s.name: s.cron_schedule for s in OP.build_schedules(OP.build_jobs())}
    assert by["ibkr_gateway_horario"] == "5 10 * * 1-5"
    assert "ibkr_gateway" in OP.IBKR  # en pausa sin Flex, como el resto de IBKR
    seen: list[Any] = []
    monkeypatch.setattr(OP, "_engine", lambda context: "eng")
    monkeypatch.setattr(OP.GW, "check", lambda eng, now: seen.append(eng) or "ok")
    job = {j.name: j for j in OP.build_jobs()}["ibkr_gateway"]
    assert job.tags["inversion/broker"] == "ibkr"
    assert job.execute_in_process().success and seen == ["eng"]


SUN = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)  # domingo, 19:00 en Madrid
FAR = {GW.TOKEN_EXPIRY_ENV: "2027-12-01"}


def test_on_sunday_a_gateway_without_session_warns_before_monday() -> None:
    """IBKR pide volver a iniciar sesión cada semana; el domingo a las 19:00 se comprueba (solo
    lectura) y, si no hay sesión, se avisa con margen para el lunes (el 2026-12-12 el reinicio del
    sábado no la conservó)."""
    eng = _db()
    GW.weekly(eng, SUN, probe=_down, cfg=replace(CFG, drill=False), env=FAR)
    [(acc, level, kind, msg)] = _alerts(eng)
    assert (acc, level, kind) == ("ibkr_paper", "urgente", "broker_caido")
    assert "21-12-2026" in msg  # la próxima sesión, el lunes
    eng2 = _db()
    assert "con sesión" in GW.weekly(eng2, SUN, probe=lambda c: None, cfg=CFG, env=FAR, trade=_ok)
    assert not _alerts(eng2)


@pytest.mark.parametrize(
    ("env", "alerted"),
    [({GW.TOKEN_EXPIRY_ENV: "2027-12-01"}, False), ({GW.TOKEN_EXPIRY_ENV: "2027-01-10"}, True),
     ({}, True), ({GW.TOKEN_EXPIRY_ENV: "10/01/2027"}, True)],
)  # fmt: skip
def test_the_flex_token_expiry_is_announced_a_month_ahead_once_a_week(
    env: dict[str, str], alerted: bool
) -> None:
    eng = _db()
    GW.weekly(eng, SUN, probe=lambda c: None, trade=_ok, cfg=replace(CFG, drill=False), env=env)
    GW.weekly(eng, SUN.replace(hour=19), probe=lambda c: None, trade=_ok,
              cfg=replace(CFG, drill=False), env=env)  # fmt: skip
    kinds = [k for _, _, k, _ in _alerts(eng)]
    assert kinds == (["flex_token"] if alerted else [])


def test_the_weekly_check_is_scheduled_on_sunday_evening() -> None:
    by = {s.name: s.cron_schedule for s in OP.build_schedules(OP.build_jobs())}
    assert by["ibkr_semana_horario"] == "0 19 * * 0"


def test_dagster_receives_the_token_expiry_date() -> None:
    """La fecha de caducidad está en .env pero Dagster solo ve las variables que docker-compose
    le pasa (2026-12-16: el aviso decía «falta» con la fecha ya en .env)."""
    from pathlib import Path

    compose = (Path(__file__).parents[2] / "docker-compose.yml").read_text("utf-8")
    assert f"{GW.TOKEN_EXPIRY_ENV}: ${{{GW.TOKEN_EXPIRY_ENV}:-}}" in compose


def test_a_read_only_api_is_announced_before_the_11_00_send() -> None:
    """2026-12-21: con «API solo lectura» marcada, las órdenes del repaso se rechazaron a las 11:00
    sin aviso previo. Ahora la comprobación de las 10:05 (y la del domingo) hace una consulta
    what-if y, si IBKR la bloquea, avisa con tiempo."""
    eng = _db()
    out = GW.check(eng, THU, probe=lambda c: None, cfg=replace(CFG, drill=False), trade=_read_only)
    [(acc, level, kind, msg)] = _alerts(eng)
    assert (acc, level, kind) == ("ibkr_paper", "urgente", "api_solo_lectura")
    assert "Read-Only API" in msg and "11:00" in msg and msg in out
    eng2 = _db()
    GW.weekly(eng2, SUN, probe=lambda c: None, cfg=replace(CFG, drill=False), env=FAR,
              trade=_read_only)  # fmt: skip
    [(_, _, kind2, msg2)] = _alerts(eng2)
    assert kind2 == "api_solo_lectura" and "21-12-2026" in msg2


def test_a_failed_api_check_does_not_alert_or_break_the_session_check() -> None:
    def boom(cfg: Any, engine: Any) -> None:
        raise RuntimeError("contrato sin identificar")

    eng = _db()
    out = GW.check(eng, THU, probe=lambda c: None, cfg=CFG, trade=boom)
    assert "con sesión iniciada" in out and "API sin comprobar" in out and not _alerts(eng)


def test_the_api_check_is_skipped_when_the_gateway_is_down() -> None:
    called: list[Any] = []
    GW.check(_db(), THU, probe=_down, cfg=CFG, trade=lambda c, e: called.append(c))
    assert not called


def test_the_what_if_probe_reads_only_the_read_only_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La consulta no crea órdenes (what-if), usa su propio cliente y se desconecta siempre; solo
    el 321 de una petición cuenta como «solo lectura»."""
    from types import SimpleNamespace as NS

    class Ev:
        def __init__(self) -> None:
            self.h: list[Any] = []

        def __iadd__(self, f: Any) -> Any:
            self.h.append(f)
            return self

        def __isub__(self, f: Any) -> Any:
            self.h.remove(f)
            return self

    class IB:
        def __init__(self, code: int | None) -> None:
            self.errorEvent, self.code, self.closed = Ev(), code, False

        def sleep(self, s: float) -> None:
            for f in list(self.errorEvent.h):
                f(-1, 2104, "granja de datos correcta")
                if self.code is not None:
                    f(7, self.code, "La interfaz API está en modo 'solo lectura'")

        def disconnect(self) -> None:
            self.closed = True

    seen: dict[str, Any] = {}

    def fake_connect(cfg: Any, readonly: bool = False) -> Any:
        seen["client"], seen["readonly"] = cfg.client_id, readonly
        return seen["ib"]

    class Broker:
        def __init__(self, ib: Any, cfg: Any, symbols: Any, isins: Any) -> None:
            pass

        def preview(self, order: Any) -> Any:
            seen["order"] = order
            return NS(status="consulta")

    monkeypatch.setattr(GW, "connect", fake_connect)
    monkeypatch.setattr(GW, "IbkrBroker", Broker)
    monkeypatch.setattr(GW, "_isins", lambda e, s: {})
    for code, blocked in [(321, True), (None, False), (399, False)]:
        seen["ib"] = IB(code)
        why = GW.trade_probe(CFG, None)  # type: ignore[arg-type]
        assert (why is not None) is blocked and seen["ib"].closed and not seen["ib"].errorEvent.h
        assert seen["client"] == CFG.client_id + GW.TRADE_OFFSET and seen["readonly"] is False
        assert seen["order"]["qty"] == 1.0
