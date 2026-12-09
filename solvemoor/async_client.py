from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Iterable
from decimal import Decimal
from typing import Any, Callable, Optional

import httpx

from .errors import (
    AuthError,
    NetworkError,
    SolveError,
    SolvemoorError,
    TimeoutError,
    ValidationError,
    create_api_error,
)
from .models import (
    BalanceResult,
    CreateTaskResult,
    PollTickInfo,
    PublicPrices,
    PublicStats,
    SolvedTask,
    TaskInput,
    TaskResult,
)
from .polling import (
    DEFAULT_BASE_URL,
    DEFAULT_MAX_POLL_INTERVAL_SECONDS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_POLL_INTERVAL_SECONDS,
    DEFAULT_SOLVE_TIMEOUT_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    SDK_VERSION,
    collect_task_secrets,
    compute_poll_delay_seconds,
    compute_retry_delay_seconds,
    decode_json_response,
    parse_balance_response,
    parse_create_task_response,
    parse_public_prices_response,
    parse_public_stats_response,
    parse_task_result_response,
    should_retry_error,
)
from .redact import mask_api_key, redact_secrets
from .validation import MAX_CLIENT_BODY_BYTES, normalize_task_payload, validate_base_url


class AsyncSolvemoorClient:
    """Asynchronous official client for the Solvemoor Client API.

    Use as an async context manager (`async with AsyncSolvemoorClient(...) as client:`)
    to ensure clean connection pool teardown. Never swallows `asyncio.CancelledError`.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        initial_delay: Optional[float] = None,
        poll_interval: float = DEFAULT_POLL_INTERVAL_SECONDS,
        max_poll_interval: float = DEFAULT_MAX_POLL_INTERVAL_SECONDS,
        solve_timeout: float = DEFAULT_SOLVE_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_create_task_on_ambiguous_error: bool = False,
        user_agent: Optional[str] = None,
        allow_insecure_http: bool = False,
        http_client: Optional[httpx.AsyncClient] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        raw_key = api_key if api_key is not None else os.environ.get("SOLVEMOOR_API_KEY")
        clean_key = raw_key.strip() if isinstance(raw_key, str) else ""
        self._api_key: Optional[str] = clean_key or None

        self.base_url = validate_base_url(base_url, allow_insecure_http=allow_insecure_http)
        self.timeout = _validate_positive_float(timeout, "timeout")
        self.poll_interval = _validate_positive_float(poll_interval, "poll_interval")
        self.initial_delay = (
            _validate_non_negative_float(initial_delay, "initial_delay")
            if initial_delay is not None
            else self.poll_interval
        )
        self.max_poll_interval = max(
            self.poll_interval,
            _validate_positive_float(max_poll_interval, "max_poll_interval"),
        )
        self.solve_timeout = _validate_positive_float(solve_timeout, "solve_timeout")
        if max_retries < 0:
            raise ValidationError(
                "ERROR_INVALID_FIELD",
                "max_retries must be >= 0. Field: max_retries.",
                field="max_retries",
            )
        self.max_retries = max_retries
        self.retry_create_task_on_ambiguous_error = retry_create_task_on_ambiguous_error

        ua_suffix = user_agent.strip() if user_agent else ""
        self._user_agent = (
            f"solvemoor-sdk-python/{SDK_VERSION} {ua_suffix}"
            if ua_suffix
            else f"solvemoor-sdk-python/{SDK_VERSION}"
        )

        if http_client is not None:
            self._client = http_client
            self._owns_client = False
        else:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout,
                transport=transport,
            )
            self._owns_client = True

    async def __aenter__(self) -> AsyncSolvemoorClient:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def __repr__(self) -> str:
        return (
            f"AsyncSolvemoorClient(base_url={self.base_url!r}, "
            f"api_key={mask_api_key(self._api_key)!r})"
        )

    async def create_task(
        self,
        task: TaskInput,
        *,
        timeout: Optional[float] = None,
    ) -> CreateTaskResult:
        """Submits a task via `POST /createTask`."""
        return await self._create_task_internal(task, timeout=timeout, deadline=None)

    async def _create_task_internal(
        self,
        task: TaskInput,
        *,
        timeout: Optional[float],
        deadline: Optional[float],
    ) -> CreateTaskResult:
        api_key = self._require_api_key()
        task_payload = normalize_task_payload(task)
        extra_secrets = collect_task_secrets(api_key, task_payload)

        body_bytes = json.dumps(
            {"clientKey": api_key, "task": task_payload},
            separators=(",", ":"),
        ).encode("utf-8")
        if len(body_bytes) > MAX_CLIENT_BODY_BYTES:
            raise ValidationError(
                "ERROR_PAYLOAD_TOO_LARGE",
                f"The request body exceeds the {MAX_CLIENT_BODY_BYTES}-byte limit.",
            )

        data, request_id = await self._request_with_retry(
            "POST",
            "/createTask",
            content=body_bytes,
            idempotent=False,
            extra_secrets=extra_secrets,
            timeout=timeout,
            deadline=deadline,
        )
        return parse_create_task_response(data, request_id)

    async def get_task_result(
        self,
        task_id: str,
        *,
        timeout: Optional[float] = None,
    ) -> TaskResult:
        """Polls a single task result via `POST /getTaskResult`."""
        return await self._get_task_result_internal(task_id, timeout=timeout, deadline=None)

    async def _get_task_result_internal(
        self,
        task_id: str,
        *,
        timeout: Optional[float],
        deadline: Optional[float],
    ) -> TaskResult:
        api_key = self._require_api_key()
        clean_id = task_id.strip() if isinstance(task_id, str) else ""
        if not clean_id:
            raise ValidationError(
                "ERROR_MISSING_FIELD",
                "A required field is missing. Field: taskId.",
                field="taskId",
            )

        body_bytes = json.dumps(
            {"clientKey": api_key, "taskId": clean_id},
            separators=(",", ":"),
        ).encode("utf-8")

        data, request_id = await self._request_with_retry(
            "POST",
            "/getTaskResult",
            content=body_bytes,
            idempotent=True,
            extra_secrets=[api_key],
            timeout=timeout,
            deadline=deadline,
        )
        return parse_task_result_response(data, clean_id, request_id)

    async def get_balance(self, *, timeout: Optional[float] = None) -> BalanceResult:
        """Fetches exact Decimal balance and enabled task prices via POST /getBalance."""
        api_key = self._require_api_key()
        body_bytes = json.dumps({"clientKey": api_key}, separators=(",", ":")).encode("utf-8")

        data, request_id = await self._request_with_retry(
            "POST",
            "/getBalance",
            content=body_bytes,
            idempotent=True,
            extra_secrets=[api_key],
            timeout=timeout,
        )
        return parse_balance_response(data, request_id)

    async def get_public_prices(self, *, timeout: Optional[float] = None) -> PublicPrices:
        """Fetches published prices via unauthenticated `GET /api/public/prices`."""
        data, request_id = await self._request_with_retry(
            "GET",
            "/api/public/prices",
            content=None,
            idempotent=True,
            extra_secrets=(),
            timeout=timeout,
        )
        return parse_public_prices_response(data, request_id)

    async def get_public_stats(self, *, timeout: Optional[float] = None) -> PublicStats:
        """Fetches real 24-hour stats via unauthenticated `GET /api/public/stats`."""
        data, request_id = await self._request_with_retry(
            "GET",
            "/api/public/stats",
            content=None,
            idempotent=True,
            extra_secrets=(),
            timeout=timeout,
        )
        return parse_public_stats_response(data, request_id)

    async def solve(
        self,
        task: TaskInput,
        *,
        timeout: Optional[float] = None,
        initial_delay: Optional[float] = None,
        poll_interval: Optional[float] = None,
        max_poll_interval: Optional[float] = None,
        on_poll: Optional[Callable[[PollTickInfo], None]] = None,
    ) -> SolvedTask:
        """Creates a task and polls asynchronously until `ready` or `failed`."""
        total_timeout = _validate_positive_float(
            timeout if timeout is not None else self.solve_timeout,
            "timeout",
        )
        base_poll = _validate_positive_float(
            poll_interval if poll_interval is not None else self.poll_interval,
            "poll_interval",
        )
        first_delay = (
            _validate_non_negative_float(initial_delay, "initial_delay")
            if initial_delay is not None
            else (base_poll if poll_interval is not None else self.initial_delay)
        )
        cap_poll = max(
            base_poll,
            _validate_positive_float(
                max_poll_interval if max_poll_interval is not None else self.max_poll_interval,
                "max_poll_interval",
            ),
        )

        start = time.monotonic()
        deadline = start + total_timeout

        create_remaining = deadline - time.monotonic()
        if create_remaining <= 0:
            raise TimeoutError(
                "SDK_TIMEOUT",
                f"Solve timed out after {total_timeout:.3f}s before task creation.",
            )

        created = await self._create_task_internal(
            task,
            timeout=min(self.timeout, create_remaining),
            deadline=deadline,
        )
        task_id = created.task_id
        attempt = 0

        if first_delay > 0:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    "SDK_TIMEOUT",
                    f"Solve timed out after {total_timeout:.3f}s waiting for task result.",
                    task_id=task_id,
                    request_id=created.request_id or None,
                )
            await asyncio.sleep(min(first_delay, remaining))

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    "SDK_TIMEOUT",
                    f"Solve timed out after {total_timeout:.3f}s waiting for task result.",
                    task_id=task_id,
                    request_id=created.request_id or None,
                )

            attempt += 1
            result = await self._get_task_result_internal(
                task_id,
                timeout=min(self.timeout, remaining),
                deadline=deadline,
            )

            if result.status == "ready":
                assert result.solution is not None
                elapsed_ms = max(0, int((time.monotonic() - start) * 1000))
                return SolvedTask(
                    task_id=result.task_id,
                    solution=result.solution,
                    cost=result.cost if result.cost is not None else Decimal("0"),
                    elapsed_ms=elapsed_ms,
                    request_id=result.request_id,
                )

            if result.status == "failed":
                err = create_api_error(
                    result.error_code or "ERROR_WORKER_FAILURE",
                    error_description=result.error_description,
                    http_status=200,
                    request_id=result.request_id or None,
                    task_id=result.task_id,
                )
                if isinstance(err, SolveError):
                    raise err
                raise SolveError(
                    result.error_code or "ERROR_WORKER_FAILURE",
                    result.error_description or "Task failed.",
                    http_status=200,
                    request_id=result.request_id or None,
                    task_id=result.task_id,
                )

            if on_poll is not None:
                on_poll(
                    PollTickInfo(
                        task_id=task_id,
                        attempt=attempt,
                        elapsed_ms=max(0, int((time.monotonic() - start) * 1000)),
                    )
                )

            after_remaining = deadline - time.monotonic()
            if after_remaining <= 0:
                raise TimeoutError(
                    "SDK_TIMEOUT",
                    f"Solve timed out after {total_timeout:.3f}s waiting for task result.",
                    task_id=task_id,
                    request_id=result.request_id or None,
                )

            delay = compute_poll_delay_seconds(attempt, base_poll, cap_poll)
            await asyncio.sleep(min(delay, after_remaining))

    def _require_api_key(self) -> str:
        if not self._api_key:
            raise AuthError(
                "ERROR_KEY_DOES_NOT_EXIST",
                (
                    "Missing Solvemoor API key. Pass api_key to AsyncSolvemoorClient "
                    "or set SOLVEMOOR_API_KEY."
                ),
                http_status=401,
            )
        return self._api_key

    async def _request_with_retry(
        self,
        method: str,
        path: str,
        *,
        content: Optional[bytes],
        idempotent: bool,
        extra_secrets: Iterable[Optional[str]],
        timeout: Optional[float],
        deadline: Optional[float] = None,
    ) -> tuple[dict[str, Any], str]:
        req_timeout = _validate_positive_float(
            timeout if timeout is not None else self.timeout,
            "timeout",
        )
        op_deadline = (
            deadline
            if deadline is not None
            else time.monotonic() + req_timeout * (self.max_retries + 1)
        )
        secrets_list = list(extra_secrets)

        attempt = 0
        while True:
            remaining_for_attempt = op_deadline - time.monotonic()
            if remaining_for_attempt <= 0:
                raise TimeoutError(
                    "SDK_TIMEOUT",
                    f"Operation deadline exceeded before calling {path}.",
                )
            try:
                return await self._send_once(
                    method,
                    path,
                    content=content,
                    timeout=min(req_timeout, remaining_for_attempt),
                    extra_secrets=secrets_list,
                )
            except SolvemoorError as err:
                can_retry = attempt < self.max_retries and should_retry_error(
                    err,
                    idempotent=idempotent,
                    retry_create_task_on_ambiguous_error=self.retry_create_task_on_ambiguous_error,
                )
                if not can_retry:
                    raise

                attempt += 1
                delay = compute_retry_delay_seconds(attempt, err.retry_after_seconds)
                remaining = op_deadline - time.monotonic()
                # Never overshoot the caller's deadline or retry earlier than Retry-After.
                if remaining <= 0 or delay >= remaining:
                    raise
                await asyncio.sleep(delay)

    async def _send_once(
        self,
        method: str,
        path: str,
        *,
        content: Optional[bytes],
        timeout: float,
        extra_secrets: Iterable[Optional[str]],
    ) -> tuple[dict[str, Any], str]:
        headers = {
            "Accept": "application/json",
            "User-Agent": self._user_agent,
        }
        if method == "POST":
            headers["Content-Type"] = "application/json; charset=utf-8"

        url = f"{self.base_url}{path}"
        try:
            response = await self._client.request(
                method,
                url,
                headers=headers,
                content=content,
                timeout=timeout,
            )
        except httpx.TimeoutException:
            raise TimeoutError(
                "SDK_TIMEOUT",
                f"HTTP request to {path} timed out after {timeout:.3f}s.",
                retryable=False,
                safe_to_retry_create_task=False,
            ) from None
        except httpx.HTTPError as exc:
            # Suppress raw __cause__ so unredacted proxy credentials never appear in tracebacks.
            raise NetworkError(
                "SDK_NETWORK_ERROR",
                redact_secrets(f"Network error calling {path}: {exc}", extra_secrets),
                retryable=True,
                safe_to_retry_create_task=False,
            ) from None

        return decode_json_response(response, path, extra_secrets)


def _validate_positive_float(value: float, field: str) -> float:
    if isinstance(value, bool) or value <= 0:
        raise ValidationError(
            "ERROR_INVALID_FIELD",
            f"{field} must be a positive number. Field: {field}.",
            field=field,
        )
    return float(value)


def _validate_non_negative_float(value: float, field: str) -> float:
    if isinstance(value, bool) or value < 0:
        raise ValidationError(
            "ERROR_INVALID_FIELD",
            f"{field} must be a non-negative number. Field: {field}.",
            field=field,
        )
    return float(value)
