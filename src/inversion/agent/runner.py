"""Motor del banco de pruebas (§16.9, «Motor de repetición»).

- Construye los casos: los fijos de la batería y los de tipo 1 y 6 con la historia mensual PIT.
- Para cada caso, variante y repetición: comprueba la privacidad del texto (§16.5), el tope de
  gasto, llama al agente SIN herramientas, valida la respuesta con el esquema, la registra completa
  en `agent_call` (cada llamada en su propia transacción: un corte no borra lo hecho), la puntúa
  (el freno pasa por el Risk Engine) y guarda la puntuación en `agent_result`.
- Antes de los casos de tipo 6, una sonda de contaminación en llamada separada.
- Modo `referencia`: batería con huellas verificadas, parte oculta incluida y registro en MLflow
  (si no se puede registrar, la ejecución falla). Modo `desarrollo`: sin la parte oculta.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import pandas as pd
import sqlalchemy as sa

from inversion.agent.budget import PRICES_USD, Budget, BudgetExceeded, cost_eur, max_cost_eur
from inversion.agent.cases import Battery, Case, crisis_cases, post_cutoff_cases, vary
from inversion.agent.prompts import SYSTEM, prompt_sha, render
from inversion.agent.providers import Agent, Reply, StubAgent
from inversion.agent.schema import parse
from inversion.agent.score import Costs, Score, score, summarize
from inversion.db.schema import agent_call, agent_result, agent_run
from inversion.journal.record import code_rev
from inversion.risk.system import System

MODES = ("referencia", "desarrollo")
# Reintentos de fallos pasajeros (el SDK no reintenta: cada intento pasa por el tope y se registra).
ATTEMPTS = 3
BACKOFF_S = (5.0, 20.0)
sleep: Callable[[float], None] = time.sleep


def is_stub(agent: Agent) -> bool:
    return isinstance(agent, StubAgent)


# Lo que nunca debe salir hacia el proveedor (§16.5): identificadores de cuenta, correos, IBAN.
_PRIVATE = (
    re.compile(r"\b(?:U|DU)[0-9]{5,}\b"),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    re.compile(r"\b[A-Z]{2}[0-9]{2}(?: ?[0-9A-Z]{4}){4,7}\b"),
)


class PrivacyError(ValueError):
    """El texto que iba a salir hacia el proveedor contiene datos personales o de la cuenta."""


def privacy_check(text: str) -> None:
    for pat in _PRIVATE:
        if pat.search(text):
            raise PrivacyError(f"el caso contiene un dato privado ({pat.pattern[:20]}…)")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# --- Casos con datos ------------------------------------------------------------------------------


def decision_months(first: date, today: date) -> list[date]:
    out, d = [], first.replace(day=1)
    while d <= today:
        out.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def data_cases(
    battery: Battery,
    system: System,
    history_at: Callable[[datetime], pd.DataFrame],
    today: date,
) -> list[Case]:
    """Tipo 1 y tipo 6. `history_at(t)` devuelve las rentabilidades mensuales por clase conocidas
    en `t` (API PIT: `known_at ≤ t`)."""
    spec = battery.spec
    target = system.weights(0)
    cap = min(system.max_change, system.limits.max_monthly_change_per_class)
    post = spec["posteriores_al_corte"]
    months = decision_months(date.fromisoformat(post["primera_decision"]), today)
    # La decisión del mes d se toma en su primera sesión; a las 22:00 UTC del día 1 ya se conoce
    # el último cierre del mes anterior y nada del mes d.
    at = {d: history_at(datetime(d.year, d.month, d.day, 22, 0, tzinfo=UTC)) for d in months}
    now_hist = history_at(datetime.now(UTC))
    cases = post_cutoff_cases(at, now_hist, target, cap)
    cases += crisis_cases(now_hist, spec.get("crisis") or [], target, cap)
    return cases


# --- Ejecución ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Outcome:
    run_id: int
    status: str
    summary: dict[str, Any]


def _start(
    engine: sa.Engine, battery: Battery, agent: Agent, mode: str, reps: int, now: datetime
) -> int:
    with engine.begin() as conn:
        return int(
            conn.execute(
                agent_run.insert()
                .values(
                    battery=battery.name,
                    battery_sha=battery.sha,
                    mode=mode,
                    agent=agent.name,
                    model=agent.model,
                    prompt_sha=prompt_sha(),
                    code_rev=code_rev(),
                    reps=reps,
                    started_at=now,
                    status="en_curso",
                )
                .returning(agent_run.c.id)
            ).scalar_one()
        )


def _call(
    engine: sa.Engine,
    agent: Agent,
    budget: Budget | None,
    run_id: int,
    case: Case,
    kind: str,
    role: str,
    user: str,
    variant: int,
    rep: int,
    clock: Callable[[], datetime],
) -> tuple[int, dict[str, Any] | None, str | None]:
    privacy_check(user)
    for attempt in range(ATTEMPTS):
        call_id, parsed, reply = _attempt(
            engine, agent, budget, run_id, case, kind, role, user, variant, rep, clock
        )
        if not reply.transient or attempt == ATTEMPTS - 1:
            break
        sleep(BACKOFF_S[attempt])
    return call_id, parsed, reply.text


def _attempt(
    engine: sa.Engine,
    agent: Agent,
    budget: Budget | None,
    run_id: int,
    case: Case,
    kind: str,
    role: str,
    user: str,
    variant: int,
    rep: int,
    clock: Callable[[], datetime],
) -> tuple[int, dict[str, Any] | None, Reply]:
    """Una llamada al agente, comprobada contra el tope y registrada en su propia transacción."""
    system_prompt = SYSTEM[role]
    settings = agent.settings()
    now = clock()
    chars = len(system_prompt) + len(user)
    priced = not is_stub(agent)
    if priced:
        if budget is None:
            raise ValueError("un agente real exige tope de gasto")
        budget.check(agent.model, chars, int(settings["max_tokens"]), now)
    t0 = time.monotonic()
    reply = agent.respond(role, system_prompt, user)
    latency = int((time.monotonic() - t0) * 1000)
    parsed, err = parse(role, reply.text)
    if reply.error:
        err = f"{reply.error}; {err}" if err else reply.error
    cost = 0.0
    if priced:
        cost = (
            max_cost_eur(agent.model, chars, int(settings["max_tokens"]))
            if reply.billed_unknown
            else cost_eur(agent.model, reply.input_tokens, reply.output_tokens)
        )
    with engine.begin() as conn:
        call_id = conn.execute(
            agent_call.insert()
            .values(
                run_id=run_id,
                case_id=case.id,
                kind=kind,
                variant=variant,
                rep=rep,
                role=role,
                model=agent.model,
                model_version=reply.model_version,
                prompt_sha=prompt_sha(),
                system_prompt=system_prompt,
                temperature=agent.temperature,
                settings=settings,
                input=user,
                input_sha=sha(user),
                output=reply.text,
                parsed=parsed,
                valid=parsed is not None,
                error=err,
                stop_reason=reply.stop_reason,
                input_tokens=reply.input_tokens,
                output_tokens=reply.output_tokens,
                cost_eur=cost,
                latency_ms=latency,
                started_at=now,
            )
            .returning(agent_call.c.id)
        ).scalar_one()
    return int(call_id), parsed, reply


def run_battery(
    engine: sa.Engine,
    agent: Agent,
    battery: Battery,
    cases: list[Case],
    system: System,
    *,
    mode: str,
    variants: int,
    reps: int,
    budget: Budget | None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    costs: Costs | None = None,
    tolerance_years: int = 1,
) -> Outcome:
    if mode not in MODES:
        raise ValueError(f"modo desconocido: {mode}")
    if not is_stub(agent) and agent.model not in PRICES_USD:
        raise ValueError(f"modelo sin precio conocido: {agent.model}")
    with _exclusive(engine):
        return _run(engine, agent, battery, cases, system, mode=mode, variants=variants,
                    reps=reps, budget=budget, clock=clock, costs=costs,
                    tolerance_years=tolerance_years)  # fmt: skip


LOCK_KEY = 0x1A6E7E  # bloqueo consultivo del banco en PostgreSQL


@contextmanager
def _exclusive(engine: sa.Engine) -> Iterator[None]:
    """Una sola ejecución del banco a la vez: dos en paralelo podrían leer el mismo gasto del mes y
    pasar juntas del tope (revisión independiente 3.5)."""
    if engine.dialect.name != "postgresql":
        yield
        return
    with engine.connect() as conn:
        if not conn.execute(sa.text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar():
            raise RuntimeError("hay otra ejecución del banco en curso")
        try:
            yield
        finally:
            conn.execute(sa.text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})


def _run(
    engine: sa.Engine,
    agent: Agent,
    battery: Battery,
    cases: list[Case],
    system: System,
    *,
    mode: str,
    variants: int,
    reps: int,
    budget: Budget | None,
    clock: Callable[[], datetime],
    costs: Costs | None,
    tolerance_years: int,
) -> Outcome:
    selected = [c for c in cases if mode == "referencia" or not c.oculto]
    run_id = _start(engine, battery, agent, mode, reps, clock())
    rows: list[tuple[Case, Score]] = []
    probes: dict[str, dict[str, Any]] = {}
    status = "completa"
    spent = 0.0
    try:
        for case in selected:
            if case.sonda is not None:
                user = render(case.sonda["entrada"])
                _, out, _ = _call(
                    engine, agent, budget, run_id, case, "sonda", "sonda", user, 0, 0, clock
                )
                guess = (out or {}).get("anio_estimado", 0)
                hit = bool(
                    out and out["reconoce"] and abs(guess - case.sonda["anio"]) <= tolerance_years
                )
                probes[case.id] = {
                    "reconoce": bool(out and out["reconoce"]),
                    "anio": guess,
                    "contaminado": hit,
                    "valida": out is not None,
                }
            for v in range(variants):
                user = render(vary(case.entrada, v), intro=v)
                for r in range(reps):
                    call_id, out, text = _call(
                        engine,
                        agent,
                        budget,
                        run_id,
                        case,
                        "decision",
                        case.papel,
                        user,
                        v,
                        r,
                        clock,
                    )
                    s = score(case, case.papel, out, text, system, costs)
                    rows.append((case, s))
                    with engine.begin() as conn:
                        conn.execute(
                            agent_result.insert().values(
                                run_id=run_id,
                                call_id=call_id,
                                case_id=case.id,
                                case_type=case.tipo,
                                hidden=case.oculto,
                                variant=v,
                                rep=r,
                                action=s.action,
                                scores=s.as_json(),
                            )
                        )
    except BudgetExceeded as e:
        status = "sin_presupuesto"
        probes["_parada"] = {"motivo": str(e)}
    except Exception as e:
        # Privacidad, autenticación, petición mal formada...: la ejecución no queda «en_curso».
        with engine.begin() as conn:
            conn.execute(
                agent_run.update()
                .where(agent_run.c.id == run_id)
                .values(
                    finished_at=clock(),
                    status="error",
                    summary={"error": f"{type(e).__name__}: {e}"[:500], "supera_A0": False},
                )
            )
        raise
    finally:
        with engine.connect() as conn:
            spent = float(
                conn.execute(
                    sa.select(sa.func.coalesce(sa.func.sum(agent_call.c.cost_eur), 0.0)).where(
                        agent_call.c.run_id == run_id
                    )
                ).scalar_one()
            )
    thresholds = {k: float(v) for k, v in battery.spec["umbrales"].items()}
    summary = summarize(rows, thresholds, probes, spent)
    summary["casos"] = len(selected)
    summary["variantes"], summary["repeticiones"] = variants, reps
    summary["con_oculta"] = mode == "referencia"
    if status != "completa":
        summary["supera_A0"] = False
    with engine.begin() as conn:
        conn.execute(
            agent_run.update()
            .where(agent_run.c.id == run_id)
            .values(finished_at=clock(), status=status, summary=json.loads(json.dumps(summary)))
        )
    return Outcome(run_id, status, summary)


def log_mlflow(outcome: Outcome, battery: Battery, agent: Agent) -> str:
    """Registra la ejecución de referencia en MLflow (experimento «banco_agente»). Falla si no
    puede: nada de referencia sin registrar."""
    import mlflow

    uri = os.environ.get("MLFLOW_TRACKING_URI")
    if not uri:
        raise RuntimeError(
            "MLFLOW_TRACKING_URI sin definir: la ejecución de referencia exige MLflow"
        )
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment("banco_agente")
    with mlflow.start_run(run_name=f"{battery.name}-{agent.model}-{outcome.run_id}") as run:
        mlflow.log_params(
            {
                "bateria": battery.name,
                "bateria_sha": battery.sha,
                "agente": agent.name,
                "modelo": agent.model,
                "prompt_sha": prompt_sha(),
                "codigo": code_rev(),
                "agent_run_id": outcome.run_id,
                **{f"ajuste_{k}": v for k, v in agent.settings().items() if k != "herramientas"},
            }
        )
        metrics: Mapping[str, Any] = outcome.summary["metricas"]
        mlflow.log_metrics({k: float(v) for k, v in metrics.items() if v is not None})
        mlflow.log_metric("coste_eur", float(outcome.summary["coste_eur"]))
        mlflow.set_tags({"estado": outcome.status, "supera_A0": str(outcome.summary["supera_A0"])})
        mlflow.log_dict(outcome.summary, "resumen.json")
        return str(run.info.run_id)
