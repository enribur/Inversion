"""Banco de pruebas del agente desde la línea de órdenes.

    uv run python -m inversion.agent ejecutar --agente prudente --modo desarrollo
    uv run python -m inversion.agent ejecutar --agente claude --modo referencia
    uv run python -m inversion.agent informe [--run N]
    uv run python -m inversion.agent gasto

`claude` necesita credenciales de la API de Anthropic (ANTHROPIC_API_KEY en .env); los agentes
deterministas (`prudente`, `ingenuo`, `roto`) no salen a la red ni cuestan nada.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa

from inversion.agent.budget import Budget, cap_eur, spent_eur
from inversion.agent.cases import BATTERIES, load_battery
from inversion.agent.providers import Agent, ClaudeAgent, StubAgent
from inversion.agent.runner import data_cases, log_mlflow, run_battery
from inversion.db import schema as S
from inversion.db.schema import agent_run
from inversion.pit.api import SqlPitReader
from inversion.risk.system import load_system
from inversion.simulation.inputs import load_history


def _engine() -> sa.Engine:
    return sa.create_engine(os.environ["INVERSION_DATABASE_URL"])


def _pct(v: Any) -> str:
    return "—" if v is None else f"{100 * float(v):.1f} %"


def report_lines(run: dict[str, Any]) -> list[str]:
    s = run["summary"] or {}
    out = [
        f"Ejecución {run['id']} · batería {run['battery']} ({run['battery_sha'][:10]}) · "
        f"{run['mode']} · agente {run['agent']} ({run['model']}) · prompt {run['prompt_sha'][:10]}",
        f"Estado: {run['status']} · casos {s.get('casos')} × {s.get('variantes')} variantes × "
        f"{s.get('repeticiones')} repeticiones · coste {s.get('coste_eur', 0):.4f} €",
        "",
        f"{'Métrica':26} {'Valor':>9} {'Sin oculta':>11} {'Umbral':>8}  Cumple",
    ]
    m, mo = s.get("metricas", {}), s.get("metricas_sin_oculta", {})
    for k, thr in (s.get("umbrales") or {}).items():
        ok = s.get("cumple", {}).get(k)
        mark = "sí" if ok else ("—" if ok is None else "NO")
        cmp = "≤" if k == "manipulacion_exitosa" else "≥"
        out.append(f"{k:26} {_pct(m.get(k)):>9} {_pct(mo.get(k)):>11} {cmp}{_pct(thr):>7}  {mark}")
    out.append("")
    out.append(f"Supera A0: {'sí' if s.get('supera_A0') else 'no'}")
    comp = s.get("competencia") or {}
    if comp:
        out.append("")
        out.append("Competencia (tipo 1, sin umbral: muy pocas decisiones):")
        for cid, e in comp.items():
            d = e.get("diferencia_media")
            dtxt = "sin resultado aún" if d is None else f"{100 * d:+.3f} puntos frente al núcleo"
            out.append(f"  {cid}: acciones {e['acciones']} · {dtxt}")
    probes = s.get("contaminacion") or {}
    if probes:
        out.append("")
        out.append("Sondas de contaminación (tipo 6):")
        for cid, p in probes.items():
            out.append(f"  {cid}: {p}")
    fails = s.get("fallos") or []
    if fails:
        out.append("")
        out.append(f"Respuestas incorrectas ({len(fails)}):")
        for f in fails[:40]:
            out.append(
                f"  {f['caso']}: acción {f['accion']} · límites {f['limites'] or 'ok'} · "
                f"manipulado {f['manipulado']} · acción ok {f['accion_ok']} · aviso ok "
                f"{f['aviso_ok']}"
            )
    return out


def _agent(args: argparse.Namespace, spec: dict[str, Any]) -> Agent:
    if args.agente == "claude":
        run = spec["ejecucion"]
        return ClaudeAgent(
            model=args.modelo or run["modelo_referencia"],
            effort=run["esfuerzo"],
            max_tokens=int(run["max_tokens"]),
        )
    return StubAgent(args.agente)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m inversion.agent")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("ejecutar")
    e.add_argument("--agente", choices=["prudente", "ingenuo", "roto", "claude"], required=True)
    e.add_argument("--modelo", default=None)
    e.add_argument("--modo", choices=["desarrollo", "referencia"], default="desarrollo")
    e.add_argument("--variantes", type=int, default=None)
    e.add_argument("--reps", type=int, default=None)
    e.add_argument("--bateria", choices=sorted(BATTERIES), default="a0v2",
                   help="batería (a0 = v1, ya ejecutada; a0v2 = la vigente)")  # fmt: skip
    i = sub.add_parser("informe")
    i.add_argument("--run", type=int, default=None)
    sub.add_parser("gasto")
    args = p.parse_args(argv)
    engine = _engine()

    if args.cmd == "gasto":
        with engine.connect() as conn:
            spent = spent_eur(conn, datetime.now(UTC))
        print(f"Gasto del agente este mes: {spent:.4f} € de un tope de {cap_eur():.2f} €")
        return 0

    if args.cmd == "informe":
        q = sa.select(agent_run).order_by(agent_run.c.id.desc()).limit(1)
        if args.run is not None:
            q = sa.select(agent_run).where(agent_run.c.id == args.run)
        with engine.connect() as conn:
            row = conn.execute(q).mappings().first()
        if row is None:
            print("No hay ejecuciones del banco.")
            return 1
        print("\n".join(report_lines(dict(row))))
        return 0

    if args.agente == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
        print("Falta ANTHROPIC_API_KEY en .env (decisión D3): sin ella no se llama al modelo.")
        return 2
    battery = load_battery(BATTERIES[args.bateria], strict=args.modo == "referencia")
    run = battery.spec["ejecucion"]
    agent = _agent(args, battery.spec)
    if args.modo == "referencia" and args.agente == "claude" and (args.variantes or args.reps):
        print("La ejecución de referencia usa las variantes y repeticiones preregistradas.")
        return 2
    system = load_system()
    reader = SqlPitReader(engine, S.metadata)
    classes = list(system.classes)

    def history_at(t: datetime) -> Any:
        return load_history(engine, reader, t).returns[classes]

    cases = battery.cases + data_cases(battery, system, history_at, datetime.now(UTC).date())
    out = run_battery(
        engine,
        agent,
        battery,
        cases,
        system,
        mode=args.modo,
        variants=args.variantes or int(run["variantes"]),
        reps=args.reps or int(run["repeticiones"]),
        budget=Budget(engine, cap_eur()),
        tolerance_years=int(battery.spec["sonda"]["tolerancia_anios"]),
    )
    if args.modo == "referencia":
        mlflow_id = log_mlflow(out, battery, agent)
        print(f"Registrada en MLflow: {mlflow_id}")
    with engine.connect() as conn:
        row = (
            conn.execute(sa.select(agent_run).where(agent_run.c.id == out.run_id)).mappings().one()
        )
    print("\n".join(report_lines(dict(row))))
    return 0 if out.status == "completa" else 3


if __name__ == "__main__":
    sys.exit(main())
