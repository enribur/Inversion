"""Verificador previo a cada orden (hito 2.4): una regla por test, e independencia del motor."""

from __future__ import annotations

import ast
import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from inversion.guard import verifier as Vf
from inversion.simulation.validate import BAND

RULES = Vf.load_rules()
DAY = "2027-03-01"
CLOSES = {s: [[f"2027-02-{d:02d}", p] for d in (22, 23, 24, 25, 26)] + [[DAY, p]]
          for s, p in {"EUNL.XETRA": 100.0, "LYXIB.MC": 30.0, "SXRP.XETRA": 140.0,
                       "8PSG.XETRA": 250.0, "XEON.XETRA": 140.0}.items()}  # fmt: skip


def payload(orders: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
    pos = {"EUNL.XETRA": 27.0, "LYXIB.MC": 10.0, "SXRP.XETRA": 25.0, "8PSG.XETRA": 6.0,
           "XEON.XETRA": 14.0}  # fmt: skip
    cash = 600.0
    inv = sum(q * CLOSES[s][-1][1] for s, q in pos.items())
    base = {"day": DAY, "emergency": False, "plan": {"nav": cash + inv, "cash": cash},
            "account": {"cash": cash, "positions": pos, "closes": copy.deepcopy(CLOSES),
                        "kinds": dict.fromkeys(CLOSES, "etf")},
            "orders": orders, "sent": []}  # fmt: skip
    return base | kw


def buy(
    sym: str = "SXRP.XETRA", qty: float = 3, limit: float = 141.4, ref: str = "r1"
) -> dict[str, Any]:
    return {"ref": ref, "symbol": sym, "side": 1, "qty": qty, "limit_eur": limit}


def test_a_normal_buy_passes() -> None:
    v = Vf.verify(payload([buy()]), RULES)
    assert v.ok and v.send == ["r1"], v.reasons


def test_each_rule_rejects_with_its_reason() -> None:
    cases = {
        "fuera del universo": buy(sym="TSLA.US"),
        "enteros": buy(qty=2.5),
        "collar": buy(limit=150.0),
    }
    cases["necesita"] = buy(qty=5)  # 707 € con 600 € de caja
    for word, order in cases.items():
        v = Vf.verify(payload([order]), RULES)
        assert not v.ok and not v.send and any(word in r for r in v.reasons), (word, v.reasons)


def test_a_concentrated_start_up_buy_passes() -> None:
    """Arranque: 600 € todo en liquidez y la compra entera de 500 € de bolsa deja la clase en el
    80 %: el peso ANTES de comprar está por debajo de su banda, así que no se veta (el sistema
    validado lo hace así: 7 de 43 planes reales se vetaban con el control posterior)."""
    p = payload([buy(sym="EUNL.XETRA", qty=5, limit=101.0)])
    p["account"]["positions"] = {"XEON.XETRA": 0.0}
    p["account"]["cash"] = 600.0
    p["plan"] = {"nav": 600.0, "cash": 600.0}
    v = Vf.verify(p, RULES)
    assert v.ok, v.reasons


def test_selling_more_than_held_and_gold_above_its_band_are_rejected() -> None:
    sell = {"ref": "s1", "symbol": "8PSG.XETRA", "side": -1, "qty": 7, "limit_eur": 247.5}
    assert not Vf.verify(payload([sell]), RULES).ok
    p = payload([buy(sym="8PSG.XETRA", qty=2, limit=252.0)])
    p["account"]["positions"]["8PSG.XETRA"] = 16.0  # oro ya en el 30 %: comprar más lo aleja
    p["plan"]["nav"] += 10 * 250.0
    v = Vf.verify(p, RULES)
    assert not v.ok and any("oro" in r for r in v.reasons)


def test_stale_or_anomalous_closes_reject_the_whole_batch() -> None:
    p = payload([buy()])
    p["account"]["closes"]["SXRP.XETRA"][-1] = ["2027-02-22", 140.0]  # 7 días sin cierre
    v = Vf.verify(p, RULES)
    assert not v.ok and any("sin cierre reciente" in r for r in v.reasons)
    p = payload([buy()])
    p["account"]["closes"]["SXRP.XETRA"][-1] = ["2027-02-26", 140.0]  # festivo local: vale
    assert Vf.verify(p, RULES).ok
    p = payload([buy()])
    p["account"]["closes"]["EUNL.XETRA"][-1][1] = 1000.0  # 10×: precio absurdo
    v = Vf.verify(p, RULES)
    assert not v.ok and any("anómalo" in r for r in v.reasons)


def test_already_sent_orders_are_skipped_not_resent() -> None:
    v = Vf.verify(payload([buy(), buy(ref="r2", qty=1)], sent=["r1"]), RULES)
    assert v.ok and v.send == ["r2"] and v.skipped == ["r1"]


def test_a_later_contribution_is_not_a_discrepancy_but_missing_cash_is() -> None:
    p = payload([buy()])
    p["account"]["cash"] += 250.0  # aportación llegada después del plan
    assert Vf.verify(p, RULES).ok
    p = payload([buy()])
    p["account"]["cash"] -= 100.0
    assert not Vf.verify(p, RULES).ok


def test_the_verifier_is_independent_of_the_engine() -> None:
    """Solo biblioteca estándar y yaml: si alguien le añade una importación del motor, falla."""
    tree = ast.parse(Path(Vf.__file__).read_text(encoding="utf-8"))
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    }
    assert not {m for m in mods if m and m.split(".")[0] == "inversion"}, mods
    assert {m.split(".")[0] for m in mods if m} <= {
        "__future__",
        "json",
        "statistics",
        "datetime",
        "sys",
        "dataclasses",
        "pathlib",
        "typing",
        "yaml",
    }


def test_the_verifier_runs_in_its_own_isolated_process() -> None:
    proc = subprocess.run([sys.executable, "-I", "-m", "inversion.guard.verifier"],
                          input=json.dumps(payload([buy()])), capture_output=True, text=True,
                          timeout=60, check=True)  # fmt: skip
    assert json.loads(proc.stdout)["ok"] is True
    bad = subprocess.run([sys.executable, "-I", "-m", "inversion.guard.verifier"],
                         input='{"roto": 1}', capture_output=True, text=True, timeout=60,
                         check=True)  # fmt: skip
    out = json.loads(bad.stdout)
    assert out["ok"] is False and "error del verificador" in out["reasons"][0]


def test_real_weight_tolerance_is_the_validated_band() -> None:
    assert RULES.tolerance == BAND


def test_sell_cap_and_post_trade_weight_checks() -> None:
    """Tope en euros solo en ventas; tras el lote, ninguna venta deja su clase por debajo del
    mínimo − tolerancia, y (desde ≈ 6.667 €) ninguna compra la deja por encima del máximo +
    tolerancia."""
    from dataclasses import replace

    sell = {"ref": "s1", "symbol": "EUNL.XETRA", "side": -1, "qty": 20, "limit_eur": 99.0}
    tight = replace(RULES, max_eur=1000.0, max_fraction=0.05)
    v = Vf.verify(payload([sell]), tight)
    assert not v.ok and any("tope por orden" in r for r in v.reasons), v.reasons
    # Vender 20 de 27 EUNL deja la renta variable (EUNL + España) en ≈ 10 %: mínimo 30 % − 7,5.
    v = Vf.verify(payload([sell]), RULES)
    assert not v.ok and any("la venta deja renta_variable" in r for r in v.reasons), v.reasons
    # Comprar 12 de oro con 10.560 € de patrimonio lo deja por encima del 15 % + 7,5.
    p = payload([buy(sym="8PSG.XETRA", qty=8, limit=252.0)])
    p["account"]["cash"] = p["plan"]["cash"] = 2600.0
    p["plan"]["nav"] += 2000.0
    v = Vf.verify(p, RULES)
    assert not v.ok and any("la compra deja oro" in r for r in v.reasons), v.reasons


def test_a_buy_cannot_leave_liquidity_below_its_minimum() -> None:
    """Auditoría 2026-12-04, I1: 9.200 € sin monetario y 1.200 € de caja; comprar 10 EUNL deja la
    liquidez en ≈ 2 % (< 5 %). Con monetario suficiente, la misma compra pasa."""
    p = payload([buy(sym="EUNL.XETRA", qty=10, limit=101.0)])
    p["account"]["positions"]["XEON.XETRA"] = 0.0
    p["account"]["cash"] = p["plan"]["cash"] = 1200.0
    p["plan"]["nav"] = 1200.0 + 2700 + 300 + 3500 + 1500
    v = Vf.verify(p, RULES)
    assert not v.ok and any("liquidez en" in r for r in v.reasons), v.reasons
    p["account"]["positions"]["XEON.XETRA"] = 10.0
    p["plan"]["nav"] += 1400.0
    v = Vf.verify(p, RULES)
    assert v.ok, v.reasons


def test_an_instrument_without_a_declared_kind_is_rejected() -> None:
    p = payload([buy()])
    del p["account"]["kinds"]["SXRP.XETRA"]
    v = Vf.verify(p, RULES)
    assert not v.ok and any("solo ETF/ETC" in r for r in v.reasons), v.reasons
