# ruff: noqa: E501  (plantilla de texto del informe en Markdown)
"""Ejecuta las estrategias de referencia y escribe el informe de la puerta de la Fase 0.

uv run python -m inversion.reference.report

Todo se registra en MLflow (experimento `fase0_referencia`). Plan: docs/plan_hito_0_8.md.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import polars as pl
import sqlalchemy as sa

from inversion.backtest.config import (
    BacktestConfig,
    CashInterest,
    CostConfig,
    OrderPolicy,
    load_costs,
    load_delisting,
    load_tax,
)
from inversion.backtest.data import load_market, symbol_ids
from inversion.backtest.engine import BacktestResult, decision_as_of, run_backtest
from inversion.backtest.market import Market
from inversion.backtest.results import metrics, require_clean_tree
from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader, make_view
from inversion.reference import independent, longrun
from inversion.reference.strategies import all_strategies
from inversion.splice.build import build_class, load_splice_config
from inversion.splice.report import blocked_sessions, instrument_ids
from inversion.splice.sources import eur_cash_monthly
from inversion.validation import overfit
from inversion.validation.tracking import MlflowTracker, count_trials, ledger_vs_mlflow

EXPERIMENT = "fase0_referencia"
SYMBOLS = {"rv": "EUNL.XETRA", "bonos": "SXRP.XETRA", "oro": "4GLD.XETRA"}
CLASSES = {"rv": "renta_variable_global", "bonos": "bonos_gobierno_3_7", "oro": "oro"}
DAILY_START, DAILY_END = date(2011, 1, 3), date(2026, 11, 30)
VALIDATION_CAPITAL = 100_000.0
TOLERANCE_PP = 0.1
YEAR_TOLERANCE_PP = 0.5  # añadido tras la auditoría (2026-12-02)
NAMES = ("60_40", "cartera_permanente", "paridad_de_riesgo", "tendencia")


def _monthly(df: pl.DataFrame) -> pd.Series:
    s = df.select("month", "ret").to_pandas().set_index("month")["ret"]
    s.index = pd.DatetimeIndex(s.index)
    return s


FILLED: dict[str, int] = {}  # clase → meses empalmados después del lanzamiento del ETF


def long_history_frame(
    engine: sa.Engine, reader: SqlPitReader, as_of: datetime
) -> tuple[pd.DataFrame, dict[str, date | None]]:
    cfg = load_splice_config()
    with engine.connect() as conn:
        ids = instrument_ids(conn, [s for s in SYMBOLS.values()])
        blocked = blocked_sessions(conn, list(ids.values()))
    cols, launches = {}, {}
    FILLED.clear()
    for key, cls in CLASSES.items():
        c = build_class(reader, as_of, cls, cfg.classes[cls], ids, blocked)
        cols[key] = _monthly(c.spliced)
        launches[key] = c.launch
        if c.launch is not None:  # meses del ETF rellenados con la referencia (huecos)
            FILLED[key] = c.spliced.filter(
                (pl.col("month") >= c.launch) & (pl.col("quality_flag") != "ok")
            ).height
    cols["cash"] = _monthly(eur_cash_monthly(reader, as_of))
    df = pd.DataFrame(cols).sort_index()
    return df[list(longrun.COLUMNS)], launches


def published_comparison(df: pd.DataFrame) -> list[tuple[str, int, float, float]]:
    """(clase, año, nuestra, publicada) en %, para los años con cifra publicada y año completo."""
    import yaml

    ref = yaml.safe_load((REPO_ROOT / "config" / "referencias_publicadas.yaml").read_text())
    out = []
    for key, cls in CLASSES.items():
        if cls not in ref:
            continue
        s = df[key].dropna()
        years = pd.DatetimeIndex(s.index).year
        for year, value in sorted(ref[cls]["anual"].items()):
            sub = s[years == year]
            if len(sub) == 12:
                ours = float(np.prod(1 + sub.to_numpy(dtype=float)) - 1) * 100
                out.append((cls, int(year), ours, float(value)))
    return out


def validation_costs() -> CostConfig:
    """Para comparar con el cálculo independiente: la liquidez rinde el tipo a un día entero."""
    base = load_costs()
    return base.model_copy(
        update={
            "interes_liquidez": CashInterest(umbral_eur=0, patrimonio_completo_eur=1, diferencial=0)
        }
    )


@dataclass
class DailyOutcome:
    name: str
    engine_cagr: float
    independent_cagr: float
    result: BacktestResult
    max_year_pp: float = 0.0  # máxima diferencia de rentabilidad anual (pp)
    weights_differ: int = 0  # decisiones con pesos distintos
    exec_differ: int = 0  # decisiones con distinto día de la mayor operación (diagnóstico)
    decisions: int = 0


def cagr(values: list[float], days: list[date]) -> float:
    years = (days[-1] - days[0]).days / 365.25
    return float((values[-1] / values[0]) ** (1 / years) - 1)


def engine_weights(
    strat: Any, reader: SqlPitReader, ids: dict[str, int], days: list[date]
) -> dict[date, dict[str, float]]:
    """Pesos que decide la estrategia del motor (vista PIT) en cada fecha, por clase."""
    by_iid = {v: k for k, v in ids.items()}
    out = {}
    for d in days:
        w = strat.target_weights(make_view(reader, decision_as_of(d), strat.tables), d)
        out[d] = {by_iid[i]: x for i, x in w.items()}
    return out


def run_daily(
    market: Market,
    reader: SqlPitReader,
    ids: dict[str, int],
    tracker: MlflowTracker,
    closes: pd.DataFrame,
    rates: pd.Series,
) -> tuple[list[DailyOutcome], list[tuple[str, str, dict[str, float]]]]:
    outcomes, extra = [], []
    tax, delisting, costs = load_tax(), load_delisting(), load_costs()
    for strat in all_strategies(ids):
        cfg = BacktestConfig(
            start=DAILY_START,
            end=DAILY_END,
            initial_capital=VALIDATION_CAPITAL,
            monthly_contribution=0,
            order_policy=OrderPolicy.COMPLETO,
            rebalance_band=0.0,
            max_orders_per_rebalance=3,
            fractional=True,
            costs=False,
            taxes=False,
        )
        res = run_backtest(
            cfg, strat, market, reader, validation_costs(), tax, delisting,
            tracker=tracker, variante="validacion_sin_costes",
        )  # fmt: skip
        ind_nav, ind_w, ind_x = independent.run(
            closes, rates, strat.name, DAILY_START, DAILY_END, VALIDATION_CAPITAL
        )
        days = [r.day for r in res.records]
        eng_nav = pd.Series({r.day: r.nav for r in res.records})
        eng_w = engine_weights(strat, reader, ids, sorted(ind_w))
        eng_x: dict[date, date] = {}  # día de la mayor operación de cada decisión
        decisions = sorted(ind_w)
        for d, nxt in zip(decisions, [*decisions[1:], date.max], strict=True):
            mine = [t for t in res.trades if d < t.day <= nxt]
            if mine:
                eng_x[d] = max(mine, key=lambda t: t.value_eur).day
        max_pp, differ, x_differ, n = independent.compare(
            eng_nav, eng_w, ind_nav, ind_w, eng_x, ind_x
        )
        outcomes.append(
            DailyOutcome(
                strat.name,
                cagr([r.nav for r in res.records], days),
                cagr(list(ind_nav.to_numpy()), list(ind_nav.index)),
                res,
                max_pp,
                differ,
                x_differ,
                n,
            )
        )
        variants = [
            (
                "capital grande, costes ×1",
                dict(
                    initial_capital=VALIDATION_CAPITAL,
                    monthly_contribution=0,
                    order_policy=OrderPolicy.COMPLETO,
                    max_orders_per_rebalance=3,
                    taxes=False,
                ),
            ),
            (
                "capital grande, costes ×2",
                dict(
                    initial_capital=VALIDATION_CAPITAL,
                    monthly_contribution=0,
                    order_policy=OrderPolicy.COMPLETO,
                    max_orders_per_rebalance=3,
                    taxes=False,
                    cost_multiplier=2.0,
                ),
            ),
            ("titular, costes ×1, sin IRPF", dict(taxes=False)),
            ("titular, costes ×1, con IRPF", {}),
            ("titular, costes ×2, con IRPF", dict(cost_multiplier=2.0)),
        ]
        for label, kw in variants:
            cfg = BacktestConfig(start=DAILY_START, end=DAILY_END, **kw)  # type: ignore[arg-type]
            r = run_backtest(
                cfg, strat, market, reader, costs, tax, delisting, tracker=tracker, variante=label
            )
            extra.append((strat.name, label, metrics(r, market)))
    return outcomes, extra


def log_long_history(
    runs: dict[str, longrun.MonthlyRun],
    summaries: dict[str, longrun.Summary],
    net: dict[str, longrun.Summary],
    tracker: MlflowTracker,
) -> None:
    for name, s in summaries.items():
        tracker.record_series(
            configuracion=name,
            variante="historia_larga_mensual",
            params={
                "estrategia": name,
                "inicio": s.start,
                "fin": s.end,
                "coste_pb": longrun.COST_BP,
            },
            metrics={
                "cagr": s.cagr,
                "cagr_neta_costes": net[name].cagr,
                "volatilidad": s.vol,
                "max_drawdown": s.max_dd,
                "sharpe": s.sharpe,
                "rotacion_anual": runs[name].turnover,
            },
            returns=runs[name].net_returns,
        )


@dataclass(frozen=True)
class Deflation:
    best: str
    sharpe: float
    start: str
    end: str
    months: int
    n_raw: int
    n_eff: int
    psr: float
    dsr_raw: float
    dsr_eff: float
    pbo: float | None


def family_deflation(
    runs: dict[str, longrun.MonthlyRun], df: pd.DataFrame, n_trials: int
) -> Deflation:
    """Deflated Sharpe y PBO de la familia sobre la historia larga neta, en exceso de liquidez."""
    ex = pd.DataFrame({n: runs[n].net_returns for n in NAMES}).dropna()
    ex = ex.sub(df["cash"].reindex(ex.index), axis=0).dropna()
    r = ex.to_numpy(dtype=float)
    srs = {n: overfit.sharpe(ex[n].to_numpy(dtype=float)) for n in ex.columns}
    best = max(srs, key=lambda n: srs[n])
    eff = overfit.effective_trials(r)
    raw_var = float(np.var(list(srs.values()), ddof=1))
    eff_var = overfit.cluster_sharpe_variance(r, eff.labels) if eff.n > 1 else raw_var
    b = ex[best].to_numpy(dtype=float)
    return Deflation(
        best=best,
        sharpe=srs[best],
        start=ex.index[0].strftime("%Y-%m"),
        end=ex.index[-1].strftime("%Y-%m"),
        months=len(ex),
        n_raw=max(n_trials, len(srs)),
        n_eff=eff.n,
        psr=overfit.probabilistic_sharpe(b),
        dsr_raw=overfit.deflated_sharpe(b, max(n_trials, len(srs)), raw_var),
        dsr_eff=overfit.deflated_sharpe(b, eff.n, eff_var),
        pbo=overfit.pbo(r),
    )


def pct(x: float) -> str:
    return f"{x * 100:.2f} %".replace(".", ",")


def render(
    as_of: datetime,
    df: pd.DataFrame,
    launches: dict[str, date | None],
    summaries: dict[str, longrun.Summary],
    since_etf: dict[str, longrun.Summary],
    runs: dict[str, longrun.MonthlyRun],
    checks: list[longrun.Check],
    outcomes: list[DailyOutcome],
    extra: list[tuple[str, str, dict[str, float]]],
    published: list[tuple[str, int, float, float]],
    net: dict[str, longrun.Summary],
    trials: int,
    gaps: tuple[set[str], set[str]],
    deflation: Deflation,
) -> str:
    L = [
        f"# Estrategias de referencia (hito 0.8, {as_of.date().isoformat()})",
        "",
        "Generado por `uv run python -m inversion.reference.report`; plan preregistrado en",
        "`docs/plan_hito_0_8.md` (commit anterior a la primera ejecución). Registro en MLflow:",
        f"experimento `{EXPERIMENT}`. **Validan el sistema, no son recomendaciones**: no se han optimizado.",
        "",
        "## 1. Motor frente a cálculo independiente (periodo diario, sin costes)",
        "",
        f"{DAILY_START} a {DAILY_END}; {VALIDATION_CAPITAL:,.0f} €".replace(",", ".")
        + " sin aportaciones, rebalanceo completo, fracciones.",
        "Criterio preregistrado: diferencia de CAGR < "
        + f"{TOLERANCE_PP:.1f}".replace(".", ",")
        + " pp/año.",
        "Criterios añadidos tras la auditoría del 2026-12-02 (la CAGR sola no detectaba un día de",
        "lookahead ni cinco sesiones de retraso): mismos pesos en cada decisión y diferencia de",
        "rentabilidad anual < "
        + f"{YEAR_TOLERANCE_PP:.1f}".replace(".", ",")
        + " pp en todos los años. El cálculo independiente ya no comparte",
        "reglas ni lector de datos con el motor (`reference/independent.py`).",
        "",
        "Diagnóstico, **no criterio**: decisiones en las que la mayor operación se ejecuta otro día. El",
        "motor dimensiona las órdenes con los precios de la decisión y el independiente con los de la",
        "ejecución; cuando dos operaciones son de tamaño parecido y una clase no tiene precio válido",
        '(bonos 2010-2016), la "mayor" cambia de lado. No se convirtió en criterio porque fijar un',
        "umbral después de ver estos datos sería ajustar el examen hasta aprobarlo. Los tests de",
        "errores sembrados (`tests/unit/test_independent_power.py`) muestran que detecta un retraso.",
        "",
        "| Estrategia | Motor | Independiente | Diferencia CAGR | Máx. diferencia anual | Pesos distintos | Resultado | Día de ejecución distinto (diagnóstico) |",
        "|---|---:|---:|---:|---:|---:|---|---:|",
    ]
    for o in outcomes:
        diff = (o.engine_cagr - o.independent_cagr) * 100
        good = (
            abs(diff) < TOLERANCE_PP and o.max_year_pp < YEAR_TOLERANCE_PP and o.weights_differ == 0
        )
        ok = "cumple" if good else "**NO cumple**"
        L.append(
            f"| {o.name} | {pct(o.engine_cagr)} | {pct(o.independent_cagr)} | {diff:+.3f} pp | "
            f"{o.max_year_pp:.3f} pp | {o.weights_differ} de {o.decisions} | {ok} | "
            f"{o.exec_differ} de {o.decisions} |"
        )
    L += [
        "",
        "## 2. Historia larga (mensual, cálculo vectorizado, sin impuestos)",
        "",
        "Clases empalmadas (`config/empalmes.yaml`, netas del lastre anual del ETF) y liquidez en EUR",
        "(dinero a un día en Fráncfort hasta 1998, **supuesto**; EONIA y €STR después). Inicio de cada",
        "estrategia: primer mes con todos sus datos y la historia que piden sus reglas.",
        "",
        "| Estrategia | Periodo | CAGR | CAGR neta de costes | Volatilidad | Caída máxima | Sharpe | Peor año | Rotación anual |",
        "|---|---|---:|---:|---:|---:|---:|---|---:|",
    ]
    for name, s in summaries.items():
        L.append(
            f"| {name} | {s.start} a {s.end} | {pct(s.cagr)} | {pct(net[name].cagr)} | {pct(s.vol)} | {pct(s.max_dd)} | "
            f"{s.sharpe:.2f} | {s.worst_year[0]} ({pct(s.worst_year[1])}) | {pct(runs[name].turnover)} |"
        )
    L += [
        "",
        "Costes de negociación de la historia larga (hito 0.9): "
        + ", ".join(f"{k} {v:g} pb" for k, v in longrun.COST_BP.items())
        + " por unidad negociada, compra inicial incluida; tarifas de hoy aplicadas a todo el histórico.",
    ]
    first_etf = max(d for d in launches.values() if d)
    L += [
        "",
        f"**Desde el lanzamiento del último ETF** ({first_etf:%Y-%m}). No está libre de empalmes: los",
        "meses en que el ETF no tiene rentabilidad fiable (huecos de precios, sesiones bloqueadas) se",
        "rellenan con la referencia (auditoría 2026-12-02). Meses rellenados por clase: "
        + ", ".join(f"{k} {v}" for k, v in FILLED.items())
        + ".",
        "",
        "| Estrategia | CAGR | Volatilidad | Caída máxima | Sharpe |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, s in since_etf.items():
        L.append(f"| {name} | {pct(s.cagr)} | {pct(s.vol)} | {pct(s.max_dd)} | {s.sharpe:.2f} |")
    L += [
        "",
        "## 2b. Datos frente a cifras publicadas (`config/referencias_publicadas.yaml`)",
        "",
        "Rentabilidad del año natural de cada clase frente a la del proveedor. Se señala |diferencia| > 1 pp.",
        "",
        "| Clase | Año | Nuestra | Publicada | Diferencia | |",
        "|---|---|---:|---:|---:|---|",
    ]
    for cls, year, ours, pub in published:
        flag = "**revisar**" if abs(ours - pub) > 1 else ""
        L.append(f"| {cls} | {year} | {ours:.2f} % | {pub:.2f} % | {ours - pub:+.2f} pp | {flag} |")
    by_cls: dict[str, list[float]] = {}
    for cls, _, ours, pub in published:
        by_cls.setdefault(cls, []).append(ours - pub)
    L += [
        "",
        "Diferencia media por clase: "
        + "; ".join(f"{c} {sum(v) / len(v):+.2f} pp ({len(v)} años)" for c, v in by_cls.items())
        + ".",
    ]
    L += [
        "",
        "## 3. Comprobaciones de comportamiento (preregistradas)",
        "",
        "| Comprobación | Resultado | Detalle |",
        "|---|---|---|",
    ]
    for c in checks:
        L.append(f"| {c.name} | {'cumple' if c.passed else '**NO cumple**'} | {c.detail} |")
    L += [
        "",
        "## 4. Con costes e impuestos (periodo diario, motor)",
        "",
        "Capital grande: rebalanceo completo con banda del 5 %. Caso del titular: 100 € + 250 €/mes, solo",
        "aportaciones (nunca vende: la cartera permanente no se rebalancea y la tendencia no puede salir;",
        "**informativo, no forma parte de la puerta**). TWR: rentabilidad de la estrategia; TIR neta:",
        "la del dinero del titular tras el impuesto latente.",
        "",
        "| Estrategia | Prueba | TWR | TIR neta de impuestos | Caída máxima | Costes | Operaciones |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for name, label, k in extra:
        L.append(
            f"| {name} | {label} | {pct(k['twr_anual'])} | {pct(k.get('mwr_anual_neto_impuestos', float('nan')))} | "
            f"{pct(k['max_drawdown'])} | {k['costes_totales']:.0f} € | {k['operaciones']:.0f} |"
        )
    only_mlflow, only_ledger = gaps
    d = deflation
    pbo_txt = "no calculable" if d.pbo is None else f"{d.pbo:.2f}"
    L += [
        "",
        "## 4b. Registro de ensayos y sobreajuste (hito 0.9)",
        "",
        f"Familia `{EXPERIMENT}`: **{trials} configuraciones distintas** en el registro de ensayos"
        " (solo altas; borradores incluidos; las variantes de sensibilidad y las repeticiones no suman)."
        f" Coherencia con MLflow, contando runs borrados: {len(only_mlflow)} runs de MLflow fuera del"
        f" registro y {len(only_ledger)} del registro fuera de MLflow.",
        "",
        "Ninguna estrategia de esta familia se elige: estas cifras solo prueban que la cadena funciona."
        f" Serie: historia larga mensual neta de costes, en exceso sobre la liquidez, {d.start} a {d.end}"
        f" ({d.months} meses, periodo común a las cuatro).",
        "",
        "| Medida | Valor |",
        "|---|---:|",
        f"| Mejor Sharpe mensual (de {d.best}) | {d.sharpe:.3f} ({d.sharpe * 12**0.5:.2f} anualizado) |",
        f"| Intentos: bruto / efectivo (agrupación por correlación) | {d.n_raw} / {d.n_eff} |",
        f"| Sharpe probabilístico (frente a 0) | {d.psr:.3f} |",
        f"| Deflated Sharpe con N bruto | {d.dsr_raw:.3f} |",
        f"| Deflated Sharpe con N efectivo | {d.dsr_eff:.3f} |",
        f"| PBO (CSCV, 16 bloques) | {pbo_txt} |",
    ]
    L += ["", "## 5. Notas", ""]
    return "\n".join(L) + "\n"


def main() -> Path:
    require_clean_tree()
    as_of = datetime.now(UTC)
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    tracking = os.environ["MLFLOW_TRACKING_URI"]
    reader = SqlPitReader(engine, metadata)
    snapshot = f"as_of={as_of.isoformat(timespec='seconds')}"

    df, launches = long_history_frame(engine, reader, as_of)
    runs = {n: longrun.run(df, n) for n in longrun.STRATEGIES}
    summaries = {n: longrun.summary(runs[n].returns, df["cash"]) for n in NAMES}
    first_etf = pd.Timestamp(max(d for d in launches.values() if d))
    since_etf = {
        n: longrun.summary(runs[n].returns[runs[n].returns.index >= first_etf], df["cash"])
        for n in NAMES
    }
    net = {n: longrun.summary(runs[n].net_returns, df["cash"]) for n in NAMES}
    checks = longrun.behaviour_checks(runs, df)
    tracker = MlflowTracker(tracking, engine, EXPERIMENT, snapshot)
    log_long_history(runs, summaries, net, tracker)

    ids = symbol_ids(engine, list(SYMBOLS.values()))
    cls_ids = {k: ids[s] for k, s in SYMBOLS.items()}
    market = load_market(engine, list(cls_ids.values()), date(2009, 1, 1), DAILY_END)
    with engine.connect() as conn:
        closes, rates = independent.load_closes(conn, cls_ids, date(2009, 1, 1), DAILY_END)
    outcomes, extra = run_daily(market, reader, cls_ids, tracker, closes, rates)
    trials = count_trials(engine, EXPERIMENT)
    gaps = ledger_vs_mlflow(engine, tracking, EXPERIMENT)

    out = REPO_ROOT / "docs" / "calidad" / f"{as_of.date().isoformat()}_referencia.md"
    manual = ""
    if out.exists():
        text = out.read_text()
        marker = "## 5. Notas"
        manual = text.split(marker, 1)[1].lstrip("\n") if marker in text else ""
    out.write_text(
        render(
            as_of,
            df,
            launches,
            summaries,
            since_etf,
            runs,
            checks,
            outcomes,
            extra,
            published_comparison(df),
            net,
            trials,
            gaps,
            family_deflation(runs, df, trials),
        )
        + manual
    )
    print(out)
    for o in outcomes:
        print(
            o.name,
            f"{(o.engine_cagr - o.independent_cagr) * 100:+.3f} pp",
            f"anual {o.max_year_pp:.3f} pp, pesos distintos {o.weights_differ}/{o.decisions},",
            f"día de ejecución distinto {o.exec_differ}/{o.decisions}",
        )
    return out


if __name__ == "__main__":
    main()
