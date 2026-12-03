"""Variantes operativas del hito 1.4 y su regla de elección (config/preregistro_1_4.yaml).

La mezcla es fija (la moderada); cambian la tarifa, el umbral de compra y dónde está la liquidez.
Una variante sustituye a la opción actual de su tarifa solo si cumple las condiciones de riesgo y
supera su patrimonio mediano neto por el umbral validado en las tres primas y con la segunda
semilla. La tarifa la decide el titular.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import product

from inversion.simulation.selection import SYNTHETIC_PREFIX, Prereg, UnitEval


@dataclass(frozen=True)
class Variant:
    tariff: str
    min_order: float
    liquidity: str  # "efectivo" | "monetario"

    @property
    def name(self) -> str:
        tf = "escalonada" if self.tariff == "ibkr_escalonada" else "fija"
        return f"{tf}_umbral{self.min_order:.0f}_{self.liquidity}"


def variants(pr: Prereg) -> list[Variant]:
    v = pr["variantes"]
    combos = product(v["tarifa"], v["umbral_compra_eur"], v["liquidez"])
    return [Variant(t, float(u), liq) for t, u, liq in combos]


def is_current(v: Variant, pr: Prereg) -> bool:
    cur = pr["opcion_actual"]
    return v.min_order == float(cur["umbral_compra_eur"]) and v.liquidity == cur["liquidez"]


def risk_ok(u: UnitEval, limit: float, pr: Prereg) -> tuple[bool, str]:
    """Condiciones 1 y 2 del preregistro. Devuelve (cumple, motivo si no)."""
    worst = max(u.p.values())  # submuestra × bloque × prima × semilla
    if worst > pr["prob_maxima"] + 1e-12:
        return False, f"probabilidad {worst:.3f} > {pr['prob_maxima']}"
    real = {n: dd for n, dd in u.stress.items() if not n.startswith(SYNTHETIC_PREFIX)}
    bad = [n for n, dd in real.items() if dd < -limit - 1e-12]
    if bad:
        return False, "crisis fuera del límite: " + ", ".join(bad)
    return True, ""


@dataclass(frozen=True)
class TariffChoice:
    tariff: str
    current: str
    chosen: str  # = current si ninguna supera el umbral
    beats: dict[str, dict[float, float]]  # variante → prima → mejora relativa frente a la actual
    seed2: dict[str, float]  # variante → mejora en la prima central con la semilla 2
    rejected: dict[str, str]  # variante → motivo


def choose(
    evals: Mapping[Variant, UnitEval],
    wealth_seed2: Mapping[Variant, float],
    limit: float,
    pr: Prereg,
) -> dict[str, TariffChoice]:
    thr, central = pr["umbral_adopcion"], pr["prima_central"]
    out = {}
    for tariff in pr["variantes"]["tarifa"]:
        mine = {v: u for v, u in evals.items() if v.tariff == tariff}
        cur = next(v for v in mine if is_current(v, pr))
        base, base2 = mine[cur].wealth, wealth_seed2[cur]
        beats, seed2, rejected, winners = {}, {}, {}, []
        for v, u in mine.items():
            ok, why = risk_ok(u, limit, pr)
            beats[v.name] = {p: u.wealth[p] / base[p] - 1 for p in pr["primas"]}
            seed2[v.name] = wealth_seed2[v] / base2 - 1
            if v == cur:
                if not ok:
                    rejected[v.name] = "la opción actual no cumple: " + why
                continue
            if not ok:
                rejected[v.name] = why
            elif min(beats[v.name].values()) < thr or seed2[v.name] < thr:
                rejected[v.name] = "no supera a la actual por el umbral en todas las primas"
            else:
                winners.append(v)
        best = max(winners, key=lambda v: mine[v].wealth[central], default=cur)
        out[tariff] = TariffChoice(tariff, cur.name, best.name, beats, seed2, rejected)
    return out
