"""Panel del sistema (hito 3.3): solo lectura, solo en el Mac (http://127.0.0.1:8501).

    uv run streamlit run src/inversion/panel/app.py   # o el servicio «panel» de docker-compose

Páginas: Cartera, Riesgos, Rendimiento, Diario, Operación y Simulador de límites. Ninguna cambia
nada: la base se abre en solo lectura y el simulador trabaja sobre una copia de la configuración.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import sqlalchemy as sa
import streamlit as st

from inversion.panel import data as D

MAD = ZoneInfo("Europe/Madrid")
st.set_page_config(page_title="Inversión · panel", layout="wide")


@st.cache_resource
def engines() -> tuple[sa.Engine, sa.Engine | None]:
    url = os.environ["INVERSION_DATABASE_URL"]
    dag = url.rsplit("/", 1)[0] + "/dagster"
    return D.read_only_engine(url), D.read_only_engine(dag)


@st.cache_resource(ttl=600)
def context() -> tuple[object, object, pd.DataFrame, datetime]:
    from inversion.runtime.context import build_context
    from inversion.simulation.inputs import load_history

    eng, _ = engines()
    now = datetime.now(UTC)
    system, ctx = build_context(eng, now.astimezone(MAD).date(), now)
    history = load_history(eng, ctx.reader, now).returns
    return system, ctx, history, now


def show(t: D.Table) -> None:
    st.subheader(t.title)
    st.caption(f"Datos a {t.as_of} · {t.nature}" + (f" · {t.note}" if t.note else ""))
    if t.frame.empty:
        st.info(t.note or "Sin datos.")
    else:
        st.dataframe(t.frame, hide_index=True, use_container_width=True)


def header() -> tuple[str, object, object, pd.DataFrame, datetime]:
    system, ctx, history, now = context()
    options: list[str] = list(D.ACCOUNTS)
    account = st.sidebar.selectbox("Cuenta", options, format_func=lambda k: D.ACCOUNTS[k])
    st.sidebar.caption(
        f"Contexto cargado a las {now.astimezone(MAD):%H:%M} (se renueva cada 10 min)"
    )
    st.sidebar.caption("Solo lectura. Para cambiar algo: config/ con commit revisado.")
    return str(account), system, ctx, history, now


def page_cartera() -> None:
    account, system, ctx, _h, now = header()
    eng, _ = engines()
    day = now.astimezone(MAD).date()
    with eng.connect() as conn:
        t, summary = D.portfolio(conn, account, system, ctx, day, now)  # type: ignore[arg-type]
    c1, c2, c3 = st.columns(3)
    c1.metric("Patrimonio (estimación)", f"{summary['patrimonio']:,.2f} €")
    c2.metric("Caja (hecho)", f"{summary['caja']:,.2f} €")
    c3.metric("España dentro de la RV", f"{summary['españa_en_rv']:.1%}")
    show(t)


def page_riesgos() -> None:
    account, system, ctx, _h, now = header()
    eng, _ = engines()
    with eng.connect() as conn:
        r = D.risks(conn, account, system, ctx, now.astimezone(MAD).date(), now)  # type: ignore[arg-type]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Escalón vigente", r.step)
    c2.metric("Caída real (TWR)", f"{r.drawdown:.2%}")
    c3.metric("Margen hasta el límite de caída", f"{r.margin:.2%}")
    c4.metric("Escalón que exige hoy la regla", "—" if r.required is None else r.required)
    st.caption("HECHO: escalón y caída. ESTIMACIÓN: margen y escalón exigido (tabla S histórica).")
    if r.frozen:
        st.error(f"Cuenta congelada ({r.frozen[0]}): {r.frozen[1]}")
    else:
        st.success("Cuenta sin congelar")
    if r.liquidity is not None:
        st.write(f"Liquidez real {r.liquidity:.1%} (mínimo {r.min_liquidity:.0%})")
    st.write("Objetivos vigentes:", {k: f"{v:.0%}" for k, v in r.targets.items()})
    if r.s_table is not None:
        st.write("Tabla S del mes (peor caída histórica de cada escalón):")
        st.bar_chart(pd.DataFrame({"S": r.s_table}))


def page_rendimiento() -> None:
    account, system, ctx, history, now = header()
    eng, _ = engines()
    with eng.connect() as conn:
        t = D.performance(conn, account, system, ctx, history, now.astimezone(MAD).date(), now)  # type: ignore[arg-type]
    st.warning(
        "El rendimiento se enseña siempre con su intervalo esperado. Un mes bueno o malo "
        "dentro del intervalo es ruido: no es motivo para tocar nada (plan de la Fase 3, §0.3)."
    )
    show(t)
    if not t.frame.empty:
        st.line_chart(t.frame.set_index("fecha"))


def page_diario() -> None:
    account, *_rest, now = header()
    eng, _ = engines()
    days = st.slider("Días", 1, 120, 14)
    daily = st.checkbox("Incluir las revisiones diarias sin decisión mensual", value=False)
    with eng.connect() as conn:
        show(D.journal(conn, account, days, daily, now))


def page_operacion() -> None:
    _a, *_rest, now = header()
    eng, dag = engines()
    with eng.connect() as conn:
        for t in D.operation(conn, now, dag):
            show(t)


def page_noticias() -> None:
    from inversion.providers.news import RSS, SYMBOLS, TOPICS

    eng, _ = engines()
    now = datetime.now(UTC)
    st.title("Noticias")
    st.caption(
        "Para leer, no para decidir: el sistema no usa estas noticias y no hace falta reaccionar "
        "a ellas. Vender tras una caída fuerte no mejoró a mantener (preregistro 4.9)."
    )
    c1, c2 = st.columns(2)
    days = c1.slider("Días", 1, 14, 3)
    topics = ["(todos)", *dict.fromkeys(r[1] for r in RSS), *TOPICS, *SYMBOLS.values()]
    topic = c2.selectbox("Tema", topics)
    t = D.news(eng, now, days, None if topic == "(todos)" else topic)
    st.subheader(t.title)
    st.caption(f"Datos a {t.as_of} · {t.nature} · {t.note}")
    if t.frame.empty:
        st.info(t.note)
    else:
        cols = {
            "Enlace": st.column_config.LinkColumn("Enlace", display_text="abrir"),
            "Tono": st.column_config.NumberColumn("Tono", format="%.2f"),
        }
        st.dataframe(t.frame, hide_index=True, use_container_width=True, column_config=cols)


def page_simulador() -> None:
    account, system, ctx, _h, now = header()
    st.info(
        "Simulación: nada de lo que cambies aquí se aplica. Para aplicarlo, cambia "
        "config/risk_limits.yaml (commit revisado; los aumentos de tolerancia esperan "
        "30 días, §15.1.1)."
    )
    eng, _ = engines()
    with eng.connect() as conn:
        r = D.risks(conn, account, system, ctx, now.astimezone(MAD).date(), now)  # type: ignore[arg-type]
    cur = D.current_limits()
    proposed = {}
    cols = st.columns(2)
    for i, (k, v) in enumerate(cur.items()):
        value = cols[i % 2].number_input(k, value=float(v), step=0.01, format="%.2f")
        proposed[k] = round(float(value), 4)
    sim = D.simulate_limits(proposed, r.s_table, r.drawdown)
    if not sim.ok:
        st.error(f"Configuración no válida: {sim.error}")
        return
    st.write("Cambios:", sim.changes or "ninguno")
    a, b = sim.required_now
    st.metric(
        "Escalón que exigiría hoy la regla",
        "—" if b is None else b,
        delta=None if a is None or b is None else b - a,
    )
    st.caption(
        "SIMULACIÓN sobre los escalones de la escalera; el efecto en el backtest exige "
        "un ensayo preregistrado (cuenta para el Deflated Sharpe)."
    )
    st.dataframe(sim.ladder, hide_index=True, use_container_width=True)
    if sim.changes:
        st.code("\n".join(sim.changes), language="text")


pg = st.navigation(
    [
        st.Page(page_cartera, title="Cartera", default=True),
        st.Page(page_riesgos, title="Riesgos"),
        st.Page(page_rendimiento, title="Rendimiento"),
        st.Page(page_diario, title="Diario"),
        st.Page(page_operacion, title="Operación"),
        st.Page(page_simulador, title="Simulador de límites"),
        st.Page(page_noticias, title="Noticias"),
    ]
)
pg.run()
