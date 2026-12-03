"""Auditorías de la puerta de la Fase 1 (hito 1.6): casos a mano."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import numpy as np
import pytest

from inversion.validation.gate import (
    Commit,
    Trial,
    audit_ledger,
    audit_prereg,
    calibrated_margin,
    rule_pbo,
)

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


def test_block_drawdowns_by_hand() -> None:
    import numpy as np

    from inversion.validation.gate import block_drawdowns

    r = np.array([[0.1], [-0.5], [0.0], [0.2]])
    dd = block_drawdowns(r, 2)
    assert dd[0, 0] == pytest.approx(0.5) and dd[1, 0] == pytest.approx(0.0)


def test_rule_pbo_detects_a_mix_that_only_looks_safe_in_sample() -> None:
    import numpy as np

    from inversion.validation.gate import rule_pbo

    blocks, size = 4, 10
    safe = np.full(blocks * size, 0.001)
    risky = np.full(blocks * size, 0.002)
    risky[3 * size : 3 * size + 3] = -0.2  # crac solo en el último bloque
    r = np.column_stack([safe, risky])
    res = rule_pbo(r, np.array([1.0, 2.0]), np.array([0.25, 0.25]), blocks=blocks)
    # Elige la arriesgada cuando el bloque del crac está fuera de muestra (3 de 6 particiones) y
    # entonces la rompe fuera de muestra: P = 3/3. Con el crac dentro, elige la segura: no rompe.
    assert res.combos == 6
    assert res.p_violation == pytest.approx(0.5)
    assert res.p_none_feasible == 0.0
    calm = rule_pbo(np.column_stack([safe, safe * 2]), np.array([1.0, 2.0]),
                    np.array([0.25, 0.25]), blocks=blocks)  # fmt: skip
    assert calm.p_violation == 0.0


def test_data_fingerprint_detects_any_change() -> None:
    import numpy as np

    from inversion.validation.gate import data_fingerprint

    x = np.arange(6.0).reshape(2, 3)
    base = data_fingerprint(x, ["2020-01", "2020-02"])
    assert base == data_fingerprint(x.copy(), ["2020-01", "2020-02"])
    y = x.copy()
    y[1, 2] += 1e-12
    assert data_fingerprint(y, ["2020-01", "2020-02"]) != base
    assert data_fingerprint(x, ["2020-01", "2020-03"]) != base
    assert data_fingerprint(x.reshape(3, 2), ["2020-01", "2020-02"]) != base


def test_calibrated_margin_lowers_out_of_sample_violations() -> None:
    """Una mezcla arriesgada que unas veces cumple y otras no: sin margen se elige y rompe fuera
    de muestra; con margen se elige la prudente y deja de romper."""
    rng = np.random.default_rng(3)
    t = 16 * 24
    safe = rng.normal(0.002, 0.005, t)
    risky = rng.normal(0.006, 0.03, t)
    r = np.column_stack([safe, risky])
    pref = np.array([0.02, 0.06])
    limits = np.array([0.15, 0.15])
    base = rule_pbo(r, pref, limits)
    found = calibrated_margin(r, pref, limits, target=0.05)
    assert found is not None
    m, res = found
    assert res.p_violation <= 0.05
    assert m == 0.0 or base.p_violation > 0.05
    assert rule_pbo(r, pref, limits, margin=0.0).p_violation == base.p_violation
