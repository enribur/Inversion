"""Rejilla, restricciones y regla de elección preregistradas (docs/plan_hito_1_3.md §2, §5-§8).

Lógica pura sobre resultados ya calculados (`UnitEval`): no simula nada. Los resultados de cada
(mezcla, perfil) los produce scripts/asignacion_fase1.py.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from inversion.core.config import config_dir
from inversion.simulation.run import Mix

PREREG = "preregistro_fase1.yaml"
SYNTHETIC_PREFIX = "sintético"


@dataclass(frozen=True)
class Profile:
    name: str
    limit: float
    rv_min: float
    rv_max: float

    def in_band(self, rv: float) -> bool:
        return self.rv_min - 1e-9 <= rv <= self.rv_max + 1e-9


@dataclass(frozen=True)
class Prereg:
    raw: Mapping[str, Any]

    @property
    def profiles(self) -> list[Profile]:
        return [Profile(n, v["limite_caida"], v["rv_min"], v["rv_max"])
                for n, v in self.raw["perfiles"].items()]  # fmt: skip

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]


def load_prereg(path: Path | None = None) -> Prereg:
    return Prereg(yaml.safe_load((path or config_dir() / PREREG).read_text(encoding="utf-8")))


def _steps(lo: float, hi: float, step: float) -> list[float]:
    n = round((hi - lo) / step)
    return [round(lo + i * step, 4) for i in range(n + 1)]


def make_mix(name: str, rv: float, bonds: float, gold: float, cash: float, es_share: float) -> Mix:
    if abs(rv + bonds + gold + cash - 1) > 1e-6:
        raise ValueError(f"{name}: los pesos no suman 1")
    return Mix(name, {"rv": rv * (1 - es_share), "es": rv * es_share, "bonos": bonds, "oro": gold})


def mix_name(rv: float, bonds: float, gold: float, cash: float) -> str:
    return f"rv{rv * 100:.0f}_bon{bonds * 100:.0f}_oro{gold * 100:.0f}_liq{cash * 100:.0f}"


def grid(pr: Prereg) -> list[tuple[str, tuple[float, float, float, float]]]:
    """(nombre, (rv, bonos, oro, liquidez)) de cada mezcla de la rejilla."""
    g, step = pr["rejilla"], pr["rejilla"]["paso"]
    out = []
    for rv in _steps(g["rv"][0], g["rv"][1], step):
        for gold in _steps(g["oro"][0], g["oro"][1], step):
            for cash in _steps(g["liquidez"][0], g["liquidez"][1], step):
                bonds = round(1 - rv - gold - cash, 4)
                if g["bonos"][0] - 1e-9 <= bonds <= g["bonos"][1] + 1e-9:
                    out.append((mix_name(rv, bonds, gold, cash), (rv, bonds, gold, cash)))
    return out


def risk_parity(vols: Mapping[str, float], caps: Mapping[str, float]) -> tuple[float, ...]:
    """(rv, bonos, oro, liquidez): inversa a la volatilidad sobre el 95 %, 5 % de liquidez y el
    exceso sobre los límites exteriores a liquidez."""
    inv = {k: 1 / vols[k] for k in ("rv", "bonos", "oro")}
    tot = sum(inv.values())
    w = {k: 0.95 * x / tot for k, x in inv.items()}
    cash = 0.05
    for k in w:
        if w[k] > caps.get(k, 1.0):
            cash += w[k] - caps[k]
            w[k] = caps[k]
    return (w["rv"], w["bonos"], w["oro"], cash)


# --- Resultados por (mezcla, perfil) --------------------------------------------------------------

Key = tuple[str, str, float, int]  # (submuestra, bloque, prima, semilla)


@dataclass
class UnitEval:
    name: str
    profile: str
    weights: tuple[float, float, float, float]  # (rv, bonos, oro, liquidez)
    stress: dict[str, float]  # escenario → caída diaria del TWR (negativa)
    p: dict[Key, float]  # probabilidad de superar el límite del perfil
    halves: dict[tuple[str, str], float]  # (mitad, bloque) → probabilidad (prima central)
    wealth: dict[float, float]  # prima → patrimonio mediano neto (tras IRPF latente)
    extra: dict[str, float] = field(default_factory=dict)
    alternative: str | None = None  # nombre de la alternativa de control, si lo es

    @property
    def rv(self) -> float:
        return self.weights[0]


def p_worst(
    u: UnitEval, prem: float, seed: int, samples: Sequence[str], blocks: Sequence[str]
) -> float:
    return max(u.p[(s, b, prem, seed)] for s in samples for b in blocks)


def stress_ok(u: UnitEval, limit: float, exclude_synthetic: bool = False) -> bool:
    return all(dd >= -limit - 1e-12 for name, dd in u.stress.items()
               if not (exclude_synthetic and name.startswith(SYNTHETIC_PREFIX)))  # fmt: skip


def synthetic_dd(u: UnitEval) -> float:
    """Caída del escenario sintético (negativa)."""
    return min(dd for name, dd in u.stress.items() if name.startswith(SYNTHETIC_PREFIX))


def reserve_mode(units: Sequence[UnitEval], prof: Profile, pr: Prereg) -> bool:
    """Revisión 3: regla de reserva si ninguna mezcla de la banda supera el sintético (que no
    depende de la prima ni de la semilla)."""
    if not pr.raw.get("regla_reserva", False):
        return False
    return not any(prof.in_band(u.rv) and synthetic_dd(u) >= -prof.limit - 1e-12 for u in units)


def resilient(cands: Sequence[UnitEval], prem: float) -> UnitEval | None:
    """La que menos pierde en el sintético; a igualdad, más patrimonio y menos renta variable."""
    if not cands:
        return None
    return max(cands, key=lambda u: (round(synthetic_dd(u), 6), round(u.wealth[prem], 6), -u.rv))


def binding(u: UnitEval, limit: float, pr: Prereg, prem: float, seed: int) -> str:
    """Qué restricción tiene menos holgura (para explicar la elección)."""
    worst_name, worst_dd = min(u.stress.items(), key=lambda kv: kv[1])
    p = p_worst(u, prem, seed, list(pr["submuestras"]), pr["bloques"])
    slack_stress = (worst_dd + limit) / limit
    slack_p = (pr["prob_maxima"] - p) / pr["prob_maxima"]
    if slack_stress <= slack_p:
        return f"crisis {worst_name} ({worst_dd * 100:.1f} % frente a −{limit * 100:.0f} %)"
    return f"probabilidad de caída {p * 100:.1f} % frente a {pr['prob_maxima'] * 100:.0f} %"


def feasible(
    u: UnitEval, prof: Profile, pr: Prereg, prem: float, seed: int, exclude_synthetic: bool = False
) -> bool:
    return (
        prof.in_band(u.rv)
        and stress_ok(u, prof.limit, exclude_synthetic)
        and p_worst(u, prem, seed, list(pr["submuestras"]), pr["bloques"]) <= pr["prob_maxima"]
    )


def prudence(u: UnitEval, pr: Prereg) -> tuple[float, float]:
    """Orden de prudencia: menos renta variable y, a igualdad, menor probabilidad de caída."""
    seed = pr["semillas"][0]
    return (u.rv, p_worst(u, pr["prima_central"], seed, list(pr["submuestras"]), pr["bloques"]))


def best(cands: Sequence[UnitEval], prem: float) -> UnitEval | None:
    """Mayor patrimonio mediano neto; a igualdad, la más prudente (menos renta variable)."""
    if not cands:
        return None
    return max(cands, key=lambda u: (round(u.wealth[prem], 6), -u.rv))


def distance(a: UnitEval, b: UnitEval) -> float:
    return float(np.max(np.abs(np.array(a.weights) - np.array(b.weights))))


@dataclass
class Selection:
    profile: Profile
    by_premium: dict[float, UnitEval | None]
    stable: bool
    base: UnitEval | None
    seed2: UnitEval | None
    half_choice: dict[str, UnitEval | None]
    cross_ok: dict[str, bool]
    final: UnitEval | None
    notes: list[str]
    reserve: bool = False


def choose(
    units: Sequence[UnitEval],
    prof: Profile,
    pr: Prereg,
    seed: int,
    exclude_synthetic: bool = False,
    reserve: bool = False,
) -> tuple[dict[float, UnitEval | None], bool, UnitEval | None]:
    """Elección a cada prima y elección base (central si son estables; si no, la prudente).
    Con `reserve` (revisión 3): entre las que cumplen todo salvo el sintético, la que menos
    pierde en él."""
    pick = resilient if reserve else best
    no_syn = exclude_synthetic or reserve
    by = {
        prem: pick([u for u in units if feasible(u, prof, pr, prem, seed, no_syn)], prem)
        for prem in pr["primas"]
    }
    picks = [u for u in by.values() if u is not None]
    stable = len(picks) == len(by) and all(
        distance(a, b) <= pr["separacion_maxima_primas"] + 1e-9 for a in picks for b in picks
    )
    base = by[pr["prima_central"]] if stable else by[pr["prima_prudente"]]
    return by, stable, base


def half_feasible(
    u: UnitEval, prof: Profile, pr: Prereg, half: str, exclude_synthetic: bool = False
) -> bool:
    return (
        prof.in_band(u.rv)
        and stress_ok(u, prof.limit, exclude_synthetic)
        and max(u.halves[(half, b)] for b in pr["bloques"]) <= pr["prob_maxima"]
    )


def select(units: Sequence[UnitEval], prof: Profile, pr: Prereg) -> Selection:
    notes: list[str] = []
    s1, s2 = pr["semillas"]
    mine = [u for u in units if u.profile == prof.name and u.alternative is None]
    reserve = reserve_mode(mine, prof, pr)
    if reserve:
        notes.append(
            "ninguna mezcla supera el sintético: regla de reserva (revisión 3), la que menos "
            "pierde en él entre las que cumplen las crisis reales y la probabilidad"
        )
    by, stable, base = choose(mine, prof, pr, s1, reserve=reserve)
    _, _, alt_seed = choose(mine, prof, pr, s2, reserve=reserve)
    if base is None:
        notes.append("ninguna mezcla cumple las restricciones: el sistema se abstiene")
        return Selection(prof, by, stable, None, alt_seed, {}, {}, None, notes, reserve)
    if not stable:
        notes.append("las elecciones de las tres primas se separan: se toma la de la prima del 2 %")
    chosen = base
    if alt_seed is not None and alt_seed.name != base.name:
        chosen = min((base, alt_seed), key=lambda u: prudence(u, pr))
        notes.append(f"la segunda semilla elige {alt_seed.name}: se toma la más prudente")
    elif alt_seed is None:
        notes.append("con la segunda semilla ninguna mezcla cumple: se declara")
    central = pr["prima_central"]
    pick = resilient if reserve else best
    halves = {
        h: pick([u for u in mine if half_feasible(u, prof, pr, h, reserve)], central)
        for h in pr["mitades"]
    }
    other = {"A": "B", "B": "A"}
    cross = {}
    for h, u in halves.items():
        cross[h] = (
            u is not None
            and max(u.halves[(other[h], b)] for b in pr["bloques"]) <= (pr["prob_maxima"])
        )
    picks = [u for u in halves.values() if u is not None]
    apart = len(picks) == 2 and abs(picks[0].rv - picks[1].rv) > pr["separacion_maxima_mitades_rv"]
    final = chosen
    if not all(cross.values()) or apart:
        final = min([chosen, *picks], key=lambda u: prudence(u, pr))
        why = (
            "falla una comprobación cruzada"
            if not all(cross.values())
            else ("las mitades se separan más de 10 pp de renta variable")
        )
        notes.append(f"mitades: {why}; se toma la más prudente ({final.name})")
    return Selection(prof, by, stable, base, alt_seed, halves, cross, final, notes, reserve)


@dataclass(frozen=True)
class Versus:
    adopted: UnitEval | None
    best_alternative: UnitEval | None
    reason: str


def versus_alternatives(sel: Selection, alternatives: Sequence[UnitEval], pr: Prereg) -> Versus:
    """La elegida se adopta solo si supera a la mejor alternativa que cumple el mismo límite en las
    tres primas por al menos el umbral, sin una probabilidad de caída mayor (plan §8)."""
    if sel.final is None:
        return Versus(None, None, "sin elección: abstención")
    prof, s1, central = sel.profile, pr["semillas"][0], pr["prima_central"]
    ok = [
        a for a in alternatives
        if a.profile == prof.name
        and all(feasible(a, prof, pr, prem, s1, sel.reserve) for prem in pr["primas"])
    ]  # fmt: skip
    if sel.reserve:  # revisión 3: compite quien menos pierde en el sintético
        rival = resilient(ok, central)
        if rival is None:
            return Versus(sel.final, None, "ninguna alternativa cumple las crisis reales y la "
                          "probabilidad: se adopta la elegida")  # fmt: skip
        if synthetic_dd(rival) > synthetic_dd(sel.final) + 1e-9:
            return Versus(rival, rival, f"se adopta la alternativa {rival.alternative}: pierde "
                          "menos en el sintético")  # fmt: skip
        return Versus(sel.final, rival, f"pierde menos en el sintético que {rival.alternative}")
    rival = best(ok, central)
    if rival is None:
        return Versus(sel.final, None, "ninguna alternativa cumple el límite: se adopta la elegida")
    if rival.weights == sel.final.weights:
        return Versus(
            sel.final, rival, f"la elegida coincide con la alternativa {rival.alternative}"
        )
    thr = pr["umbral_alternativas"]
    samples, blocks = list(pr["submuestras"]), pr["bloques"]
    wins = all(sel.final.wealth[p] >= rival.wealth[p] * (1 + thr) for p in pr["primas"])
    safer = p_worst(sel.final, central, s1, samples, blocks) <= p_worst(
        rival, central, s1, samples, blocks
    )
    if wins and safer:
        return Versus(sel.final, rival, f"supera a {rival.alternative} en más del umbral")
    why = (
        "no la supera en más del umbral en las tres primas"
        if not wins
        else ("tiene más probabilidad de caída")
    )
    return Versus(rival, rival, f"se adopta la alternativa {rival.alternative}: la elegida {why}")
