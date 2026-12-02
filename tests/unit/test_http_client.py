from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from inversion.providers.config import ProviderConfig
from inversion.providers.http import HttpClient, ProviderHTTPError, redact_url

SECRET = "SUPERSECRETO123"
CFG = ProviderConfig(
    base_url="https://api.example.com",
    license="test",
    api_key_env="X_KEY",
    secret_params=("api_token",),
    min_interval_s=0.5,
    timeout_s=5,
    max_retries=3,
    backoff_s=1.0,
    correction_window_days=0,
)


def _client(handler: Callable[[httpx.Request], httpx.Response], sleeps: list[float]) -> HttpClient:
    clock = iter(float(i) * 10 for i in range(1000))  # cada llamada avanza 10 s: sin espera
    return HttpClient(
        CFG,
        user_agent="ua-test",
        transport=httpx.MockTransport(handler),
        sleep=sleeps.append,
        monotonic=lambda: next(clock),
    )


def test_success_redacts_secret_and_sends_user_agent() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=b"ok", headers={"content-type": "text/csv"})

    resp = _client(handler, []).get(
        "https://api.example.com/eod", {"api_token": SECRET, "from": "2024-01-01"}
    )
    assert resp.content == b"ok" and resp.status == 200
    assert seen[0].url.params["api_token"] == SECRET  # la petición real sí lleva la clave
    assert seen[0].headers["user-agent"] == "ua-test"
    assert SECRET not in resp.url and "api_token" not in resp.params
    assert resp.params == {"from": "2024-01-01"}


def test_retries_5xx_with_exponential_backoff() -> None:
    codes = iter([500, 503, 200])
    sleeps: list[float] = []
    resp = _client(lambda r: httpx.Response(next(codes)), sleeps).get("https://api.example.com/a")
    assert resp.status == 200
    assert sleeps == [1.0, 2.0]


def test_respects_retry_after_on_429() -> None:
    codes = iter([429, 200])
    sleeps: list[float] = []
    _client(lambda r: httpx.Response(next(codes), headers={"retry-after": "7"}), sleeps).get(
        "https://api.example.com/a"
    )
    assert sleeps == [7.0]


def test_client_error_fails_without_retry_and_without_secret() -> None:
    calls: list[int] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(403)

    with pytest.raises(ProviderHTTPError) as exc:
        _client(handler, []).get("https://api.example.com/a", {"api_token": SECRET})
    assert len(calls) == 1 and exc.value.status == 403
    assert SECRET not in str(exc.value)


def test_transport_errors_exhaust_retries_without_leaking_secret() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"fallo conectando a {req.url}")

    sleeps: list[float] = []
    with pytest.raises(ProviderHTTPError) as exc:
        _client(handler, sleeps).get("https://api.example.com/a", {"api_token": SECRET})
    assert SECRET not in str(exc.value)
    assert sleeps == [1.0, 2.0]


def test_throttle_waits_min_interval() -> None:
    sleeps: list[float] = []
    clock = iter([0.0, 0.1, 0.5])  # 1.ª petición en t=0; la 2.ª llega en t=0,1 → espera 0,4 s
    client = HttpClient(
        CFG,
        user_agent="ua",
        transport=httpx.MockTransport(lambda r: httpx.Response(200)),
        sleep=sleeps.append,
        monotonic=lambda: next(clock),
    )
    client.get("https://api.example.com/a")
    client.get("https://api.example.com/b")
    assert sleeps == [pytest.approx(0.4)]


def test_httpx_logger_does_not_log_urls_at_info() -> None:
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


def test_redact_url_removes_only_secret_params() -> None:
    url = f"https://e.com/p?api_token={SECRET}&fmt=json"
    assert redact_url(url, ("api_token",)) == "https://e.com/p?fmt=json"
    assert redact_url(f"https://e.com/p?api_token={SECRET}", ("api_token",)) == "https://e.com/p"


def test_throttle_is_shared_between_threads() -> None:
    # 8 peticiones simultáneas desde 4 hilos, con el mismo instante: los turnos quedan
    # escalonados a 0,5 s (0; 0,5; 1,0...), sin dos peticiones en el mismo turno.
    sleeps: list[float] = []
    client = HttpClient(
        CFG,
        user_agent="ua",
        transport=httpx.MockTransport(lambda r: httpx.Response(200)),
        sleep=sleeps.append,
        monotonic=lambda: 100.0,
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda i: client.get(f"https://api.example.com/{i}"), range(8)))
    assert sorted(sleeps) == pytest.approx([0.5 * k for k in range(1, 8)])
