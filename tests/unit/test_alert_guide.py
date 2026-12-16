"""Cada tipo de alerta que el código puede dar tiene su «qué ha pasado» y «qué hacer», y los
correos (urgente y resumen) los llevan por tipo, no un texto genérico igual para todas."""

from __future__ import annotations

import ast
from pathlib import Path

import inversion
from inversion.ops import alert_guide as G
from inversion.ops import mail_html as H
from inversion.ops.mail_html import AlertView

SRC = Path(inversion.__file__).parent
# Tipos que el código calcula (no son un literal en la llamada): expresión → tipos posibles.
DYNAMIC = {
    "'abstencion' if decision.abstain else 'veto'": {"abstencion", "veto"},
    "DONE": {"simulacro_fin"},
    "kind": set(),  # parámetro que pasa tal cual otro tipo (freeze, _say, block): ya contados
}
DEFAULTS = {"block": "sin_envio", "_say": "simulacro"}
ARG = {"raise_alert": 3, "raise_alert_once": 3, "block": 2, "_say": None}


def emitted_kinds() -> set[str]:
    kinds: set[str] = {"congelado", "descongelado"}  # freeze y unfreeze de killswitch
    for p in SRC.rglob("*.py"):
        for n in ast.walk(ast.parse(p.read_text())):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            if name not in ARG:
                continue
            kw = {k.arg: k.value for k in n.keywords}
            i = ARG[name]
            node = kw.get("kind") or (n.args[i] if i is not None and len(n.args) > i else None)
            if node is None:
                kinds.add(DEFAULTS[name])
            elif isinstance(node, ast.Constant):
                kinds.add(str(node.value))
            else:
                expr = ast.unparse(node)
                assert expr in DYNAMIC, f"{p.name}:{n.lineno}: tipo de alerta calculado «{expr}»"
                kinds |= DYNAMIC[expr]
    return kinds


def test_every_alert_kind_has_its_guide() -> None:
    kinds = emitted_kinds()
    assert len(kinds) >= 15
    missing = sorted(kinds - set(G.GUIDES))
    assert not missing, f"tipos de alerta sin «qué hacer»: {missing}"


def _v(kind: str, level: str = "urgente") -> AlertView:
    return AlertView("17-12-2026 10:05", level, "ibkr_paper", kind, "motivo técnico")


def test_the_urgent_mail_says_what_to_do_for_each_kind_once() -> None:
    alerts = [_v("broker_caido"), _v("flex"), _v("broker_caido")]
    html = H.urgent_html(alerts)
    for k in ("broker_caido", "flex"):
        assert G.GUIDES[k].todo.split(".")[0] in html
    assert html.count(G.GUIDES["broker_caido"].todo.split(".")[0]) == 1  # una vez por tipo
    assert "Abre el panel de Dagster" not in html  # el texto genérico de antes


def test_the_digest_explains_urgent_and_warning_kinds_but_not_info() -> None:
    alerts = [_v("abstencion", "aviso"), _v("descongelado", "info")]
    card = H.todo_card(alerts, ("urgente", "aviso"))
    assert G.GUIDES["abstencion"].what in card
    assert G.GUIDES["descongelado"].todo not in card
