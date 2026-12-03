"""Verificador previo a cada orden (hito 2.4; docs/diseno.md §15.5, «dos llaves»).

Independiente del motor por diseño:
- solo biblioteca estándar y `yaml`: no importa nada del motor, del Risk Engine ni de las órdenes;
- lee la configuración por su cuenta (`risk_limits.yaml`, `sistema_fase1.yaml`, `operacion.yaml`);
- se ejecuta en un proceso aparte (`python -I -m inversion.guard.verifier`, JSON por la entrada
  estándar), así que un fallo del proceso principal no puede alterar su veredicto.

Recibe el lote de órdenes de un plan y una foto de la cuenta hecha por quien llama (posiciones,
caja y últimos cierres). Si una sola orden falla, no sale ninguna: el lote entero se rechaza. Una
orden ya enviada (misma referencia) no es un fallo: se omite (idempotencia).
"""

from __future__ import annotations

import json
import statistics
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

CONFIG = Path(__file__).resolve().parents[3] / "config"
LIMIT_CLASS = {"renta_variable", "bonos_gobierno", "oro", "liquidez"}


@dataclass(frozen=True)
class Rules:
    instruments: dict[str, str]  # símbolo → clase del sistema
    limit_class: dict[str, str]  # clase del sistema → clase de risk_limits
    bands: dict[str, tuple[float, float]]
    spain_max: float
    min_liquidity: float
    emergency_min_equity: float
    emergency_max_liquidity: float
    collar: float
    jump: float
    max_eur: float
    max_fraction: float
    cost_fraction: float
    cost_eur: float
    tolerance: float
    discrepancy: float


def load_rules(directory: Path = CONFIG) -> Rules:
    lim = yaml.safe_load((directory / "risk_limits.yaml").read_text(encoding="utf-8"))
    sis = yaml.safe_load((directory / "sistema_fase1.yaml").read_text(encoding="utf-8"))
    op = yaml.safe_load((directory / "operacion.yaml").read_text(encoding="utf-8"))["verificador"]
    return Rules(
        instruments={sym: cls for cls, sym in sis["instrumentos"].items()},
        limit_class=dict(sis["clases"]),
        bands={k: (float(v["min"]), float(v["max"])) for k, v in lim["outer_limits"].items()},
        spain_max=float(lim["spain_band_within_equity"]["max"]),
        min_liquidity=float(lim["min_liquidity"]),
        emergency_min_equity=float(lim["drawdown"]["emergency_min_equity"]),
        emergency_max_liquidity=float(lim["drawdown"]["emergency_max_liquidity"]),
        collar=float(op["collar"]),
        jump=float(op["salto_maximo_cierre"]),
        max_eur=float(op["orden_maxima_eur"]),
        max_fraction=float(op["orden_maxima_fraccion"]),
        cost_fraction=float(op["margen_costes"]["fraccion"]),
        cost_eur=float(op["margen_costes"]["eur"]),
        tolerance=float(op["tolerancia_peso_real"]),
        discrepancy=float(op["discrepancia_maxima"]),
    )


@dataclass(frozen=True)
class Verdict:
    ok: bool
    send: list[str]  # referencias que salen (las ya enviadas se omiten)
    skipped: list[str]  # ya enviadas
    reasons: list[str] = field(default_factory=list)


def verify(payload: dict[str, Any], rules: Rules) -> Verdict:
    """`payload`:
    - day (AAAA-MM-DD), emergency (bool);
    - plan: {nav, cash} según el motor (para detectar discrepancias);
    - account: {cash, positions: {símbolo: títulos}, kinds: {símbolo: etf|etc|accion},
      closes: {símbolo: [[fecha, cierre_eur], ...]}} (6 últimas sesiones; la última, la del día);
    - orders: [{ref, symbol, side, qty, limit_eur}];
    - sent: [referencias ya enviadas]; pending: las enviadas que aún no se han ejecutado (se
      simulan con el lote para la caja y los pesos, pero no se reenvían).
    """
    reasons: list[str] = []
    day = str(payload["day"])
    acc = payload["account"]
    cash = float(acc["cash"])
    pos = {s: float(q) for s, q in acc["positions"].items()}
    closes: dict[str, list[tuple[str, float]]] = {
        s: [(str(d), float(p)) for d, p in v] for s, v in acc["closes"].items()
    }
    last: dict[str, float] = {}
    for sym in set(pos) | {str(o["symbol"]) for o in payload["orders"]}:
        series = closes.get(sym, [])
        if not series or series[-1][0] != day:
            reasons.append(f"{sym}: sin cierre del día {day}")
            continue
        price = series[-1][1]
        prior = [p for _, p in series[:-1]]
        if price <= 0 or (prior and abs(price / statistics.median(prior) - 1) > rules.jump):
            reasons.append(f"{sym}: precio anómalo {price} frente a {prior}")
            continue
        last[sym] = price
    if reasons:
        return Verdict(False, [], [], reasons)
    invested = sum(q * last[s] for s, q in pos.items())
    nav = cash + invested
    plan = payload["plan"]
    # Lo invertido tiene que coincidir con lo que vio el motor; la caja puede ser mayor (una
    # aportación llegada después del plan), nunca menor.
    tol = rules.discrepancy * max(nav, 1.0)
    theirs = float(plan["nav"]) - float(plan["cash"])
    if abs(theirs - invested) > tol:
        reasons.append(f"discrepancia motor/verificador en lo invertido: {theirs:.2f} € frente a "
                       f"{invested:.2f} €")  # fmt: skip
    if cash < float(plan["cash"]) - tol:
        reasons.append(f"discrepancia motor/verificador en la caja: {float(plan['cash']):.2f} € "
                       f"frente a {cash:.2f} €")  # fmt: skip
    sent = set(payload.get("sent", []))
    pending = set(
        payload.get("pending", [])
    )  # enviadas y aún sin ejecutar: cuentan, no se reenvían
    todo = [o for o in payload["orders"] if o["ref"] not in sent]
    skipped = [str(o["ref"]) for o in payload["orders"] if o["ref"] in sent]
    simulate = [o for o in payload["orders"] if o["ref"] not in sent or o["ref"] in pending]
    if len({o["ref"] for o in todo}) != len(todo):
        reasons.append("referencias repetidas en el lote")
    cap = max(rules.max_eur, rules.max_fraction * nav)
    after = dict(pos)
    cash_after = cash
    for o in sorted(simulate, key=lambda o: int(o["side"])):  # ventas primero
        sym, side, qty, limit = (
            str(o["symbol"]),
            int(o["side"]),
            float(o["qty"]),
            float(o["limit_eur"]),
        )
        tag = f"{o['ref']} ({sym})"
        if sym not in rules.instruments:
            reasons.append(f"{tag}: fuera del universo permitido")
            continue
        if acc.get("kinds", {}).get(sym, "etf") not in ("etf", "etc"):
            reasons.append(f"{tag}: solo ETF/ETC (el ITF de acciones españolas no está previsto)")
        if side not in (1, -1) or qty <= 0 or qty != int(qty):
            reasons.append(f"{tag}: lado {side} o títulos {qty} no válidos (enteros > 0)")
            continue
        ref = last[sym]
        if abs(limit / ref - 1) > rules.collar + 1e-12:
            reasons.append(
                f"{tag}: límite {limit} fuera del collar de ±{rules.collar:.0%} sobre {ref}"
            )
        if (side > 0 and limit < ref * (1 - rules.collar)) or limit <= 0:
            reasons.append(f"{tag}: límite no válido")
        value = qty * limit
        if value > cap + 1e-9:
            reasons.append(f"{tag}: {value:.2f} € supera el tope por orden de {cap:.2f} €")
        if side < 0:
            if qty > after.get(sym, 0.0) + 1e-9:
                reasons.append(f"{tag}: vende {qty:g} con {after.get(sym, 0.0):g} en cartera")
            after[sym] = after.get(sym, 0.0) - qty
            cash_after += qty * ref * (1 - rules.cost_fraction) - rules.cost_eur
        else:
            need = value * (1 + rules.cost_fraction) + rules.cost_eur
            if need > cash_after + 1e-9:
                reasons.append(f"{tag}: necesita {need:.2f} € con {cash_after:.2f} € de caja")
            after[sym] = after.get(sym, 0.0) + qty
            cash_after -= need
    reasons += _weights(pos, after, cash, cash_after, last, rules, bool(payload["emergency"]))
    ok = not reasons
    return Verdict(ok, [str(o["ref"]) for o in todo] if ok else [], skipped, reasons)


def _weights(before: dict[str, float], after: dict[str, float], cash0: float, cash1: float,
             last: dict[str, float], rules: Rules, emergency: bool) -> list[str]:  # fmt: skip
    """Ninguna orden aleja una clase de su banda (peso real con la tolerancia validada): una compra
    no sube una clase por encima de máx + tolerancia ni una venta la baja de mín − tolerancia (en
    emergencia, con los límites de emergencia). Liquidez (caja + monetario) ≥ mínimo."""

    def by_class(q: dict[str, float], c: float) -> tuple[dict[str, float], float]:
        nav = c + sum(v * last[s] for s, v in q.items())
        w: dict[str, float] = {}
        for s, v in q.items():
            lc = rules.limit_class[rules.instruments[s]]
            w[lc] = w.get(lc, 0.0) + v * last[s] / nav
        w["liquidez"] = w.get("liquidez", 0.0) + c / nav
        spain = sum(v * last[s] for s, v in q.items() if rules.instruments[s] == "es") / nav
        w["_spain_in_equity"] = spain / w["renta_variable"] if w.get("renta_variable") else 0.0
        return w, nav

    if not after or (sum(after.values()) == 0 and cash1 <= 0):
        return []
    w0, _ = by_class(before, cash0) if before or cash0 > 0 else ({}, 0.0)
    w1, _ = by_class(after, cash1)
    out = []
    for lc, (lo, hi) in rules.bands.items():
        if lc not in w1 and lc not in w0:
            continue
        if emergency and lc == "renta_variable":
            lo = min(lo, rules.emergency_min_equity)
        if emergency and lc == "liquidez":
            hi = max(hi, rules.emergency_max_liquidity)
        a, b = w0.get(lc, 0.0), w1.get(lc, 0.0)
        if b > hi + rules.tolerance + 1e-9 and b > a + 1e-9:
            out.append(f"{lc}: el lote la sube a {b:.3f} (máx {hi} + {rules.tolerance})")
        if b < lo - rules.tolerance - 1e-9 and b < a - 1e-9:
            out.append(f"{lc}: el lote la baja a {b:.3f} (mín {lo} − {rules.tolerance})")
    sp0, sp1 = w0.get("_spain_in_equity", 0.0), w1.get("_spain_in_equity", 0.0)
    if sp1 > rules.spain_max + rules.tolerance + 1e-9 and sp1 > sp0 + 1e-9:
        out.append(f"España {sp1:.3f} de la renta variable (máx {rules.spain_max})")
    if w1.get("liquidez", 0.0) < rules.min_liquidity - 1e-9 and w1["liquidez"] < w0.get(
        "liquidez", 1.0
    ):
        out.append(f"liquidez {w1['liquidez']:.3f} por debajo del mínimo {rules.min_liquidity}")
    return out


def main() -> None:
    payload = json.load(sys.stdin)
    directory = Path(payload.pop("config_dir")) if "config_dir" in payload else CONFIG
    try:
        verdict = verify(payload, load_rules(directory))
    except Exception as err:  # cualquier fallo del verificador rechaza el lote
        verdict = Verdict(False, [], [], [f"error del verificador: {type(err).__name__}: {err}"])
    json.dump(asdict(verdict), sys.stdout)


if __name__ == "__main__":
    main()
