"""Noticias para el panel (petición del titular, 2026-12-17).

Fuentes:
- EODHD (incluida en nuestro plan): `/api/news` por tema (`t`) o por índice (`s`), con la polaridad
  de sentimiento del proveedor (ESTIMACIÓN suya, no nuestra).
- BCE: comunicados oficiales por RSS (gratuito).
- Prensa económica española por RSS público: Expansión (mercados y economía) y Cinco Días
  (portada). elEconomista rechaza la descarga automática (403): se respeta y no se usa.

SOLO para que las lea el titular. Ningún módulo de decisión las usa (test en
tests/unit/test_news.py). Se guarda titular, enlace, temas y sentimiento; no el texto: menos
licencia que gestionar y menos superficie para instrucciones escondidas. Los enlaces que no sean
https se descartan.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
import sqlalchemy as sa

from inversion.db.schema import news_item

USER_AGENT = "inversion-data-client/0.1"
EODHD_URL = "https://eodhd.com/api/news"
ECB_RSS = "https://www.ecb.europa.eu/rss/press.html"
# (fuente, tema, enlace) de los RSS; la fuente cabe en news_item.source (16).
RSS = (
    ("bce", "BCE (oficial)", ECB_RSS, None),
    ("expansion", "Expansión · mercados", "https://e00-expansion.uecdn.es/rss/mercados.xml", None),
    ("expansion", "Expansión · economía", "https://e00-expansion.uecdn.es/rss/economia.xml", None),
    # La portada de Cinco Días mezcla política, series y viajes: solo sus secciones económicas.
    (
        "cincodias",
        "Cinco Días",
        "https://feeds.elpais.com/mrss-s/pages/ep/site/cincodias.elpais.com/portada",
        r"^https://(elpais\.com/economia/|cincodias\.elpais\.com/(companias|mercados-financieros|"
        r"economia|fondos-y-planes|criptoactivos)/)",
    ),
)
SOURCE_NAMES = {"eodhd": "EODHD", "bce": "BCE", "expansion": "Expansión", "cincodias": "Cinco Días"}
# Temas y índices elegidos para una cartera de ETFs (los ETFs no tienen noticias propias).
TOPICS = ("ECB", "interest rates", "inflation", "recession")
SYMBOLS = {"GSPC.INDX": "S&P 500", "STOXX50E.INDX": "Euro Stoxx 50", "IBEX.INDX": "IBEX 35",
           "GLD.US": "oro"}  # fmt: skip
PER_QUERY = 30
MAX_TITLE = 400

Getter = Callable[[str, Mapping[str, str]], Any]


@dataclass(frozen=True)
class News:
    source: str
    url: str
    published_at: datetime
    title: str
    topic: str
    symbols: list[str] | None
    sentiment: float | None


def _safe_url(u: object) -> str | None:
    s = str(u or "").strip()
    return s if s.startswith("https://") and len(s) <= 512 else None


def _when(s: object) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def parse_eodhd(payload: Any, topic: str) -> list[News]:
    """Respuesta de `/api/news` → noticias válidas (enlace https, fecha con zona y titular)."""
    out = []
    for x in payload if isinstance(payload, list) else []:
        if not isinstance(x, Mapping):
            continue
        url, when = _safe_url(x.get("link")), _when(x.get("date"))
        title = " ".join(str(x.get("title") or "").split())[:MAX_TITLE]
        if not (url and when and title):
            continue
        sent = x.get("sentiment")
        pol = sent.get("polarity") if isinstance(sent, Mapping) else None
        syms = x.get("symbols")
        out.append(News("eodhd", url, when, title, topic,
                        [str(s) for s in syms][:20] if isinstance(syms, list) else None,
                        float(pol) if isinstance(pol, int | float) else None))  # fmt: skip
    return out


def parse_rss(xml_text: str, source: str = "bce", topic: str = "BCE (oficial)",
              allow: str | None = None) -> list[News]:  # fmt: skip
    out = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    for it in root.iter("item"):
        url = _safe_url(it.findtext("link"))
        title = " ".join((it.findtext("title") or "").split())[:MAX_TITLE]
        try:
            when = parsedate_to_datetime(it.findtext("pubDate") or "")
        except (TypeError, ValueError):
            continue
        if url and allow and not re.match(allow, url):
            continue
        if url and title and when.tzinfo:
            out.append(News(source, url, when, title, topic, None, None))
    return out


def fetch_all(api_key: str | None, get: Getter | None = None) -> tuple[list[News], list[str]]:
    """(noticias, errores). Un fallo de una consulta no tumba las demás: se anota y se sigue."""

    def _get(url: str, params: Mapping[str, str]) -> Any:
        r = httpx.get(
            url,
            params=dict(params),
            headers={"User-Agent": USER_AGENT},
            timeout=30,
            follow_redirects=True,
        )
        r.raise_for_status()
        return r.json() if url == EODHD_URL else r.text

    g = get or _get
    items: list[News] = []
    errors: list[str] = []
    queries: list[tuple[dict[str, str], str]] = []
    if api_key:
        queries += [({"t": t}, t) for t in TOPICS]
        queries += [({"s": s}, name) for s, name in SYMBOLS.items()]
    else:
        errors.append("EODHD sin clave: solo los RSS")
    for q, topic in queries:
        try:
            payload = g(EODHD_URL, {**q, "limit": str(PER_QUERY), "fmt": "json",
                                    "api_token": api_key or ""})  # fmt: skip
            items += parse_eodhd(payload, topic)
        except Exception as e:
            errors.append(f"eodhd {topic}: {type(e).__name__}")
    for source, topic, url, allow in RSS:
        try:
            items += parse_rss(str(g(url, {})), source, topic, allow)
        except Exception as e:  # una fuente caída no para las demás
            errors.append(f"{topic}: {type(e).__name__}")
    return items, errors


def store(conn: sa.Connection, items: Sequence[News], now: datetime) -> int:
    """Alta de las nuevas (fuente + enlace); las ya guardadas no se tocan. Devuelve las altas."""
    seen = {(s, u) for s, u in conn.execute(sa.select(news_item.c.source,
                                                      news_item.c.external_id))}  # fmt: skip
    rows, new = [], set()
    for n in items:
        key = (n.source, n.url)
        if key in seen or key in new:
            continue
        new.add(key)
        rows.append({"source": n.source, "external_id": n.url, "published_at": n.published_at,
                     "known_at": now, "title": n.title, "url": n.url, "topic": n.topic,
                     "symbols": n.symbols, "sentiment": n.sentiment})  # fmt: skip
    if rows:
        conn.execute(news_item.insert(), rows)
    return len(rows)
