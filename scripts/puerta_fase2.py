"""Hito 2.7: backtest de la puerta de la Fase 2 (config/preregistro_fase2.yaml, `puerta`).

El pipeline completo es el gemelo del runtime POR EL CIRCUITO DE ENVÍO REAL (`run_twin(...,
via_broker=...)`): libro → caída real → Risk Engine → plan → verificador → títulos al precio
límite →
ejecución solo si el cierre alcanza el límite. Se compara con el motor de la Fase 1.

1. Fidelidad 2010-10 → 2026-11 (4GLD: 8PSG no existe antes de 2020-04): TWR anual y caída máxima,
   tolerancias 0,25 pp y 2 pp. Y 2020-04 → 2026-11 con 8PSG (se publica).
2. Control de la regla (límite del 17 %, tabla S fija, como el 1.6): efecto (con − sin) del pipeline
   frente al del motor, < 0,25 pp de TWR y < 2 pp de caída. Fechas de cambio de escalón publicadas.
3. Coste frente al benchmark en el motor: 1 − patrimonio neto con regla / sin regla ≤ 0,53 % y caída
   con regla ≤ sin regla + 0,1 pp. En el simulador del 1.3 lo midió la Fase 1 con el mismo sistema
   (docs/calidad/2026-12-03_limites_v4.md); el pipeline no cambia el simulador.
4. Límites nunca violados, en el backtest completo y en los 75 arranques escalonados (ventanas
   de 120 meses que empiezan el día 1 de cada mes de 2010-10 a 2016-12, como el 1.4):
   - pesos OBJETIVO dentro de risk_limits.yaml (en emergencia, con los límites de emergencia);
   - peso REAL tras ejecutar cada plan mensual dentro de [mín − banda, máx + banda], desde que el
     patrimonio alcanza la compra mínima / banda (≈ 6.667 €; desviación declarada en plan_fase2.md).
     Por debajo se publica y no suspende.

Declarado: los kill switches no actúan en el backtest (una congelación esperaría al titular, que
aquí no existe; se prueban en los simulacros); el verificador corre en el mismo proceso (mismo
código que en el proceso aparte).

Sexta ejecución (config/preregistro_2_7e.yaml): las variantes A-D y A3 corren todo lo anterior con
sus costes (deslizamiento, comisión mínima) y su precio de ejecución (cierre o apertura), en el
motor y en el gemelo a la vez; deciden A y B, las demás se publican. El motor recibe la liquidez
mínima siempre del sistema (owner_floor), como el plan y el gemelo.

Séptima ejecución (2026-12-17, `--control`): control de regresión con el código actual, sin
cambiar política, preregistro ni tolerancias. NO decide: el veredicto de la puerta sigue siendo el
de la sexta («aceptada por el titular»). Comprueba que los cambios desde el 9-12 no lo alteran.

Uso:  uv run python scripts/puerta_fase2.py           (cuenta: registra en fase2_implementacion)
      uv run python scripts/puerta_fase2.py --control (séptima: control de regresión, no decide)
      uv run python scripts/puerta_fase2.py --smoke   (prueba corta sin registro)
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import asdict, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import integracion_fase1 as IF
import numpy as np
import operativa_fase1 as OP
import pandas as pd
import riesgo_fase1 as RF
import sqlalchemy as sa
import yaml
from dateutil.relativedelta import relativedelta

from inversion.backtest.config import CostConfig, Execution, load_costs, load_tax
from inversion.backtest.data import symbol_ids
from inversion.backtest.engine import decision_as_of
from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT, config_dir
from inversion.db import schema as S
from inversion.guard.killswitch import load_guard_config
from inversion.pit.api import SqlPitReader
from inversion.portfolio.ledger import load, order_ref_of, replay
from inversion.portfolio.orders import owner_floor
from inversion.risk.overlay import SurvivalWeights
from inversion.risk.survival import monthly_tables, survival_table
from inversion.risk.system import System, load_system
from inversion.runtime.daily import Context, last_close_eur, real_twr
from inversion.runtime.twin import run_twin
from inversion.simulation import validate as V
from inversion.simulation.inputs import CLASSES
from inversion.simulation.run import Mix
from inversion.simulation.selection import load_prereg
from inversion.validation.tracking import MlflowTracker, SinRegistro, Tracker

FAMILY = "fase2_implementacion"
LIMITADA = "--limitada" in sys.argv  # octava: preregistro 2.7f (limitada de las 11:00)
CONTROL = "--control" in sys.argv
RUN_NAME = ("ejecucion8_limitada" if LIMITADA else
            "ejecucion7_control" if CONTROL else "ejecucion6")  # fmt: skip
PREREG_E = "preregistro_2_7f.yaml" if LIMITADA else "preregistro_2_7e.yaml"
EXECUTIONS = {"cierre_sesion_siguiente": (Execution.CIERRE_SIGUIENTE, "cierre"),
              "apertura_sesion_siguiente": (Execution.APERTURA_SIGUIENTE, "apertura"),
              "sesion_peor": (Execution.SESION_PEOR, "sesion_peor"),
              "sesion_media": (Execution.SESION_MEDIA, "sesion_media")}  # fmt: skip


def load_variants() -> dict[str, dict[str, Any]]:
    """Las variantes del preregistro 2.7e, en su orden (las de veredicto primero)."""
    doc = yaml.safe_load((config_dir() / PREREG_E).read_text(encoding="utf-8"))
    return {k: v for k, v in doc["variantes"].items() if isinstance(v, dict)}


def variant_costs(base: CostConfig, v: dict[str, Any]) -> CostConfig:
    """Los costes de la configuración con el deslizamiento y la comisión mínima de la variante. La
    configuración ya tiene la comisión del preregistro (3,75 €); A3 la baja a 3 € solo aquí."""
    fija = base.tarifas["ibkr_fija"].model_copy(update={"min_eur": float(v["comision_min_eur"])})
    return base.model_copy(update={"slippage_bp": float(v["deslizamiento_pb"]),
                                   "tarifas": {**base.tarifas, "ibkr_fija": fija}})  # fmt: skip


TABLES = (S.instrument, S.portfolio_event, S.risk_decision, S.order_plan, S.order_submission,
          S.guard_event, S.alert)  # fmt: skip


def metrics(index: pd.Series) -> dict[str, float]:
    idx = index.copy()
    idx.index = pd.to_datetime(idx.index)
    return {"twr": V.annualized(V.month_end(idx)), "caida": V.drawdown_of(idx)}


class Gate:
    def __init__(self, smoke: bool) -> None:
        self.smoke = smoke
        self.system = load_system()
        doc = yaml.safe_load((config_dir() / "sistema_fase1.yaml").read_text(encoding="utf-8"))
        pr14 = load_prereg(config_dir() / "preregistro_1_4.yaml")
        pr15 = yaml.safe_load((config_dir() / "preregistro_1_5.yaml").read_text("utf-8"))
        self.limits = yaml.safe_load((config_dir() / "risk_limits.yaml").read_text("utf-8"))
        self.pre = yaml.safe_load((config_dir() / "preregistro_fase2.yaml").read_text("utf-8"))
        self.db = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
        self.reader = SqlPitReader(self.db, S.metadata)
        self.as_of = IF.source_as_of(self.db)
        self.base = {k: float(v) for k, v in doc["mezcla"].items()}
        st = OP.build_state(self.db, self.reader, self.as_of, pr14)
        self.rets = st.history.returns[list(CLASSES)]
        self.steps = IF.system_ladder(doc, self.base)
        df, _q, _w, self.market, current, _sw = RF.load_data(self.db, pr15)
        df = df[list(CLASSES)]
        self.daily = {ts.date(): row for ts, row in zip(pd.DatetimeIndex(df.index), df.to_numpy(),
                                                         strict=True)}  # fmt: skip
        gold = {g: symbol_ids(self.db, [g])[g] for g in ("4GLD.XETRA", "8PSG.XETRA")}
        self.ids4 = {**{k: current[k] for k in CLASSES}, "oro": gold["4GLD.XETRA"]}
        self.ids8 = {**{k: current[k] for k in CLASSES}, "oro": gold["8PSG.XETRA"]}
        self.s_by_month = monthly_tables(self.rets, self.steps, self.system.horizon,
                                         pd.period_range("2010-10", "2026-11",
                                                         freq="M"))  # fmt: skip
        s_full = survival_table(self.rets.to_numpy(), self.steps, self.system.horizon)
        self.s_const = {k: s_full for k in self.s_by_month}
        self.s_calm = {k: np.zeros(len(self.steps)) for k in self.s_by_month}
        self.guard = load_guard_config()
        self.set_variant(
            "config",
            {
                "ejecucion": "cierre_sesion_siguiente",
                "deslizamiento_pb": load_costs().slippage_bp,
                "comision_min_eur": load_costs().tarifas["ibkr_fija"].min_eur,
            },
        )
        self.tracker: Tracker | MlflowTracker
        if smoke:
            self.tracker = SinRegistro("prueba de humo de la puerta de la Fase 2")
        else:
            self.tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], self.db, FAMILY,
                                         f"as_of={datetime.now(UTC).isoformat()}")  # fmt: skip

    def set_variant(self, name: str, v: dict[str, Any]) -> None:
        """Costes y precio de ejecución de una variante, para el motor y el gemelo a la vez."""
        self.variant = name
        self.costs = variant_costs(load_costs(), v)
        self.exec_engine, self.exec_twin = EXECUTIONS[v["ejecucion"]]

    # --- Motor de la Fase 1 ---------------------------------------------------------------------

    def engine(self, win: tuple[date, date], ids: dict[str, int], s_map: dict[Any, Any] | None,
               max_dd: float, tag: str) -> tuple[Any, SurvivalWeights | None]:  # fmt: skip
        strat = None
        if s_map is not None:
            strat = SurvivalWeights(CLASSES, ids, self.steps, self.daily, s_map, max_dd,
                                    self.system.max_change, name=f"puerta2:{tag}")  # fmt: skip
        res = V.engine_run(self.market, self.reader, ids, Mix("sistema_fase1", self.base),
                           self.tracker, fractional=False, limits=True, tariff=self.system.tariff,
                           min_order=self.system.min_order_eur,
                           configuracion=f"puerta_fase2:{self.variant}:{tag}",
                           window=win, strategy=strat,
                           min_liquidity=self.system.min_cash,
                           spain_cap=self.system.spain_cap,
                           class_cap=self.system.class_cap,
                           cap_band=self.system.cap_band, costs=self.costs,
                           execution=self.exec_engine,
                           **asdict(owner_floor(self.system, ids)))  # fmt: skip
        return res, strat

    # --- Pipeline (gemelo por el circuito real) -------------------------------------------------

    def pipeline(self, win: tuple[date, date], ids: dict[str, int], s_map: dict[Any, Any],
                 system: System | None = None) -> dict[str, Any]:  # fmt: skip
        system = system or self.system
        tables = {f"{y:04d}-{m:02d}": s for (y, m), s in s_map.items()}
        ctx = Context(self.market, self.reader, ids, self.costs, load_tax(), tables,
                      execution=self.exec_twin)  # fmt: skip
        days = self.market.sessions(*win)
        db = sa.create_engine("sqlite://")
        for t in TABLES:
            t.create(db)
        subs: list[Any] = []
        outs = run_twin(db, "p", system, ctx, days, 100.0, 250.0, via_broker=self.guard,
                        on_submit=lambda d, s: subs.append(s))  # fmt: skip
        with db.connect() as conn:
            events = load(conn, "p", decision_as_of(days[-1]))
            sent = conn.execute(sa.select(sa.func.count()).where(
                S.order_submission.c.status == "enviada")).scalar() or 0  # fmt: skip
        idx = real_twr(events, ctx, days[-1])
        return {"ctx": ctx, "days": days, "outs": outs, "events": events, "system": system,
                "subs": subs, "sent": int(sent), **metrics(idx),
                "operaciones": sum(1 for e in events if e.kind.value in ("compra", "venta")),
                "bloqueos": [(s.day, s.blocked, s.reasons[:2]) for s in subs
                             if s.blocked not in (None, "plan caducado")],
                "recortes": sum(len(s.adjusted) for s in subs),
                "escalones": [(o.day, o.decision.step) for o in outs
                              if o.decision.changed]}  # fmt: skip

    # --- Límites --------------------------------------------------------------------------------

    def _real_weights(self, run: dict[str, Any], at: date, emergency: bool, bounds: Any,
                      by_class: Any) -> tuple[float, list[tuple[str, float]]]:  # fmt: skip
        """(patrimonio, clases fuera de [mín − banda, máx + banda]) al cierre de `at`."""
        ctx: Context = run["ctx"]
        band = V.BAND
        spain_hi = float(self.limits["spain_band_within_equity"]["max"])
        st = replay([e for e in run["events"] if e.valid_from <= at], ctx.tax_cfg, until=at)
        inv_ids = {v: k for k, v in ctx.ids.items()}
        px = {iid: last_close_eur(ctx.market, iid, at) for iid in st.positions()}
        if any(v is None for v in px.values()):  # sin precio no se valora a 0: no se mide
            return 0.0, []
        vals = {inv_ids[iid]: q * float(px[iid] or 0.0) for iid, q in st.positions().items()}
        nav = st.cash + sum(vals.values())
        if nav <= 0:
            return nav, []
        w = by_class({c: v / nav for c, v in vals.items()})
        w["liquidez"] = w.get("liquidez", 0.0) + st.cash / nav
        bad = []
        for cls in self.limits["outer_limits"]:
            lo, hi = bounds(cls, emergency)
            x = w.get(cls, 0.0)
            if not lo - band - 1e-9 <= x <= hi + band + 1e-9:
                bad.append((cls, round(x, 3)))
        eq_r = w.get("renta_variable", 0.0)
        if eq_r > 0 and vals.get("es", 0.0) / nav / eq_r > spain_hi + band + 1e-9:
            bad.append(("España", round(vals.get("es", 0.0) / nav / eq_r, 3)))
        return nav, bad

    def check_limits(self, run: dict[str, Any]) -> dict[str, Any]:
        system: System = run["system"]
        lim, band = self.limits, V.BAND
        outer = lim["outer_limits"]
        spain_hi = float(lim["spain_band_within_equity"]["max"])
        min_liq = float(lim["min_liquidity"])
        floor = system.min_order_eur / band  # desviación declarada: ≈ 6.667 €
        lc = {c: system.limit_class[c].value for c in system.classes}

        def bounds(cls: str, emergency: bool) -> tuple[float, float]:
            lo, hi = float(outer[cls]["min"]), float(outer[cls]["max"])
            if emergency and cls == "renta_variable":
                lo = float(lim["drawdown"]["emergency_min_equity"])
            if emergency and cls == "liquidez":
                hi = float(lim["drawdown"]["emergency_max_liquidity"])
            return lo, hi

        def by_class(w: dict[str, float]) -> dict[str, float]:
            out: dict[str, float] = {}
            for c, x in w.items():
                out[lc[c]] = out.get(lc[c], 0.0) + x
            return out

        target_bad, real_bad, real_below, checked = [], [], [], 0
        real_bad_orig: list[Any] = []
        days = run["days"]
        for o in run["outs"]:
            d = o.decision
            if d.abstain:
                continue
            g = by_class(d.targets)
            eq = g.get("renta_variable", 0.0)
            for cls, x in g.items():
                lo, hi = bounds(cls, d.emergency)
                if not lo - 1e-9 <= x <= hi + 1e-9:
                    target_bad.append((o.day, cls, round(x, 4)))
            if g.get("liquidez", 0.0) < min_liq - 1e-9:
                target_bad.append((o.day, "liquidez mínima", round(g.get("liquidez", 0.0), 4)))
            es = d.targets.get("es", 0.0)
            if eq > 0 and es / eq > spain_hi + 1e-9:
                target_bad.append((o.day, "España", round(es / eq, 4)))
            # Peso real cuando terminan las órdenes del plan mensual (corrección declarada en el
            # preregistro 2.7b): al cierre de la sesión en que se han ejecutado todas o, si alguna
            # no se ejecuta, al caducar (GTD: quinta sesión tras el plan). Sin órdenes, la sesión
            # siguiente al plan.
            if o.plan is None or o.plan.abstain:
                continue
            i = days.index(o.day)
            if i + 1 >= len(days):
                continue
            refs = {x.order_ref for x in o.plan.orders}  # solo las ejecuciones de ESTE plan
            n_orders = len(refs)
            last = min(i + self.guard.retry_sessions, len(days) - 1) if n_orders else i + 1
            ex = days[last]
            for j in range(i + 1, last + 1):
                done = {
                    order_ref_of(e.ref)
                    for e in run["events"]
                    if order_ref_of(e.ref) in refs and e.valid_from <= days[j]
                }
                if len(done) >= n_orders:
                    ex = days[j]
                    break
            # Preregistro 2.7c: se publican las dos medidas; la condición se evalúa con B.
            for when, at in (("b", ex), ("original", days[i + 1])):
                nav, bad = self._real_weights(run, at, o.decision.emergency, bounds, by_class)
                if nav <= 0:
                    continue
                if when == "original":
                    if nav >= floor and bad:
                        real_bad_orig.append((at, round(nav), bad))
                    continue
                if nav >= floor:
                    checked += 1
                    if bad:
                        real_bad.append((at, round(nav), bad))
                elif bad:
                    real_below.append((at, round(nav), bad))
        return {"objetivo_fuera": target_bad, "real_fuera": real_bad,
                "real_fuera_original": real_bad_orig, "real_bajo_umbral": real_below,
                "planes_comprobados": checked, "umbral": floor}  # fmt: skip


def windows(smoke: bool) -> list[tuple[date, date]]:
    starts = pd.date_range("2010-10-01", "2016-12-01", freq="MS")
    if smoke:
        starts = starts[:: len(starts) // 2][:2]
    out = []
    for s in starts:
        s0 = s.date()
        e = s0 + relativedelta(months=120) - relativedelta(days=1)
        out.append((s0, e))
    return out


def open_equals_close(G: Gate, win: tuple[date, date]) -> dict[str, dict[str, float]]:
    """Por ETF: parte de las sesiones con apertura igual al cierre (la apertura no informa: D no
    aproxima la ejecución en sesión) y sin apertura (el motor usa el cierre)."""
    out = {}
    names = {i: n for n, i in symbol_ids(G.db, ["EUNL.XETRA", "LYXIB.MC", "SXRP.XETRA",
                                                 "4GLD.XETRA", "8PSG.XETRA",
                                                 "XEON.XETRA"]).items()}  # fmt: skip
    for iid, name in names.items():
        bars = [b for d, b in G.market.bars.get(iid, {}).items() if win[0] <= d <= win[1]]
        if not bars:
            continue
        with_open = [b for b in bars if b.open is not None]
        same = sum(1 for b in with_open if abs(float(b.open or 0.0) - b.close) < 1e-9)
        out[name] = {"sesiones": float(len(bars)),
                     "igual": same / len(with_open) if with_open else float("nan"),
                     "sin_apertura": 1 - len(with_open) / len(bars)}  # fmt: skip
    return out


def main(smoke: bool) -> Path:
    if not smoke:
        require_clean_tree()
    t0 = time.time()
    G = Gate(smoke)
    pre_e = yaml.safe_load((config_dir() / PREREG_E).read_text(encoding="utf-8"))
    variants = load_variants()
    fija = load_costs().tarifas["ibkr_fija"].min_eur
    if any(v["papel"] == "veredicto" and float(v["comision_min_eur"]) != fija
           for v in variants.values()):  # fmt: skip
        raise SystemExit(f"config/costes.yaml (mínimo {fija} €) no es la del preregistro 2.7e")
    results: dict[str, dict[str, Any]] = {}
    for name, v in variants.items():
        G.set_variant(name, v)
        print(f"=== variante {name}: {v} ({time.time() - t0:.0f} s)", flush=True)
        results[name] = {"def": v, **run_variant(G, smoke, t0)}
    oc = open_equals_close(G, (date(2010, 10, 1), date(2026, 11, 30)))
    secs = time.time() - t0
    out_dir = Path(os.environ.get("SCRATCH", "/tmp")) if smoke else REPO_ROOT / "docs" / "calidad"
    out = (
        out_dir
        / f"{datetime.now(UTC).date()}_puerta_fase2_{RUN_NAME}{'_smoke' if smoke else ''}.md"
    )
    out.write_text(render_all(results, oc, G, pre_e, smoke, secs), encoding="utf-8")
    print(out)
    return out


def run_variant(G: Gate, smoke: bool, t0: float) -> dict[str, Any]:
    full = (date(2024, 1, 2), date(2026, 11, 30)) if smoke else (date(2010, 10, 1),
                                                                  date(2026, 11, 30))  # fmt: skip
    recent = (date(2025, 1, 2), date(2026, 11, 30)) if smoke else (date(2020, 4, 1),
                                                                    date(2026, 11, 30))  # fmt: skip
    R: dict[str, Any] = {"as_of": G.as_of, "full": full, "recent": recent}
    sysdd = G.system.max_dd
    # 1. Fidelidad
    fid = {}
    for name, win, ids in (("2010-2026 (4GLD)", full, G.ids4), ("2020-2026 (8PSG)", recent,
                                                                 G.ids8)):  # fmt: skip
        res, _ = G.engine(win, ids, G.s_by_month, sysdd, f"fidelidad:{name}")
        p = G.pipeline(win, ids, G.s_by_month)
        e = metrics(V.twr_series(res))
        fid[name] = {"motor": {**e, "operaciones": len(res.trades)}, "pipeline": p}
        print(name, e, {k: p[k] for k in ("twr", "caida", "operaciones")}, flush=True)
    R["fidelidad"] = fid
    # 2. Control de la regla
    ctrl_sys = replace(G.system, max_dd=0.17)
    er, es_ = G.engine(full, G.ids4, G.s_const, 0.17, "control:con")
    ec, _ = G.engine(full, G.ids4, G.s_calm, 0.17, "control:sin")
    pr = G.pipeline(full, G.ids4, G.s_const, ctrl_sys)
    pc = G.pipeline(full, G.ids4, G.s_calm, ctrl_sys)
    me_r, me_c = metrics(V.twr_series(er)), metrics(V.twr_series(ec))
    R["control"] = {
        "motor": {"con": me_r, "sin": me_c, "cambios": list(es_.log) if es_ else []},
        "pipeline": {"con": {k: pr[k] for k in ("twr", "caida")},
                     "sin": {k: pc[k] for k in ("twr", "caida")}, "cambios": pr["escalones"],
                     "bloqueos": pr["bloqueos"] + pc["bloqueos"]},
    }  # fmt: skip
    print("control", R["control"]["motor"]["con"], R["control"]["pipeline"]["con"], flush=True)
    # 3. Coste frente al benchmark (motor)
    rw, _ = G.engine(full, G.ids4, G.s_by_month, sysdd, "coste:con_regla")
    bm, _ = G.engine(full, G.ids4, None, sysdd, "coste:benchmark")
    R["coste"] = {"con": float(rw.after_tax_value), "sin": float(bm.after_tax_value),
                  "caida_con": V.drawdown_of(V.twr_series(rw)),
                  "caida_sin": V.drawdown_of(V.twr_series(bm))}  # fmt: skip
    # 4. Límites: backtest completo (el de la fidelidad) y arranques escalonados
    lims = {"completo": G.check_limits(fid["2010-2026 (4GLD)"]["pipeline"])}
    stag = []
    for k, win in enumerate(windows(smoke)):
        p = G.pipeline(win, G.ids4, G.s_by_month)
        c = G.check_limits(p)
        stag.append({"win": win, **c, "bloqueos": p["bloqueos"], "twr": p["twr"],
                     "caida": p["caida"]})  # fmt: skip
        print(f"arranque {k + 1}: {win[0]} objetivo_fuera={len(c['objetivo_fuera'])} "
              f"real_fuera={len(c['real_fuera'])} bloqueos={len(p['bloqueos'])} "
              f"({time.time() - t0:.0f} s)", flush=True)  # fmt: skip
    lims["arranques"] = stag
    R["limites"] = lims
    R["secs"] = time.time() - t0
    return R


def pp(x: float) -> str:
    return f"{x * 100:+.2f} pp"


def render(
    R: dict[str, Any], pre: dict[str, Any], smoke: bool
) -> tuple[str, list[tuple[str, bool]]]:
    """Los cuatro criterios de una variante (encabezados de nivel 3) y sus veredictos."""
    tol = pre["puerta"][0]["fidelidad"]["tolerancias"]
    t_twr, t_dd = float(tol["twr_anual_pp"]) / 100, float(tol["caida_maxima_pp"]) / 100
    cmax = float(pre["puerta"][1]["coste_frente_al_benchmark"]["patrimonio_neto_maximo"])
    L: list[str] = []
    a = L.append
    verdicts: list[tuple[str, bool]] = []
    a("### 1. Fidelidad")
    a("")
    a("| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | "
      "Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |")  # fmt: skip
    a("|---|---|---|---|---|---|---|---|---|---|")
    for name, f in R["fidelidad"].items():
        e, p = f["motor"], f["pipeline"]
        dt, dd = p["twr"] - e["twr"], p["caida"] - e["caida"]
        a(f"| {name} | {e['twr']:.2%} | {p['twr']:.2%} | {pp(dt)} | {e['caida']:.1%} | "
          f"{p['caida']:.1%} | {pp(dd)} | {e['operaciones']} / {p['operaciones']} | "
          f"{len(p['bloqueos'])} | {p['recortes']} |")  # fmt: skip
        if name.startswith("2010"):
            verdicts.append(("fidelidad (2010-2026)", abs(dt) < t_twr and abs(dd) < t_dd))
    a("")
    c = R["control"]
    eff_e = {k: c["motor"]["con"][k] - c["motor"]["sin"][k] for k in ("twr", "caida")}
    eff_p = {k: c["pipeline"]["con"][k] - c["pipeline"]["sin"][k] for k in ("twr", "caida")}
    a("### 2. Control de la regla (límite del 17 %, tabla S fija)")
    a("")
    a("| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |")
    a("|---|---|---|---|")
    a(f"| Motor | {pp(eff_e['twr'])} | {pp(eff_e['caida'])} | {len(c['motor']['cambios'])} |")
    a(f"| Pipeline | {pp(eff_p['twr'])} | {pp(eff_p['caida'])} | "
      f"{len(c['pipeline']['cambios'])} |")  # fmt: skip
    a("")
    d_twr, d_dd = eff_p["twr"] - eff_e["twr"], eff_p["caida"] - eff_e["caida"]
    a(f"Diferencia de efectos: TWR {pp(d_twr)} (tolerancia {t_twr * 100:.2f} pp), caída "
      f"{pp(d_dd)} (tolerancia {t_dd * 100:.1f} pp).")  # fmt: skip
    verdicts.append(("control de la regla", abs(d_twr) < t_twr and abs(d_dd) < t_dd))
    a("")
    a("- Cambios del motor: " + ", ".join(f"{d} → {k}" for d, k, *_ in c["motor"]["cambios"]))
    a("- Cambios del pipeline: " + ", ".join(f"{d} → {k}" for d, k in c["pipeline"]["cambios"]))
    a("  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).")
    if c["pipeline"]["bloqueos"]:
        a(f"- Bloqueos del envío en el control: {c['pipeline']['bloqueos'][:5]}")
    a("")
    k = R["coste"]
    cost = 1 - k["con"] / k["sin"]
    a("### 3. Coste frente al benchmark (motor, 2010-2026)")
    a("")
    a(f"- Patrimonio neto tras IRPF: con regla {k['con']:,.2f} €, sin regla {k['sin']:,.2f} € → "
      f"coste {cost:.3%} (máximo {cmax:.2%}).".replace(",", "X").replace(".", ",")
      .replace("X", "."))  # fmt: skip
    a(f"- Caída: con regla {k['caida_con']:.2%}, sin regla {k['caida_sin']:.2%} (máximo: sin "
      "regla + 0,1 pp).")  # fmt: skip
    a("- Simulador del 1.3: medido en la Fase 1 con el mismo sistema "
      "(docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).")  # fmt: skip
    verdicts.append(("coste frente al benchmark",
                     cost <= cmax + 1e-12
                     and k["caida_con"] >= k["caida_sin"] - 0.001))  # fmt: skip
    a("")
    a("### 4. Límites nunca violados")
    a("")
    lc = R["limites"]["completo"]
    st = R["limites"]["arranques"]
    a(f"Peso real comprobado desde {lc['umbral']:,.0f} € de patrimonio (desviación declarada).")
    a(
        "Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o "
        "caducadas a las 5 sesiones (corrección de la medida declarada en "
        "`config/preregistro_2_7b.yaml`). Se publica también la medida original (cierre de la "
        "sesión siguiente al plan), como exige `config/preregistro_2_7c.yaml`; la condición se "
        "evalúa con la primera."
    )
    a("")
    a("| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | "
      "Peso real fuera (medida original) | Fuera por debajo del umbral (se publica) | "
      "Bloqueos del envío |")  # fmt: skip
    a("|---|---|---|---|---|---|---|")
    a(f"| Backtest completo | {len(lc['objetivo_fuera'])} | {lc['planes_comprobados']} | "
      f"{len(lc['real_fuera'])} | {len(lc['real_fuera_original'])} | "
      f"{len(lc['real_bajo_umbral'])} | "
      f"{len(R['fidelidad']['2010-2026 (4GLD)']['pipeline']['bloqueos'])} |")  # fmt: skip
    a(
        f"| {len(st)} arranques escalonados | {sum(len(x['objetivo_fuera']) for x in st)} | "
        f"{sum(x['planes_comprobados'] for x in st)} | {sum(len(x['real_fuera']) for x in st)} | "
        f"{sum(len(x['real_fuera_original']) for x in st)} | "
        f"{sum(len(x['real_bajo_umbral']) for x in st)} | {sum(len(x['bloqueos']) for x in st)} |"
    )
    a("")
    bad = [(x["win"][0], x["real_fuera"][:2]) for x in st if x["real_fuera"]]
    for w0, b in bad[:10]:
        a(f"- Arranque {w0}: {b}")
    if lc["real_fuera"]:
        a(f"- Completo: {lc['real_fuera'][:5]}")
    orig = [(x["win"][0], x["real_fuera_original"][:2]) for x in st if x["real_fuera_original"]]
    for w0, b in orig[:10]:
        a(f"- (medida original) Arranque {w0}: {b}")
    if lc["objetivo_fuera"]:
        a(f"- Objetivos fuera (completo): {lc['objetivo_fuera'][:5]}")
    ok_lim = (not lc["objetivo_fuera"] and not lc["real_fuera"]
              and not any(x["objetivo_fuera"] or x["real_fuera"] for x in st))  # fmt: skip
    verdicts.append(("límites nunca violados", ok_lim))
    twr = [x["twr"] for x in st]
    a("")
    a(f"TWR de los arranques: mediana {np.median(twr):.2%}, p10 {np.percentile(twr, 10):.2%}, "
      f"p90 {np.percentile(twr, 90):.2%}; peor caída "
      f"{min(x['caida'] for x in st):.1%}.")  # fmt: skip
    a("")
    return "\n".join(L), verdicts


def render_all(results: dict[str, dict[str, Any]], oc: dict[str, dict[str, float]], G: Gate,
               pre_e: dict[str, Any], smoke: bool, secs: float) -> str:  # fmt: skip
    L: list[str] = []
    a = L.append
    if LIMITADA:
        a(f"# Puerta de la Fase 2: octava ejecución, LIMITADA DE LAS 11:00 (preregistro 2.7f) — "
          f"{datetime.now(UTC).date()}")  # fmt: skip
        a("")
        a("La ejecución real (limitada del día a las 11:00, collar del 3 %) nunca se validó en el "
          "backtest. Con solo apertura y cierre diarios, el precio de las 11:00 se aproxima con el "
          "peor de los dos para cada operación (E, decide) y con su media (F, se publica). Misma "
          "política y tolerancias; criterios y regla de parada en config/preregistro_2_7f.yaml.")
        a("")
    elif CONTROL:
        a(f"# Puerta de la Fase 2: séptima ejecución, CONTROL DE REGRESIÓN (no decide) — "
          f"{datetime.now(UTC).date()}")  # fmt: skip
        a("")
        a("Mismo preregistro (2.7e), misma política y mismas tolerancias que la sexta, con el "
          "código actual. No decide: el veredicto sigue siendo el de la sexta («aceptada por el "
          "titular»). Las diferencias se explican en el informe de la puerta de la Fase 3.")
        a("")
    else:
        a(f"# Puerta de la Fase 2: sexta ejecución (preregistro 2.7e) — {datetime.now(UTC).date()}")
    a("")
    if smoke:
        a("**PRUEBA (smoke): ventanas cortas, no registrada. No vale como puerta.**")
        a("")
    a(f"Datos `as_of={G.as_of.isoformat()}`. Pipeline = gemelo del runtime por el circuito de "
      "envío real (verificador, títulos al precio límite, ejecución solo si el precio de la "
      "variante alcanza el límite). Motor y gemelo con los mismos costes, el mismo precio de "
      "ejecución y la liquidez mínima siempre. 100 € iniciales y 250 €/mes. Tiempo total: "
      f"{secs / 60:.0f} min. Es la ejecución número "
      f"{'ocho' if LIMITADA else 'siete' if CONTROL else 'seis'} sobre el "
      "mismo recorrido.")  # fmt: skip
    a("")
    sections, table = [], []
    for name, r in results.items():
        text, verdicts = render(r, G.pre, smoke)
        v = r["def"]
        ok = all(x for _, x in verdicts)
        table.append((name, v, verdicts, ok))
        sections.append(f"## Variante {name}: {v['ejecucion'].replace('_', ' ')}, "
                        f"{v['deslizamiento_pb']:g} pb, comisión mínima "
                        f"{v['comision_min_eur']:.2f} € ({v['papel'].replace('_', ' ')})\n\n"
                        + text)  # fmt: skip
    crit = [n for n, _ in table[0][2]]
    a("## Resumen")
    a("")
    a("| Variante | Ejecución | Deslizamiento | Comisión mín. | Papel | " + " | ".join(crit) + " |")
    a("|---|---|---|---|---|" + "---|" * len(crit))
    for name, v, verdicts, _ok in table:
        marks = " | ".join("✔" if x else "✘" for _, x in verdicts)
        how, role = v["ejecucion"].split("_")[0], v["papel"].replace("_", " ")
        a(f"| {name} | {how} | {v['deslizamiento_pb']:g} pb | "
          f"{v['comision_min_eur']:.2f} € | {role} | {marks} |")  # fmt: skip
    a("")
    fid = {n: r["fidelidad"]["2010-2026 (4GLD)"]["pipeline"] for n, r in results.items()}
    a("TWR anual y caída máxima del pipeline 2010-2026: " + "; ".join(
        f"{n} {p['twr']:.2%} / {p['caida']:.1%}" for n, p in fid.items()) + ".")  # fmt: skip
    if "A" in fid and "A3" in fid:
        eff = pp(fid["A"]["twr"] - fid["A3"]["twr"])
        a(f"Efecto de la comisión (A − A3, 3,75 € frente a 3 €): {eff} de TWR anual.")
    a("")
    decide = [(n, ok) for n, v, _, ok in table if v["papel"] == "veredicto"]
    a("## Veredicto (variantes A y B)")
    a("")
    for n, ok in decide:
        a(f"- {'✔' if ok else '✘'} variante {n}")
    a("")
    a("Regla del preregistro: si los límites vuelven a fallar solo por las mismas causas que en "
      "la quinta ejecución, la puerta queda «aceptada por el titular», no superada. Si A o B "
      "fallan por otra causa, decide el titular; no se cambia la política para rescatarla. "
      "Los 10 simulacros preregistrados pasan como tests "
      "(`tests/unit/test_drills_fase2.py`).")  # fmt: skip
    a("")
    a("## Variante D: cuánto informa la apertura")
    a("")
    a("| ETF | Sesiones 2010-2026 | Apertura igual al cierre | Sin apertura (se usa el cierre) |")
    a("|---|---|---|---|")
    for etf, x in oc.items():
        a(f"| {etf} | {x['sesiones']:.0f} | {x['igual']:.1%} | {x['sin_apertura']:.1%} |")
    a("")
    a("Donde la apertura es igual al cierre o falta, D ejecuta al cierre. D no decide: la "
      "apertura no aproxima la ejecución a las 11:00 (preregistro).")  # fmt: skip
    a("")
    L.extend(sections)
    return "\n".join(L)


if __name__ == "__main__":
    main("--smoke" in sys.argv)
