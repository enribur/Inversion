"""Diagnóstico O4 (auditoría 2026-12-08): ¿qué pasaría si el verificador comprobase la liquidez
mínima (5 %, caja + XEON) también por debajo de 6.667 €?

Sin `operativa.liquidez_minima_siempre`, esa comprobación de las compras solo rige desde que el
patrimonio alcanza la compra mínima / tolerancia (`guard/verifier.py`, `steady`). Este script pasa
el gemelo de la puerta del 2.7 por el circuito de envío real con 100 € + 250 €/mes en tres
variantes: «actual»; «siempre» (solo el verificador la comprueba siempre); «reserva» (el arreglo
completo: el plan y el motor reservan esa liquidez, el envío recorta el margen del límite y el
verificador la comprueba siempre). Mide:

- cuántos lotes vetaría, en qué meses y con qué patrimonio, y la racha más larga de meses seguidos
  con veto (un bloqueo permanente: el sistema no invertiría nunca);
- cuándo hace la primera compra y cuánto tarda en invertir lo aportado;
- en la versión actual, cuántos fines de mes la liquidez real queda por debajo del 5 % (lo que la
  regla evitaría);
- TWR y caída de cada versión.

No cambia la configuración: las variantes viven solo en este proceso. Registro en
`fase2_implementacion` (comprueba; no elige nada), con el código commiteado.

Uso: uv run python scripts/diagnosticos/liquidez_minima.py [--smoke]
"""

from __future__ import annotations

import contextlib
import itertools
import sys
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
from dateutil.relativedelta import relativedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import puerta_fase2 as P

import inversion.guard.verifier as VF
import inversion.runtime.submit as SUB
from inversion.backtest.results import require_clean_tree
from inversion.portfolio.ledger import replay
from inversion.runtime.daily import last_close_eur

STARTS = [date(y, m, 1) for y, m in ((2010, 10), (2012, 1), (2014, 1), (2016, 1), (2018, 1),
                                      (2020, 1), (2022, 1))]  # fmt: skip
VARIANTS = ("actual", "siempre", "reserva")  # reserva: liquidez_minima_siempre (O4) completa
MONTHS = 36  # el efecto está en los primeros años (hasta ≈ 6.667 €)
LIQ_REASON = "deja la liquidez"


@contextlib.contextmanager
def always_on() -> Iterator[None]:
    """El verificador del circuito de envío con la liquidez mínima de las compras siempre activa
    (`liquidity_always`), sin tocar la configuración."""
    rules = replace(VF.load_rules(), liquidity_always=True)
    orig = SUB.load_rules
    SUB.load_rules = lambda *a, **k: rules  # type: ignore[assignment]
    try:
        yield
    finally:
        SUB.load_rules = orig


def month_ends(days: list[date]) -> list[date]:
    out = []
    for a, b in itertools.pairwise(days):
        if b.month != a.month:
            out.append(a)
    return [*out, days[-1]]


def measure(gate: P.Gate, run: dict[str, Any]) -> dict[str, Any]:
    ctx, events, system = run["ctx"], run["events"], run["system"]
    mon = ctx.ids[next(c for c in system.classes if system.limit_class[c].value == "liquidez")]
    vetoes = [(d, r) for d, b, r in run["bloqueos"]
              if b and "verificador" in b and any(LIQ_REASON in x for x in [b, *r])]  # fmt: skip
    veto_months = sorted({(d.year, d.month) for d, _ in vetoes})
    streak = best = 0
    prev: tuple[int, int] | None = None
    for ym in veto_months:
        follows = (
            prev is not None
            and (
                pd.Period(year=ym[0], month=ym[1], freq="M")
                - pd.Period(year=prev[0], month=prev[1], freq="M")
            ).n
            == 1
        )
        streak = streak + 1 if follows else 1
        best, prev = max(best, streak), ym
    low, navs = 0, []
    for d in month_ends(run["days"]):
        st = replay([e for e in events if e.valid_from <= d], ctx.tax_cfg, until=d)
        px = {i: last_close_eur(ctx.market, i, d) for i in st.positions()}
        if any(v is None for v in px.values()):
            continue
        nav = st.cash + sum(q * float(px[i] or 0.0) for i, q in st.positions().items())
        liq = st.cash + st.positions().get(mon, 0.0) * float(px.get(mon) or 0.0)
        navs.append((d, nav, liq / nav if nav > 0 else 1.0, st.cash / nav if nav > 0 else 1.0))
        low += int(nav > 0 and liq / nav < 0.05 - 1e-9)
    buys = sorted(e.valid_from for e in events if e.kind.value == "compra")
    nav_at = {d: n for d, n, _, _ in navs}
    last_veto = vetoes[-1][0] if vetoes else None
    return {
        "vetos": len(vetoes), "meses_con_veto": len(veto_months), "racha_max_meses": best,
        "ultimo_veto": last_veto,
        "patrimonio_ultimo_veto": next((n for d, n in sorted(nav_at.items())
                                        if last_veto and d >= last_veto), None),
        "primera_compra": buys[0] if buys else None,
        "meses_liquidez_baja": low, "meses": len(navs),
        "caja_media_12m": sum(c for *_, c in navs[:12]) / max(1, len(navs[:12])),
        "twr": run["twr"], "caida": run["caida"], "operaciones": run["operaciones"],
        "otros_bloqueos": len(run["bloqueos"]) - len(vetoes),
    }  # fmt: skip


def main(smoke: bool) -> None:
    if not smoke:
        require_clean_tree()
    gate = P.Gate(smoke)
    floored = replace(gate.system, liquidity_floor=gate.system.limits.min_liquidity)
    starts = STARTS[:1] if smoke else STARTS
    months = 4 if smoke else MONTHS
    rows = []
    for start in starts:
        win = (start, start + relativedelta(months=months) - relativedelta(days=1))
        for variant in VARIANTS:
            ctx = always_on() if variant != "actual" else contextlib.nullcontext()
            system = floored if variant == "reserva" else gate.system
            with ctx:
                run = gate.pipeline(win, gate.ids4, gate.s_by_month, system)
            m = measure(gate, run)
            rows.append({"inicio": start, "variante": variant, **m})
            print(start, variant, m, flush=True)
            idx = P.real_twr(run["events"], run["ctx"], run["days"][-1])
            gate.tracker.record_series(
                configuracion=f"diagnostico_O4:{start}", variante=variant,
                params={"inicio": str(start), "meses": months, "capital": 100.0,
                        "aportacion": 250.0, "liquidez_minima_siempre": variant != "actual",
                        "reserva_en_el_plan": variant == "reserva"},
                metrics={k: float(v) for k, v in m.items()
                         if isinstance(v, int | float) and v is not None},
                returns=idx.pct_change().dropna(),
                notes="diagnóstico de la liquidez mínima por debajo de 6.667 € (auditoría O4)",
            )  # fmt: skip
    print(pd.DataFrame(rows).to_string())


if __name__ == "__main__":
    main("--smoke" in sys.argv)
