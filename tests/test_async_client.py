from __future__ import annotations

import asyncio
import json
import time
from decimal import Decimal
from typing import Any

import httpx
import pytest

from solvemoor import (
    AsyncSolvemoorClient,
    PopularCaptchaTokenProxyLessTask,
    ServerError,
    SolveError,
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
        "X-Request-Id": "req-async-001",
    }
    if headers:
        merged.update(headers)
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return httpx.Response(status_code=status_code, content=text.encode("utf-8"), headers=merged)


def test_async_solve_balance_and_public_endpoints() -> None:
    poll_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal poll_calls
        if request.url.path == "/createTask":
            return _json_response({"errorId": 0, "taskId": "async-task-1"})
        if request.url.path == "/getTaskResult":
            poll_calls += 1
            if poll_calls == 1:
                return _json_response(
                    {"errorId": 0, "taskId": "async-task-1", "status": "processing"}
                )
            return _json_response(
                '{"errorId":0,"taskId":"async-task-1","status":"ready",'
                '"solution":{"token":"P1_async_tok","userAgent":"AsyncUA"},"cost":0.00070002}'
            )
        if request.url.path == "/getBalance":
            return _json_response(
                '{"errorId":0,"balance":99.00000005,"prices":{"PopularCaptchaTokenProxyLess":0.0007}}'
            )
        if request.url.path == "/api/public/prices":
            return _json_response('{"items":[],"updated_at":null}')
        if request.url.path == "/api/public/stats":
            return _json_response('{"window":"24h","items":[]}')
        return httpx.Response(404)

    async def run() -> None:
        async with AsyncSolvemoorClient(
            api_key=TEST_API_KEY,
            initial_delay=0.005,
            poll_interval=0.01,
            transport=httpx.MockTransport(handler),
        ) as client:
            bal = await client.get_balance()
            assert isinstance(bal.balance, Decimal)
            assert bal.balance == Decimal("99.00000005")

            solved = await client.solve(
                PopularCaptchaTokenProxyLessTask(
                    website_url=VALID_URL,
                    website_key=VALID_SITEKEY,
                )
            )
            assert solved.task_id == "async-task-1"
            assert solved.solution.token == "P1_async_tok"
            assert solved.cost == Decimal("0.00070002")

            prices = await client.get_public_prices()
            assert prices.updated_at is None
            stats = await client.get_public_stats()
            assert stats.window == "24h"

    asyncio.run(run())


def test_async_cancellation_propagates_promptly() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/createTask":
            return _json_response({"errorId": 0, "taskId": "async-cancel-1"})
        return _json_response(
            {"errorId": 0, "taskId": "async-cancel-1", "status": "processing"}
        )

    async def run() -> float:
        async with AsyncSolvemoorClient(
            api_key=TEST_API_KEY,
            initial_delay=5.0,
            poll_interval=5.0,
            transport=httpx.MockTransport(handler),
        ) as client:
            start = time.monotonic()
            task = asyncio.create_task(
                client.solve(
                    PopularCaptchaTokenProxyLessTask(
                        website_url=VALID_URL,
                        website_key=VALID_SITEKEY,
                    )
                )
            )
            await asyncio.sleep(0.02)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            return time.monotonic() - start

    elapsed = asyncio.run(run())
    assert elapsed < 0.25, f"Expected fast cancellation, got {elapsed:.3f}s"


def test_async_anti_double_charge_and_failed_task() -> None:
    create_calls = 0

    def fail_500_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal create_calls
        create_calls += 1
        return _json_response(
            {
                "errorId": 1,
                "errorCode": "ERROR_INTERNAL",
                "errorDescription": "An unexpected server error occurred.",
                "requestId": "req-500",
            },
            status_code=500,
        )

    async def run_ambiguous() -> None:
        async with AsyncSolvemoorClient(
            api_key=TEST_API_KEY,
            max_retries=3,
            transport=httpx.MockTransport(fail_500_handler),
        ) as client:
            with pytest.raises(ServerError):
                await client.create_task(
                    PopularCaptchaTokenProxyLessTask(
                        website_url=VALID_URL,
                        website_key=VALID_SITEKEY,
                    )
                )

    asyncio.run(run_ambiguous())
    assert create_calls == 1

    def solve_fail_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/createTask":
            return _json_response({"errorId": 0, "taskId": "t-af"})
        return _json_response(
            {
                "errorId": 1,
                "taskId": "t-af",
                "status": "failed",
                "errorCode": "ERROR_TASK_TIMEOUT",
                "cost": 0,
            },
            headers={"X-Request-Id": "req-af"},
        )

    async def run_failed() -> None:
        async with AsyncSolvemoorClient(
            api_key=TEST_API_KEY,
            initial_delay=0.0,
            poll_interval=0.01,
            transport=httpx.MockTransport(solve_fail_handler),
        ) as client:
            with pytest.raises(SolveError) as exc_info:
                await client.solve(
                    PopularCaptchaTokenProxyLessTask(
                        website_url=VALID_URL,
                        website_key=VALID_SITEKEY,
                    )
                )
            assert exc_info.value.error_code == "ERROR_TASK_TIMEOUT"
            assert exc_info.value.request_id == "req-af"

    asyncio.run(run_failed())
