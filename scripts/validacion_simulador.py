"""Validación del simulador de asignación (hito 1.2, familia `validacion_motor`).

Solo mezclas ya vistas en la Fase 0 (60/40 y cartera permanente). Escribe
docs/calidad/<fecha>_simulador.md. Exige el árbol limpio: los ensayos no quedan como borrador.
"""

from __future__ import annotations

import os
import time
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import sqlalchemy as sa

from inversion.backtest.config import load_costs
from inversion.backtest.data import load_market, symbol_ids
from inversion.backtest.engine import BacktestResult
from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.simulation import run as R
from inversion.simulation import validate as V
from inversion.simulation.inputs import CLASSES, Expectations, History, latest_rates, load_history
from inversion.simulation.policy import max_drawdown
from inversion.validation.tracking import MlflowTracker, count_trials

FAMILY = "validacion_motor"
SYMBOLS = {"rv": "EUNL.XETRA", "es": "LYXIB.MC", "bonos": "SXRP.XETRA", "oro": "4GLD.XETRA"}
PREMIUMS = (0.02, 0.035, 0.05)
LIMIT = 0.25


def pct(x: float, d: int = 1) -> str:
    return f"{x * 100:.{d}f} %".replace(".", ",")


def eur(x: float) -> str:
    return f"{x:,.0f} €".replace(",", ".")


def main() -> Path:
    require_clean_tree()
    as_of = datetime.now(UTC)
    tax_year = as_of.year
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    snapshot = f"as_of={as_of.isoformat(timespec='seconds')}"
    tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY, snapshot)

    history = load_history(engine, reader, as_of)
    estr, bond_yield = latest_rates(reader, as_of)
    ids = symbol_ids(engine, list(SYMBOLS.values()))
    cls = {k: ids[s] for k, s in SYMBOLS.items()}
    market = load_market(engine, list(cls.values()), date(2009, 1, 1), V.END)
    costs = load_costs()
    val_cls = {k: cls[k] for k in ("rv", "bonos", "oro")}
    hs_val = V.half_spreads(costs, market, val_cls, market.sessions(V.START, V.END))
    recent = market.sessions(date(V.END.year - 1, V.END.month, 1), V.END)
    hs_now = V.half_spreads(costs, market, cls, recent)

    # a) Simulador frente al motor diario.
    comps: list[V.EngineComparison] = []
    for mix in V.VALIDATION_MIXES:
        for frac in (True, False):
            res = V.engine_run(market, reader, val_cls, mix, tracker, fractional=frac)
            c = V.compare(history, mix, res, hs_val, "fracciones" if frac else "titulos_enteros")
            comps.append(c)
        sim_idx, _, _ = V.sim_history_run(history, mix, hs_val)
        tracker.record_series(
            configuracion=f"simulador_vs_motor:{mix.name}",
            variante="simulador",
            params={**V.params_of(mix), "medio_spread_pb": hs_val},
            metrics={"cagr": V.annualized(sim_idx), "caida_max": V.drawdown_of(sim_idx)},
            returns=sim_idx.pct_change().dropna(),
        )
    # Margen diario frente a mensual, con capital grande.
    margin_runs = {
        mix.name: V.engine_run(
            market, reader, val_cls, mix, tracker, fractional=True, capital=100_000.0
        )
        for mix in V.VALIDATION_MIXES
    }
    margin = V.fit_margin(margin_runs)

    # b) Calibración del generador.
    calib = V.calibrate(history, hs_now, LIMIT, R.PATHS, tax_year)
    tracker.record_series(
        configuracion="calibracion_generador:60_40",
        variante=None,
        params={"limite": LIMIT, "trayectorias": R.PATHS, "semilla": R.SEED},
        metrics={
            "proporcion_historica": calib.historical_share,
            "ic_bajo": calib.ci_low,
            "ic_alto": calib.ci_high,
            **{f"bootstrap_{k}": x for k, x in calib.bootstrap_share.items()},
        },
        returns=pd.Series(dtype=float),
    )

    # Trayectorias de las mezclas ya vistas, con las tres primas y las dos longitudes de bloque.
    boot: list[tuple[str, float, R.MixOutcome, float]] = []
    timings = []
    for mix in V.VALIDATION_MIXES:
        # Sin límites exteriores: el 60/40 ya pasa el techo del 50 % (los límites rigen en el 1.3).
        spec = R.base_spec(mix, hs_now, tax_year, caps=None, group_caps=())
        for prem in PREMIUMS:
            annual = Expectations(estr, bond_yield, prem).annual(history.drag)
            for block in R.BLOCKS:
                t = time.perf_counter()
                sim = R.simulate_mix(history, annual, estr, mix, spec, block=block)
                timings.append(time.perf_counter() - t)
                out = R.summarize(sim, mix, block, margin, LIMIT, R.MONTHS)
                raw = float((max_drawdown(sim.twr) < -LIMIT).mean())
                out.extra.update({"p_caida_sin_margen": raw, "prima": prem})
                R.record(
                    tracker, out, sim, configuracion=f"simulador:{mix.name}",
                    variante=f"prima_{prem:.3f}_bloque_{block}",
                    params={"prima": prem, "rent_esperada": dict(zip(CLASSES, annual, strict=True)),
                            "estr": estr, "bono_5a": bond_yield, "margen": margin.points},
                    origin=as_of.date().replace(day=1),
                )  # fmt: skip
                boot.append((mix.name, prem, out, raw))
    stress = {
        mix.name: R.run_stress(
            history,
            mix,
            R.base_spec(mix, hs_now, tax_year, caps=None, group_caps=()),
            margin,
            estr,
        )
        for mix in V.VALIDATION_MIXES
    }
    bond_vol_all = float(history.returns["bonos"].std() * np.sqrt(12))
    bond_vol_10 = float(history.returns["bonos"].iloc[-120:].std() * np.sqrt(12))
    trials = count_trials(engine, FAMILY)

    out_path = REPO_ROOT / "docs" / "calidad" / f"{as_of.date().isoformat()}_simulador.md"
    out_path.write_text(
        render(
            as_of,
            history,
            estr,
            bond_yield,
            hs_val,
            hs_now,
            comps,
            margin_runs,
            margin,
            calib,
            boot,
            stress,
            bond_vol_all,
            bond_vol_10,
            max(timings),
            trials,
        )
    )
    print(out_path)
    return out_path


def render(
    as_of: datetime,
    history: History,
    estr: float,
    bond_yield: float,
    hs_val: dict[str, float],
    hs_now: dict[str, float],
    comps: list[V.EngineComparison],
    margin_runs: dict[str, BacktestResult],
    margin: R.Margin,
    calib: V.Calibration,
    boot: list[tuple[str, float, R.MixOutcome, float]],
    stress: dict[str, list[R.StressOutcome]],
    bond_vol_all: float,
    bond_vol_10: float,
    slowest: float,
    trials: int,
) -> str:
    h = history
    rets = h.returns
    lines = [
        f"# Simulador de asignación: validación (hito 1.2) — {as_of.date().isoformat()}",
        "",
        f"Generado por `scripts/validacion_simulador.py` con los datos conocidos el "
        f"{as_of.isoformat(timespec='seconds')}. Familia `validacion_motor` ({trials} "
        "configuraciones registradas en total). Solo mezclas ya vistas en la Fase 0.",
        "",
        "## 1. Datos",
        "",
        f"- Historia mensual en EUR de {rets.index.min():%Y-%m} a {rets.index.max():%Y-%m} "
        f"({len(rets)} meses). España rellenada con la renta variable global en "
        f"{h.spain_filled} meses (antes de 1991-10).",
        f"- Rentabilidades esperadas (ESTIMACIÓN, leídas a la fecha del cálculo): €STR "
        f"{pct(estr, 2)}, bono euro a 5 años {pct(bond_yield, 2)}.",
        f"- Volatilidad anual de los bonos 3-7 años: toda la muestra {pct(bond_vol_all, 2)}; "
        f"últimos 10 años {pct(bond_vol_10, 2)} (plan §10: la muestra larga es más prudente).",
        "- Medio spread + slippage (pb), periodo de validación: "
        + ", ".join(f"{k} {x:.1f}" for k, x in hs_val.items())
        + "; último año (simulaciones): "
        + ", ".join(f"{k} {x:.1f}" for k, x in hs_now.items())
        + ".",
        "",
        "## 2. Simulador frente al motor diario (plan §7a)",
        "",
        f"{V.START} a {V.END}, 100 € y 250 €/mes, aportaciones con banda del 7,5 pp, liquidez "
        "mínima del 5 %, costes e IRPF. Tolerancias: CAGR < 0,25 pp, caída < 2 pp (ambas a fin "
        "de mes), IRPF < 0,2 % del patrimonio final. Los títulos enteros son información.",
        "",
        "| Mezcla | Variante | CAGR motor | CAGR simulador | Dif. (pp) | Caída motor | "
        "Caída simulador | Dif. (pp) | IRPF motor | IRPF simulador | % patrimonio | Resultado |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in comps:
        verdict = ("pasa" if c.passes else "FALLA") if c.variant == "fracciones" else "información"
        lines.append(
            f"| {c.mix} | {c.variant} | {pct(c.cagr_engine, 2)} | {pct(c.cagr_sim, 2)} | "
            f"{c.cagr_diff_pp:+.3f} | {pct(c.dd_engine_monthly)} | {pct(c.dd_sim)} | "
            f"{c.dd_diff_pp:+.2f} | {eur(c.tax_engine)} | {eur(c.tax_sim)} | "
            f"{c.tax_diff_share * 100:.3f} | {verdict} |"
        )
    lines += [
        "",
        "En el 60/40 no hay IRPF en ninguno de los dos (no llega a vender en 16 años, los ETFs son "
        "de acumulación y la liquidez no pasa de 10.000 €): esa parte de la prueba no dice nada "
        "para esa mezcla. La cartera permanente sí vende y la contrasta.",
        "",
        "## 3. Margen por medir solo a fin de mes (plan §4)",
        "",
        "Motor diario, mismas mezclas, 100.000 € sin aportaciones (con 100 € la comisión mínima "
        "hunde el TWR de los primeros meses y falsea la medida).",
        "",
        "| Mezcla | Renta variable | Caída diaria | Caída a fin de mes | Margen |",
        "|---|---|---|---|---|",
    ]
    eqw = {m.name: m.equity for m in V.VALIDATION_MIXES}
    for name, res in margin_runs.items():
        s = V.twr_series(res)
        lines.append(
            f"| {name} | {pct(eqw[name], 0)} | {pct(V.drawdown_of(s))} | "
            f"{pct(V.drawdown_of(V.month_end(s)))} | {pct(V.measured_margin(res), 2)} |"
        )
    lines += [
        "",
        f"Recta: margen = {pct(margin.intercept, 2)} + {margin.slope:.3f} × peso de renta "
        f"variable (con un 50 %: {pct(margin(0.5), 2)}).",
        "",
        "**Advertencia:** las dos caídas diarias son de marzo de 2020, un desplome que se "
        "recuperó en parte antes de fin de mes. En crisis lentas (2008, 2022) la diferencia "
        "diaria-mensual es mucho menor. Sumar este margen a todas las trayectorias es muy prudente "
        "y domina la probabilidad de superar el límite (ver §5, con y sin margen). Es una decisión "
        "del titular antes del preregistro del hito 1.3.",
        "",
        "## 4. Calibración del generador (plan §7b)",
        "",
        f"60/40 con la política del titular. Ventanas históricas de 10 años: {calib.windows} "
        f"(solapadas; n efectivo = {calib.effective_n:.1f} ventanas sin solape). Proporción con "
        f"caída mayor que el {pct(LIMIT, 0)}: {pct(calib.historical_share)}; intervalo de "
        f"confianza del 95 % (Wilson): {pct(calib.ci_low)} a {pct(calib.ci_high)}.",
        "",
        "| Bloques | Probabilidad del bootstrap sin desmediar | ¿Dentro del intervalo? |",
        "|---|---|---|",
    ]
    for k, p in calib.bootstrap_share.items():
        inside = calib.ci_low <= p <= calib.ci_high
        lines.append(f"| {k} | {pct(p)} | {'sí' if inside else 'NO'} |")
    lines += [
        "",
        f"Resultado: {'pasa' if calib.passes else 'FALLA'}. Con solo unas 5 ventanas "
        "independientes el intervalo es muy ancho: la prueba solo detectaría un generador muy "
        "desviado. Que el bootstrap quede por debajo de la proporción histórica indica que "
        "tiende a infravalorar las crisis largas: por eso mandan los escenarios de crisis y la "
        "peor longitud de bloque.",
        "",
        "## 5. Mezclas ya vistas (PREDICCIÓN, condicionada a las rentabilidades declaradas)",
        "",
        "10.000 trayectorias de 10 años, 100 € y 250 €/mes (aportado: 29.850 €). Probabilidad de "
        f"que la caída del TWR supere el {pct(LIMIT, 0)}, con el margen de §3 y sin él.",
        "",
        "| Mezcla | Prima | Bloques | P(caída > límite) con margen | Sin margen | Caída mediana "
        "(con margen) | Patrimonio p5 | p50 | p95 | p50 real | p50 tras IRPF latente |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, prem, o, raw in boot:
        lines.append(
            f"| {name} | {pct(prem, 1)} | {o.block} | {pct(o.p_breach)} | {pct(raw)} | "
            f"{pct(o.drawdown_pct['p50'])} | {eur(o.wealth['p5'])} | {eur(o.wealth['p50'])} | "
            f"{eur(o.wealth['p95'])} | {eur(o.wealth_real['p50'])} | {eur(o.wealth_net['p50'])} |"
        )
    lines += [
        "",
        f"Tiempo por mezcla (el más lento): {slowest:.1f} s (objetivo: < 30 s).",
        "",
        "## 6. Escenarios de crisis (rentabilidades reales; partiendo de 30.000 € con la renta "
        "variable en el borde de la banda)",
        "",
        "| Mezcla | Escenario | Caída TWR | Con margen | Caída en euros (información) |",
        "|---|---|---|---|---|",
    ]
    for name, rows in stress.items():
        for st in rows:
            lines.append(
                f"| {name} | {st.scenario} | {pct(st.drawdown_raw)} | {pct(st.drawdown)} | "
                f"{pct(st.euro_drawdown)} |"
            )
    lines += ["", "## 7. Notas", ""]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
