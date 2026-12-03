"""Auditorías de la puerta de la Fase 1 (hito 1.6): casos a mano."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from inversion.validation.gate import Commit, Trial, audit_ledger, audit_prereg

T0 = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
MADRID = timezone(timedelta(hours=1))


def _trial(**kw: object) -> Trial:
    base: dict[str, object] = {"familia": "f", "configuracion": "c", "recorded_at": T0,
                               "git_sha": "abc", "borrador": False}  # fmt: skip
    return Trial(**(base | kw))  # type: ignore[arg-type]


def test_ledger_clean_passes() -> None:
    assert audit_ledger([_trial()], set(), set(), {"f": T0 - timedelta(hours=1)}, {"abc": T0}) == []


def test_ledger_findings() -> None:
    found = audit_ledger(
        [_trial(borrador=True), _trial(familia="g"), _trial(recorded_at=T0 - timedelta(hours=2)),
         _trial(git_sha="zzz")],
        {"r1"}, {"r2", "r3"}, {"f": T0 - timedelta(hours=1)}, {"abc": T0},
    )  # fmt: skip
    text = " | ".join(found)
    assert "1 runs de MLflow sin alta" in text and "2 altas del registro sin run" in text
    assert "borrador" in text and "no declarada" in text
    assert "anterior a la declaración" in text and "desconocido" in text


def test_prereg_rules_and_time_zones() -> None:
    # 10:30 en Madrid = 09:30 UTC: antes del primer ensayo (10:00 UTC) aunque el reloj diga 10:30.
    first = Commit("a1", datetime(2026, 12, 3, 10, 30, tzinfo=MADRID), 1)
    assert audit_prereg("p", [first], T0) == []
    late = Commit("a1", datetime(2026, 12, 3, 11, 30, tzinfo=MADRID), 1)
    assert "después del primer ensayo" in audit_prereg("p", [late], T0)[0]
    bump = Commit("b2", T0 + timedelta(hours=1), 2)
    silent = Commit("c3", T0 + timedelta(hours=2), 2)
    assert audit_prereg("p", [first, bump], T0) == []
    assert "sin subir la versión" in audit_prereg("p", [first, bump, silent], T0)[0]
    # Antes del primer ensayo se puede cambiar sin subir versión.
    early = Commit("d4", T0 - timedelta(minutes=5), 1)
    assert audit_prereg("p", [first, early], T0) == []
    assert audit_prereg("p", [], T0) == ["p: no está en git"]
    assert audit_prereg("p", [first], None) == []
