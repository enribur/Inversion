"""Señal de vida externa (hito 2.6; titular: healthchecks.io).

Un ping sin datos a la URL de comprobación (`HEALTHCHECK_URL` en `.env`, creada por el
titular): si deja de llegar, el servicio avisa por su cuenta aunque el Mac esté apagado o sin red,
justo cuando el aviso interno no puede salir. Nunca se envía contenido; el User-Agent es genérico.
Un fallo del ping no detiene la operación (se registra y se sigue).
"""

from __future__ import annotations

import os
import urllib.error
import urllib.request
from typing import Literal

USER_AGENT = "inversion-data-client/0.1"


def ping(status: Literal["ok", "start", "fail"] = "ok", url: str | None = None,
         timeout: float = 10.0) -> str:  # fmt: skip
    """Devuelve «enviado», «sin configurar» o el motivo del fallo (sin la URL: lleva el token)."""
    base = url if url is not None else os.environ.get("HEALTHCHECK_URL", "")
    if not base:
        return "sin configurar"
    if not base.startswith("https://"):
        return "URL no https: no se envía"
    target = base.rstrip("/") + ("" if status == "ok" else f"/{status}")
    req = urllib.request.Request(target, method="POST", data=b"",
                                 headers={"User-Agent": USER_AGENT})  # fmt: skip
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return "enviado" if 200 <= resp.status < 300 else f"respuesta {resp.status}"
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        return f"fallo: {type(err).__name__}"
