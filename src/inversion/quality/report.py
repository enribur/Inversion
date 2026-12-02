"""Genera el informe de cobertura en docs/calidad/<fecha>_cobertura.md.

uv run python -m inversion.quality.report
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

import sqlalchemy as sa

from inversion.core.config import REPO_ROOT
from inversion.quality.coverage import collect, render_markdown


def main() -> int:
    url = os.environ.get("INVERSION_DATABASE_URL")
    if not url:
        raise SystemExit("Define INVERSION_DATABASE_URL")
    today = datetime.now(UTC).date()
    with sa.create_engine(url).connect() as conn:
        text = render_markdown(collect(conn), generated=today)
    out = REPO_ROOT / "docs" / "calidad" / f"{today.isoformat()}_cobertura.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
