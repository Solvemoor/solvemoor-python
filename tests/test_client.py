from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import httpx
import pytest

from solvemoor import (
    AuthError,
    BalanceError,
    NetworkError,
    PopularCaptchaEnterpriseInvisibleTokenTask,
    PopularCaptchaEnterpriseTokenTask,
    PopularCaptchaInvisibleTokenProxyLessTask,
    PopularCaptchaInvisibleTokenTask,
    PopularCaptchaTokenProxyLessTask,
    PopularCaptchaTokenTask,
    ProxyConfig,
    RateLimitError,
    ServerError,
    ServiceUnavailableError,
    SolveError,
    SolvemoorClient,
    TaskExpiredError,
    TaskNotFoundError,
    TimeoutError,
    ValidationError,
)

VALID_SITEKEY = "00000000-0000-4000-8000-000000000000"
VALID_URL = "https://example.com/login"
TEST_API_KEY = "sm_live_0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"


def _json_response(
    payload: Any,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    merged = {
        "Content-Type": "application/json; charset=utf-8",
        "X-Request-Id": "req-py-001",
    }
    if headers:
        merged.update(headers)
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return httpx.Response(status_code=status_code, content=text.encode("utf-8"), headers=merged)


def test_create_task_and_all_six_task_types() -> None:
    submitted: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/createTask"
        body = json.loads(request.content.decode("utf-8"))
        assert body["clientKey"] == TEST_API_KEY
        submitted.append(body["task"])
        return _json_response(
            {"errorId": 0, "taskId": "7f3c9d5e-2a1b-4c8d-9e0f-1a2b3c4d5e6f"},
            headers={"X-Request-Id": "req-create"},
        )

    tasks = [
        PopularCaptchaTokenTask(
            website_url=VALID_URL,
            website_key=VALID_SITEKEY,
            proxy="http://user:pass@203.0.113.1:8080",
        ),
        PopularCaptchaTokenProxyLessTask(
            website_url=VALID_URL,
            website_key=VALID_SITEKEY,
        ),
        PopularCaptchaInvisibleTokenTask(
            website_url=VALID_URL,
            website_key=VALID_SITEKEY,
            proxy=ProxyConfig(
                host="203.0.113.2",
                port=1080,
                username="u",
                password="p",
                type="socks5",
            ),
        ),
        PopularCaptchaInvisibleTokenProxyLessTask(
            website_url=VALID_URL,
            website_key=VALID_SITEKEY,
            user_agent="Mozilla/5.0",
        ),
        PopularCaptchaEnterpriseTokenTask(
            website_url=VALID_URL,
            website_key=VALID_SITEKEY,
            proxy="socks5://203.0.113.3:1080",
            rqdata="rq-ent-1",
        ),
        PopularCaptchaEnterpriseInvisibleTokenTask(
            website_url=VALID_URL,
            website_key=VALID_SITEKEY,
            proxy=ProxyConfig(host="proxy.example.net", port="8443", type="https"),
        ),
        # Also verify raw camelCase dict works seamlessly
        {
            "type": "PopularCaptchaTokenProxyLess",
            "websiteURL": VALID_URL,
            "websiteKey": VALID_SITEKEY,
        },
    ]

    with SolvemoorClient(api_key=TEST_API_KEY, transport=httpx.MockTransport(handler)) as client:
        for task in tasks:
            res = client.create_task(task)
            assert res.error_id == 0
            assert res.task_id == "7f3c9d5e-2a1b-4c8d-9e0f-1a2b3c4d5e6f"
            assert res.request_id == "req-create"

    assert [t["type"] for t in submitted] == [
        "PopularCaptchaToken",
        "PopularCaptchaTokenProxyLess",
        "PopularCaptchaInvisibleToken",
        "PopularCaptchaInvisibleTokenProxyLess",
        "PopularCaptchaEnterpriseToken",
        "PopularCaptchaEnterpriseInvisibleToken",
        "PopularCaptchaTokenProxyLess",
    ]


def test_get_balance_exact_decimal_precision() -> None:
    raw = (
        '{"errorId":0,"balance":1234567890.12345678,'
        '"prices":{"PopularCaptchaToken":0.00060001,"PopularCaptchaEnterpriseToken":0.00700000}}'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/getBalance"
        return _json_response(raw, headers={"X-Request-Id": "req-bal"})

    with SolvemoorClient(api_key=TEST_API_KEY, transport=httpx.MockTransport(handler)) as client:
        bal = client.get_balance()

    assert isinstance(bal.balance, Decimal)
    assert bal.balance == Decimal("1234567890.12345678")
    assert isinstance(bal.prices["PopularCaptchaToken"], Decimal)
    assert bal.prices["PopularCaptchaToken"] == Decimal("0.00060001")
    assert bal.prices["PopularCaptchaEnterpriseToken"] == Decimal("0.00700000")
    assert bal.request_id == "req-bal"


def test_get_task_result_processing_ready_and_http200_failed() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return _json_response({"errorId": 0, "taskId": "t-1", "status": "processing"})
        if calls == 2:
            return _json_response(
                '{"errorId":0,"taskId":"t-1","status":"ready",'
                '"solution":{"token":"P1_tok","userAgent":"UA/1"},"cost":0.00070005}',
                headers={"X-Request-Id": "req-ready"},
            )
        return _json_response(
            {
                "errorId": 1,
                "taskId": "t-2",
                "status": "failed",
                "errorCode": "ERROR_CAPTCHA_UNSOLVABLE",
                "cost": 0,
            },
            headers={"X-Request-Id": "req-fail"},
        )

    with SolvemoorClient(api_key=TEST_API_KEY, transport=httpx.MockTransport(handler)) as client:
        r1 = client.get_task_result("t-1")
        assert r1.status == "processing"

        r2 = client.get_task_result("t-1")
        assert r2.status == "ready"
        assert r2.solution is not None
        assert r2.solution.token == "P1_tok"
        assert isinstance(r2.cost, Decimal)
        assert r2.cost == Decimal("0.00070005")
        assert r2.request_id == "req-ready"

        r3 = client.get_task_result("t-2")
        assert r3.status == "failed"
        assert r3.error_id == 1
        assert r3.error_code == "ERROR_CAPTCHA_UNSOLVABLE"
        assert r3.error_description == "The captcha could not be solved after the maximum attempts."
        assert r3.cost == Decimal("0")
        assert r3.request_id == "req-fail"


def test_public_prices_and_stats_without_api_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        if request.url.path == "/api/public/prices":
            return _json_response(
                '{"items":[{"type":"PopularCaptchaToken","price_usd":0.00070001,'
                '"proxy_required":true,"invisible":false,"enterprise":false,"enabled":true},'
                '{"type":"PopularCaptchaEnterpriseToken","price_usd":null,'
                '"proxy_required":true,"invisible":false,"enterprise":true,"enabled":false}],'
                '"updated_at":"2026-11-12T00:00:00Z"}'
            )
        return _json_response(
            {
                "window": "24h",
                "items": [
                    {
                        "type": "PopularCaptchaToken",
                        "samples": 120,
                        "success_rate": 0.975,
                        "p50_ms": 1840.25,
                        "p95_ms": 4210.5,
                    },
                    {
                        "type": "PopularCaptchaTokenProxyLess",
                        "samples": 12,
                        "success_rate": None,
                        "p50_ms": None,
                        "p95_ms": None,
                    },
                ],
            }
        )

    with SolvemoorClient(transport=httpx.MockTransport(handler)) as client:
        prices = client.get_public_prices()
        assert len(prices.items) == 2
        assert prices.items[0].price_usd == Decimal("0.00070001")
        assert prices.items[1].price_usd is None
        assert prices.updated_at == "2026-11-12T00:00:00Z"

        stats = client.get_public_stats()
        assert stats.window == "24h"
        assert stats.items[0].success_rate == Decimal("0.975")
        assert stats.items[1].samples == 12
        assert stats.items[1].success_rate is None
        assert stats.items[1].p50_ms is None
        assert stats.items[1].p95_ms is None


def test_solve_happy_path_failed_and_timeout() -> None:
    poll_count = 0

    def happy_handler(request: httpx.Request) -> httpx.Response:
        nonlocal poll_count
        if request.url.path == "/createTask":
            return _json_response({"errorId": 0, "taskId": "task-ok"})
        poll_count += 1
        if poll_count < 3:
            return _json_response({"errorId": 0, "taskId": "task-ok", "status": "processing"})
        return _json_response(
            '{"errorId":0,"taskId":"task-ok","status":"ready",'
            '"solution":{"token":"P1_ok","userAgent":"UA"},"cost":0.0007}'
        )

    ticks: list[int] = []
    with SolvemoorClient(
        api_key=TEST_API_KEY,
        initial_delay=0.005,
        poll_interval=0.01,
        max_poll_interval=0.02,
        transport=httpx.MockTransport(happy_handler),
    ) as client:
        solved = client.solve(
            PopularCaptchaTokenProxyLessTask(website_url=VALID_URL, website_key=VALID_SITEKEY),
            on_poll=lambda info: ticks.append(info.attempt),
        )
    assert solved.task_id == "task-ok"
    assert solved.solution.token == "P1_ok"
    assert solved.cost == Decimal("0.0007")
    assert ticks == [1, 2]

    # Failed stops immediately
    fail_polls = 0

    def fail_handler(request: httpx.Request) -> httpx.Response:
        nonlocal fail_polls
        if request.url.path == "/createTask":
            return _json_response({"errorId": 0, "taskId": "task-fail"})
        fail_polls += 1
        return _json_response(
            {
                "errorId": 1,
                "taskId": "task-fail",
                "status": "failed",
                "errorCode": "ERROR_PROXY_BANNED",
                "cost": 0,
            },
            headers={"X-Request-Id": "req-fail-x"},
        )

    with (
        SolvemoorClient(
            api_key=TEST_API_KEY,
            initial_delay=0.0,
            poll_interval=0.01,
            transport=httpx.MockTransport(fail_handler),
        ) as client,
        pytest.raises(SolveError) as exc_info,
    ):
        client.solve(
            PopularCaptchaTokenTask(
                website_url=VALID_URL,
                website_key=VALID_SITEKEY,
                proxy="http://203.0.113.1:8080",
            )
        )
    assert exc_info.value.error_code == "ERROR_PROXY_BANNED"
    assert exc_info.value.task_id == "task-fail"
    assert exc_info.value.request_id == "req-fail-x"
    assert fail_polls == 1

    # Timeout carries task_id
    def slow_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/createTask":
            return _json_response({"errorId": 0, "taskId": "task-slow"})
        return _json_response({"errorId": 0, "taskId": "task-slow", "status": "processing"})

    with (
        SolvemoorClient(
            api_key=TEST_API_KEY,
            initial_delay=0.005,
            poll_interval=0.015,
            max_poll_interval=0.015,
            transport=httpx.MockTransport(slow_handler),
        ) as client,
        pytest.raises(TimeoutError) as timeout_info,
    ):
        client.solve(
            PopularCaptchaTokenProxyLessTask(website_url=VALID_URL, website_key=VALID_SITEKEY),
            timeout=0.045,
        )
    assert timeout_info.value.task_id == "task-slow"


def test_anti_double_charge_and_pre_hold_retry_after() -> None:
    task = PopularCaptchaTokenProxyLessTask(website_url=VALID_URL, website_key=VALID_SITEKEY)

    # Ambiguous failures MUST NOT retry create_task by default
    ambiguous_cases: list[tuple[str, Any, type[Exception]]] = [
        (
            "connect error",
            lambda _r: (_ for _ in ()).throw(httpx.ConnectError("connection reset")),
            NetworkError,
        ),
        (
            "timeout",
            lambda _r: (_ for _ in ()).throw(httpx.ReadTimeout("read timed out")),
            TimeoutError,
        ),
        (
            "500 internal",
            lambda _r: _json_response(
                {
                    "errorId": 1,
                    "errorCode": "ERROR_INTERNAL",
                    "errorDescription": "An unexpected server error occurred.",
                    "requestId": "req-500",
                },
                status_code=500,
            ),
            ServerError,
        ),
        (
            "502 bad gateway",
            lambda _r: httpx.Response(502, text="Bad Gateway"),
            ServerError,
        ),
        (
            "504 gateway timeout",
            lambda _r: _json_response(
                {
                    "errorId": 1,
                    "errorCode": "ERROR_GATEWAY_TIMEOUT",
                    "errorDescription": "The gateway timed out waiting for an internal service.",
                    "requestId": "req-504",
                },
                status_code=504,
            ),
            ServerError,
        ),
    ]

    for label, responder, expected_exc in ambiguous_cases:
        calls = 0

        def wrapped(request: httpx.Request, fn: Any = responder) -> httpx.Response:
            nonlocal calls
            calls += 1
            return fn(request)

        with (
            SolvemoorClient(
                api_key=TEST_API_KEY,
                max_retries=3,
                transport=httpx.MockTransport(wrapped),
            ) as client,
            pytest.raises(expected_exc),
        ):
            client.create_task(task)
        assert calls == 1, f"create_task must not auto-retry on {label}"

    # Pre-hold 429 & 503 with Retry-After DO retry cleanly
    pre_hold_calls = 0

    def pre_hold_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal pre_hold_calls
        pre_hold_calls += 1
        if pre_hold_calls == 1:
            return _json_response(
                {
                    "errorId": 1,
                    "errorCode": "ERROR_RATE_LIMITED",
                    "errorDescription": "The key exceeded its rate limit. Check Retry-After.",
                    "requestId": "req-429",
                },
                status_code=429,
                headers={"Retry-After": "0"},
            )
        if pre_hold_calls == 2:
            return _json_response(
                {
                    "errorId": 1,
                    "errorCode": "ERROR_NO_SLOT_AVAILABLE",
                    "errorDescription": (
                        "No matching worker or queue capacity is available. Check Retry-After."
                    ),
                    "requestId": "req-503",
                },
                status_code=503,
                headers={"Retry-After": "0"},
            )
        return _json_response({"errorId": 0, "taskId": "task-retried"})

    with SolvemoorClient(
        api_key=TEST_API_KEY,
        max_retries=3,
        transport=httpx.MockTransport(pre_hold_handler),
    ) as client:
        res = client.create_task(task)
    assert pre_hold_calls == 3
    assert res.task_id == "task-retried"


def test_error_mapping_validation_and_insecure_http_guard() -> None:
    def status_client(
        code: str,
        status: int,
        headers: dict[str, str] | None = None,
    ) -> SolvemoorClient:
        return SolvemoorClient(
            api_key=TEST_API_KEY,
            max_retries=0,
            transport=httpx.MockTransport(
                lambda _r: _json_response(
                    {
                        "errorId": 1,
                        "errorCode": code,
                        "errorDescription": "err",
                        "requestId": "req-e",
                    },
                    status_code=status,
                    headers=headers,
                )
            ),
        )

    with status_client("ERROR_KEY_DOES_NOT_EXIST", 401) as c, pytest.raises(AuthError):
        c.get_balance()
    with status_client("ERROR_ZERO_BALANCE", 402) as c, pytest.raises(BalanceError):
        c.get_balance()
    with status_client("ERROR_NO_SUCH_TASK", 404) as c, pytest.raises(TaskNotFoundError):
        c.get_task_result("00000000-0000-4000-8000-000000000000")
    with status_client("ERROR_TASK_EXPIRED", 410) as c, pytest.raises(TaskExpiredError):
        c.get_task_result("00000000-0000-4000-8000-000000000000")
    with (
        status_client("ERROR_RATE_LIMITED", 429, {"Retry-After": "17"}) as c,
        pytest.raises(RateLimitError) as rl,
    ):
        c.get_balance()
    assert rl.value.retry_after_seconds == 17
    with (
        status_client("ERROR_MAINTENANCE", 503, {"Retry-After": "30"}) as c,
        pytest.raises(ServiceUnavailableError) as su,
    ):
        c.get_balance()
    assert su.value.retry_after_seconds == 30

    # Insecure HTTP guard
    with pytest.raises(ValidationError):
        SolvemoorClient(api_key=TEST_API_KEY, base_url="http://api.solvemoor.com")

    # Localhost allowed
    with SolvemoorClient(api_key=TEST_API_KEY, base_url="http://127.0.0.1:8080") as local_c:
        assert local_c.base_url == "http://127.0.0.1:8080"

    # Client-side validation fails fast with zero network calls
    called = False

    def should_not_run(_r: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return _json_response({})

    with SolvemoorClient(api_key=TEST_API_KEY, transport=httpx.MockTransport(should_not_run)) as c:
        with pytest.raises(ValidationError) as v1:
            c.create_task(
                PopularCaptchaTokenProxyLessTask(
                    website_url="ftp://example.com",
                    website_key=VALID_SITEKEY,
                )
            )
        assert v1.value.error_code == "ERROR_INVALID_WEBSITE_URL"
        with pytest.raises(ValidationError) as v2:
            c.create_task(
                PopularCaptchaTokenProxyLessTask(
                    website_url=VALID_URL,
                    website_key="bad-uuid",
                )
            )
        assert v2.value.error_code == "ERROR_INVALID_WEBSITE_KEY"
    assert called is False


def test_retry_after_exceeding_solve_timeout_fails_fast() -> None:
    import time

    calls = 0

    def handler(_req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _json_response(
            {
                "errorId": 1,
                "errorCode": "ERROR_RATE_LIMITED",
                "errorDescription": "The key exceeded its rate limit. Check Retry-After.",
                "requestId": "req-rl-60",
            },
            status_code=429,
            headers={"Retry-After": "60"},
        )

    start = time.monotonic()
    with (
        SolvemoorClient(
            api_key=TEST_API_KEY,
            max_retries=3,
            transport=httpx.MockTransport(handler),
        ) as client,
        pytest.raises(RateLimitError) as exc_info,
    ):
        client.solve(
            PopularCaptchaTokenProxyLessTask(website_url=VALID_URL, website_key=VALID_SITEKEY),
            timeout=0.1,
        )
    elapsed = time.monotonic() - start
    assert calls == 1
    assert exc_info.value.retry_after_seconds == 60
    assert elapsed < 0.25, f"Expected fast failure, got {elapsed:.3f}s"
