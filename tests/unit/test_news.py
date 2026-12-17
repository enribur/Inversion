"""Noticias para el panel (petición del titular, 2026-12-17)."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa

from inversion.db.schema import news_item
from inversion.providers import news as NW

ROOT = Path(__file__).resolve().parents[2] / "src" / "inversion"

EODHD = [
    {"date": "2026-12-17T18:51:41+00:00", "title": "Wells  Fargo cuts\\ntarget", "link": "https://x.test/a",
     "symbols": ["MU.US"], "sentiment": {"polarity": -0.38}},
    {"date": "2026-12-17T18:00:00+00:00", "title": "sin https", "link": "javascript:alert(1)"},
    {"date": "no es fecha", "title": "mala fecha", "link": "https://x.test/b"},
    {"date": "2026-12-17T17:00:00+00:00", "title": "", "link": "https://x.test/c"},
]  # fmt: skip
RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Monetary policy decisions</title><link>https://www.ecb.europa.eu/p/1.html</link>
<pubDate>Thu, 17 Dec 2026 13:15:00 +0100</pubDate></item>
<item><title>Sin enlace</title><pubDate>Thu, 17 Dec 2026 13:15:00 +0100</pubDate></item>
</channel></rss>"""


def test_parsing_keeps_only_safe_dated_titled_items() -> None:
    got = NW.parse_eodhd(EODHD, "ECB")
    assert [n.url for n in got] == ["https://x.test/a"]
    assert got[0].title == "Wells Fargo cuts\\ntarget" and got[0].sentiment == -0.38
    ecb = NW.parse_rss(RSS)
    assert len(ecb) == 1 and ecb[0].published_at.utcoffset() is not None
    assert NW.parse_eodhd({"error": "x"}, "t") == [] and NW.parse_rss("<no xml") == []


def test_fetch_survives_a_failing_source_and_store_deduplicates() -> None:
    def get(url: str, params: dict[str, str]) -> object:
        if url in {r[2] for r in NW.RSS}:
            return RSS
        if params.get("t") == "inflation":
            raise RuntimeError("caído")
        return EODHD

    items, errors = NW.fetch_all("clave", get)
    assert errors == ["eodhd inflation: RuntimeError"] and items
    eng = sa.create_engine("sqlite://")
    news_item.create(eng)
    now = datetime(2026, 12, 17, 20, tzinfo=UTC)
    with eng.begin() as conn:
        # EODHD (un enlace repetido por tema) y el RSS en BCE y Expansión; el de Cinco Días no
        # es de una sección económica y se descarta.
        assert NW.store(conn, items, now) == 3
        assert NW.store(conn, items, now) == 0


def test_no_decision_module_reads_the_news() -> None:
    """Las noticias son solo para el titular: ni el Risk Engine, ni la cartera, ni las órdenes, ni
    el runtime, ni el agente las importan."""
    for pkg in ("risk", "portfolio", "runtime", "agent", "broker", "strategies", "simulation"):
        for f in (ROOT / pkg).rglob("*.py"):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.ImportFrom):
                    names = [node.module or ""] + [a.name for a in node.names]
                elif isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                assert not any("news" in n for n in names), f"{f} importa noticias"


def test_cinco_dias_keeps_only_economic_sections() -> None:
    allow = next(r[3] for r in NW.RSS if r[0] == "cincodias")
    xml = RSS.replace(
        "https://www.ecb.europa.eu/p/1.html",
        "https://cincodias.elpais.com/companias/2026-12-17/x.html",
    )
    assert len(NW.parse_rss(xml, "cincodias", "Cinco Días", allow)) == 1
    xml = RSS.replace(
        "https://www.ecb.europa.eu/p/1.html",
        "https://cincodias.elpais.com/smartlife/2026-12-17/x.html",
    )
    assert NW.parse_rss(xml, "cincodias", "Cinco Días", allow) == []
