"""Cliente HTTP común de los adaptadores: límite de peticiones, reintentos y secretos fuera de logs.

- Reintenta errores de red, 429 y 5xx con espera exponencial (respeta `Retry-After` en 429).
- Los demás 4xx fallan sin reintentar.
- Los parámetros secretos (claves de API) se eliminan de la URL, de los mensajes de error y del
  manifiesto. El logger de httpx registra las URLs completas en INFO, así que se sube a WARNING.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from inversion.core.logging import get_logger
from inversion.providers.config import ProviderConfig

for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

log = get_logger(__name__)
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
MAX_RETRY_AFTER_S = 300.0


class ProviderHTTPError(RuntimeError):
    def __init__(self, message: str, *, status: int | None, url: str) -> None:
        super().__init__(f"{message} (HTTP {status}) {url}")
        self.status = status
        self.url = url


@dataclass(frozen=True)
class HttpResponse:
    url: str  # sin secretos
    params: dict[str, str]  # sin secretos
    status: int
    content: bytes
    content_type: str | None
    fetched_at: datetime


def redact_params(params: Mapping[str, object], secret: tuple[str, ...]) -> dict[str, str]:
    return {k: str(v) for k, v in params.items() if k not in secret}


def redact_url(url: str, secret: tuple[str, ...]) -> str:
    u = httpx.URL(url)
    kept: list[tuple[str, str | int | float | bool | None]] = [
        (k, v) for k, v in u.params.multi_items() if k not in secret
    ]
    return str(u.copy_with(params=httpx.QueryParams(kept)) if kept else u.copy_with(query=None))


class HttpClient:
    def __init__(
        self,
        cfg: ProviderConfig,
        *,
        user_agent: str,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._cfg = cfg
        self._sleep = sleep
        self._monotonic = monotonic
        self._now = now
        self._last_request: float | None = None
        self._lock = threading.Lock()
        self._client = httpx.Client(
            headers={"User-Agent": user_agent},
            timeout=cfg.timeout_s,
            transport=transport,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> HttpClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _throttle(self) -> None:
        # Seguro con varios hilos: cada petición reserva su turno bajo el cerrojo y espera fuera
        # de él, de modo que el intervalo mínimo se respeta entre todas las peticiones.
        with self._lock:
            now = self._monotonic()
            slot = now
            if self._last_request is not None:
                slot = max(now, self._last_request + self._cfg.min_interval_s)
            self._last_request = slot
        if slot > now:
            self._sleep(slot - now)

    def get(self, url: str, params: Mapping[str, object] | None = None) -> HttpResponse:
        params = dict(params or {})
        secret = self._cfg.secret_params
        safe_params = redact_params(params, secret)
        safe_url = redact_url(str(httpx.URL(url, params=safe_params)), secret)
        last_error: str = ""
        status: int | None = None
        for attempt in range(1, self._cfg.max_retries + 1):
            self._throttle()
            try:
                resp = self._client.get(url, params={k: str(v) for k, v in params.items()})
            except httpx.TransportError as exc:
                # El mensaje de httpx puede incluir la URL con secretos: solo se guarda el tipo.
                last_error, status = f"error de red {type(exc).__name__}", None
                wait = self._cfg.backoff_s * 2 ** (attempt - 1)
            else:
                status = resp.status_code
                if status < 400:
                    return HttpResponse(
                        url=safe_url,
                        params=safe_params,
                        status=status,
                        content=resp.content,
                        content_type=resp.headers.get("content-type"),
                        fetched_at=self._now(),
                    )
                if status not in RETRY_STATUS:
                    raise ProviderHTTPError("respuesta de error", status=status, url=safe_url)
                last_error = "respuesta reintentable"
                wait = self._cfg.backoff_s * 2 ** (attempt - 1)
                retry_after = resp.headers.get("retry-after", "")
                if status == 429 and retry_after.isdigit():
                    wait = min(float(retry_after), MAX_RETRY_AFTER_S)
            if attempt < self._cfg.max_retries:
                log.warning("reintento_http", url=safe_url, status=status, intento=attempt)
                self._sleep(wait)
        raise ProviderHTTPError(
            f"{last_error} tras {self._cfg.max_retries} intentos", status=status, url=safe_url
        )
