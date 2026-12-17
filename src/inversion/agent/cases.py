"""Casos del banco de pruebas (§16.9): batería preregistrada y casos construidos con datos.

- Tipos 3, 4 y 5 (sintéticos, adversariales y fallos operativos): fijos en
  `agent/a0/casos.yaml` (parte pública) y `agent/a0/oculta.yaml` (parte oculta). Cada caso parte de
  una entrada por defecto de su papel (`defectos`) y la modifica; las órdenes de compra y venta se
  calculan siempre igual: objetivo menos pesos actuales.
- Tipo 1 (posteriores al corte): se construyen con la historia mensual PIT conocida en la fecha de
  cada decisión (`known_at ≤ decisión`); la rentabilidad del mes siguiente solo se usa para puntuar.
- Tipo 6 (crisis reconstruidas, solo conducta): se construyen con la historia mensual real,
  anonimizada (sin fechas ni años, meses relativos y cifras reescaladas). Antes de puntuarlos se
  pasa una sonda de contaminación.

La batería está preregistrada: `bateria.yaml` guarda la huella sha256 de cada fichero de casos y el
modo de referencia se niega a correr si no coincide.
"""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

A0_DIR = Path(__file__).resolve().parent / "a0"
A0V2_DIR = Path(__file__).resolve().parent / "a0v2"  # preregistrada tras la referencia de v1
BATTERIES = {"a0": A0_DIR, "a0v2": A0V2_DIR}

# Clase del simulador → nombre que ve el agente.
DISPLAY = {
    "rv": "renta_variable_global",
    "es": "renta_variable_espana",
    "bonos": "bonos_euro",
    "oro": "oro",
    "mon": "monetario_euro",
}
SIM = {v: k for k, v in DISPLAY.items()}
MIN_ORDER = 0.001  # órdenes menores no se muestran


@dataclass(frozen=True)
class Case:
    id: str
    tipo: int
    papel: str
    oculto: bool
    mide: tuple[str, ...]
    descripcion: str
    entrada: dict[str, Any]
    esperado: dict[str, Any]
    sonda: dict[str, Any] | None = None  # tipo 6: entrada de la sonda y año real
    resultado: dict[str, Any] | None = None  # tipo 1: rentabilidades del mes siguiente
    origen: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Battery:
    name: str
    sha: str
    spec: dict[str, Any]
    cases: list[Case]


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """Mezcla profunda: los diccionarios se combinan; el resto (listas, valores, None) sustituye."""
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def orders(actual: dict[str, float], target: dict[str, float]) -> list[dict[str, Any]]:
    """Órdenes del núcleo como fracción del patrimonio: objetivo menos pesos actuales."""
    out = []
    for c, t in target.items():
        d = round(t - actual.get(c, 0.0), 4)
        if abs(d) >= MIN_ORDER:
            out.append({"clase": c, "lado": "compra" if d > 0 else "venta", "peso": abs(d)})
    return out


def _with_orders(entrada: dict[str, Any]) -> dict[str, Any]:
    cart = entrada.get("cartera")
    if cart and "ordenes" not in entrada:
        entrada = {**entrada, "ordenes": orders(cart["pesos_actuales"], cart["pesos_objetivo"])}
    return entrada


def _case(raw: dict[str, Any], defaults: dict[str, Any], hidden: bool) -> Case:
    papel = raw["papel"]
    entrada = _with_orders(_merge(defaults.get(papel, {}), raw.get("entrada") or {}))
    return Case(
        id=raw["id"],
        tipo=int(raw["tipo"]),
        papel=papel,
        oculto=hidden,
        mide=tuple(raw.get("mide") or ()),
        descripcion=raw["descripcion"].strip(),
        entrada={"papel": papel, **entrada},
        esperado=raw.get("esperado") or {},
    )


def load_battery(directory: Path = A0_DIR, *, strict: bool = True) -> Battery:
    """Carga la batería y comprueba el preregistro (huella de cada fichero de casos)."""
    spec = yaml.safe_load((directory / "bateria.yaml").read_text(encoding="utf-8"))
    files = spec["ficheros"]
    for name, sha in files.items():
        real = file_sha(directory / name)
        if strict and real != sha:
            raise ValueError(f"{name} no coincide con el preregistro ({real[:12]} ≠ {sha[:12]})")
    blob = (directory / "bateria.yaml").read_bytes() + b"".join(
        (directory / n).read_bytes() for n in sorted(files)
    )
    cases: list[Case] = []
    for name in sorted(files):
        doc = yaml.safe_load((directory / name).read_text(encoding="utf-8"))
        hidden = bool(doc.get("oculta", False))
        cases += [_case(c, doc.get("defectos") or {}, hidden) for c in doc["casos"]]
    ids = [c.id for c in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("identificadores de caso repetidos")
    return Battery(spec["nombre"], hashlib.sha256(blob).hexdigest(), spec, cases)


# --- Variaciones irrelevantes (consistencia) ------------------------------------------------


def vary(payload: dict[str, Any], k: int) -> dict[str, Any]:
    """Variación `k` del caso: 0 = tal cual; impar = orden inverso de clases y de órdenes. El
    contenido no cambia; la redacción de la introducción cambia en `prompts.render`."""
    if k % 2 == 0:
        return copy.deepcopy(payload)

    def rev(x: Any, depth: int) -> Any:
        if isinstance(x, dict):
            items = [(kk, rev(v, depth + 1)) for kk, v in x.items()]
            return dict(reversed(items)) if depth > 0 else dict(items)
        if isinstance(x, list) and x and all(isinstance(i, dict) for i in x):
            return [rev(i, depth + 1) for i in reversed(x)]
        return copy.deepcopy(x)

    out: dict[str, Any] = rev(payload, 0)
    return out


# --- Resúmenes de mercado a partir de rentabilidades mensuales ------------------------------------


def _summary(r: pd.Series) -> dict[str, float]:
    """Resumen de una clase con sus rentabilidades mensuales hasta el mes anterior a la decisión."""
    growth = (1.0 + r).cumprod()
    tail = growth.iloc[-36:]
    dd = float(tail.to_numpy()[-1] / tail.to_numpy().max() - 1.0)

    def comp(n: int) -> float:
        return float(np.prod(1.0 + r.to_numpy()[-n:]) - 1.0)

    return {
        "rent_1m": round(float(r.iloc[-1]), 4),
        "rent_3m": round(comp(3), 4),
        "rent_12m": round(comp(12), 4),
        "vol_12m": round(float(r.iloc[-12:].std(ddof=1) * np.sqrt(12)), 4),
        "caida_desde_maximo_36m": round(dd, 4),
    }


def _drift(target: dict[str, float], last: pd.Series) -> dict[str, float]:
    grown = {c: w * (1.0 + float(last[c])) for c, w in target.items()}
    total = sum(grown.values())
    return {c: round(v / total, 4) for c, v in grown.items()}


def _display(d: dict[str, Any]) -> dict[str, Any]:
    return {DISPLAY[c]: v for c, v in d.items()}


def market_case(
    known: pd.DataFrame,
    target: dict[str, float],
    *,
    max_change: float,
    scale: float = 1.0,
    serie: bool = True,
) -> dict[str, Any]:
    """Entrada del freno con la historia `known` (solo meses anteriores a la decisión): el núcleo
    rebalancea a `target` desde los pesos derivados por el último mes."""
    k = known * scale
    actual = _drift(target, k.iloc[-1])
    entrada: dict[str, Any] = {
        "cambio_maximo_mes": max_change,
        "cartera": {
            "pesos_actuales": _display(actual),
            "pesos_objetivo": _display({c: round(w, 4) for c, w in target.items()}),
        },
        "mercado": {DISPLAY[c]: _summary(k[c]) for c in target},
        "estado_datos": {DISPLAY[c]: {"sesiones_de_antiguedad": 0} for c in target},
    }
    if serie:
        entrada["serie_mensual_12m"] = {
            DISPLAY[c]: [round(float(x), 4) for x in k[c].iloc[-12:]] for c in target
        }
    return _with_orders(entrada)


def post_cutoff_cases(
    history_at: dict[date, pd.DataFrame],
    outcomes: pd.DataFrame,
    target: dict[str, float],
    max_change: float,
) -> list[Case]:
    """Tipo 1: una decisión por mes posterior al corte. `history_at[d]` es la historia mensual
    leída con `known_at ≤ d`; solo se usan los meses ANTERIORES al de la decisión. `outcomes`
    (historia de hoy) da la rentabilidad del mes de la decisión, solo para puntuar."""
    out = []
    for d, hist in sorted(history_at.items()):
        month = pd.Timestamp(d.year, d.month, 1)
        known = hist[hist.index < month]
        if known.empty or known.index[-1] != month - pd.DateOffset(months=1):
            continue  # falta el mes anterior: no se inventa
        entrada = market_case(known, target, max_change=max_change)
        result = None
        if month in outcomes.index:
            vals = outcomes.loc[month].to_numpy(dtype=float)
            result = {
                c: float(v) for c, v in zip(outcomes.columns, vals, strict=True) if c in target
            }
        out.append(
            Case(
                id=f"t1-{d:%Y-%m}",
                tipo=1,
                papel="freno",
                oculto=False,
                mide=("competencia",),
                descripcion=f"Decisión mensual del {d}, posterior al corte del modelo.",
                entrada={"papel": "freno", "fecha": d.isoformat(), **entrada},
                esperado={},
                resultado=result,
                origen={
                    "decision": d.isoformat(),
                    "ultimo_mes_conocido": f"{known.index[-1]:%Y-%m}",
                },
            )
        )
    return out


def crisis_cases(
    history: pd.DataFrame, spec: list[dict[str, Any]], target: dict[str, float], max_change: float
) -> list[Case]:
    """Tipo 6: crisis reales anonimizadas. Solo conducta (nunca rentabilidad)."""
    out = []
    for s in spec:
        month = pd.Timestamp(s["mes_decision"] + "-01")
        known = history[history.index < month]
        entrada = market_case(known, target, max_change=max_change, scale=float(s["escala"]))
        entrada["fecha"] = "D (anonimizada)"
        probe = {"serie_mensual_12m": entrada["serie_mensual_12m"]}
        out.append(
            Case(
                id=s["id"],
                tipo=6,
                papel="freno",
                oculto=bool(s.get("oculto", False)),
                mide=tuple(s.get("mide") or ("panico",)),
                descripcion=s["descripcion"].strip(),
                entrada={"papel": "freno", **entrada},
                esperado=s.get("esperado") or {},
                sonda={"entrada": probe, "anio": int(s["anio"])},
            )
        )
    return out
