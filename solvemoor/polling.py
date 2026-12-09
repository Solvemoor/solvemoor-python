from __future__ import annotations

import json
import random
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Optional, cast

import httpx

from .errors import (
    NetworkError,
    SolvemoorError,
    TimeoutError,
    create_api_error,
    lookup_error_description,
    parse_retry_after_seconds,
)
from .models import (
    BalanceResult,
    CreateTaskResult,
    PublicPriceItem,
    PublicPrices,
    PublicStats,
    PublicStatsItem,
    TaskResult,
    TaskSolution,
    TaskType,
)
from .redact import redact_secrets
from .validation import is_task_type

DEFAULT_BASE_URL = "https://api.solvemoor.com"
SDK_VERSION = "0.1.1"

DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_POLL_INTERVAL_SECONDS = 1.5
DEFAULT_MAX_POLL_INTERVAL_SECONDS = 5.0
DEFAULT_SOLVE_TIMEOUT_SECONDS = 120.0
DEFAULT_MAX_RETRIES = 3


def compute_poll_delay_seconds(
    attempt: int,
    base_interval: float,
    max_interval: float,
    *,
    random_fn: Callable[[], float] = random.random,
) -> float:
    """Adaptive poll delay with ±15% jitter: min(max, base * 1.35^(attempt - 1))."""
    safe_base = max(0.01, base_interval)
    safe_max = max(safe_base, max_interval)
    raw = min(safe_max, safe_base * (1.35 ** max(0, attempt - 1)))
    jitter = 0.85 + random_fn() * 0.30
    return max(0.01, raw * jitter)


def compute_retry_delay_seconds(
    retry_number: int,
    retry_after_seconds: Optional[int],
    *,
    random_fn: Callable[[], float] = random.random,
) -> float:
    """Retry backoff delay honoring Retry-After when supplied."""
    if retry_after_seconds is not None and retry_after_seconds >= 0:
        return float(retry_after_seconds)
    base = min(10.0, 0.5 * (2 ** max(0, retry_number - 1)))
    jitter = 0.85 + random_fn() * 0.30
    return base * jitter


def should_retry_error(
    err: Exception,
    *,
    idempotent: bool,
    retry_create_task_on_ambiguous_error: bool,
) -> bool:
    if not isinstance(err, SolvemoorError):
        return False
    if idempotent:
        return err.retryable or isinstance(err, NetworkError)
    if err.safe_to_retry_create_task:
        return True
    if retry_create_task_on_ambiguous_error:
        return err.retryable or isinstance(err, (NetworkError, TimeoutError))
    return False


def collect_task_secrets(api_key: str, payload: dict[str, Any]) -> list[str]:
    secrets = [api_key]
    rqdata = payload.get("rqdata")
    if isinstance(rqdata, str) and rqdata:
        secrets.append(rqdata)
    proxy = payload.get("proxy")
    if isinstance(proxy, str) and proxy:
        secrets.append(proxy)
    elif isinstance(proxy, dict):
        password = proxy.get("password")
        if isinstance(password, str) and password:
            secrets.append(password)
    return secrets


def to_decimal(value: Any, *, default: Optional[Decimal] = None) -> Decimal:
    """Converts a JSON-parsed int/Decimal/str value to an exact Decimal (never binary float)."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return Decimal(value)
    if isinstance(value, str):
        try:
            return Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid decimal value: {value!r}") from exc
    if default is not None:
        return default
    raise ValueError(f"Expected decimal-compatible value, got {type(value).__name__}")


def decode_json_response(
    response: httpx.Response,
    path: str,
    extra_secrets: Iterable[Optional[str]],
) -> tuple[dict[str, Any], str]:
    """Parses JSON with parse_float=Decimal and raises typed SolvemoorError on non-2xx responses."""
    header_request_id = (response.headers.get("x-request-id") or "").strip()
    retry_after = parse_retry_after_seconds(response.headers.get("retry-after"))

    raw_text = response.text
    try:
        parsed: Any = json.loads(raw_text, parse_float=Decimal) if raw_text else {}
    except ValueError as exc:
        if not response.is_success:
            raise create_api_error(
                map_status_to_fallback_code(response.status_code),
                error_description=(
                    f"HTTP {response.status_code} response from {path} was not valid JSON."
                ),
                http_status=response.status_code,
                request_id=header_request_id or None,
                retry_after_seconds=retry_after,
            ) from exc
        raise create_api_error(
            "ERROR_INTERNAL",
            error_description=f"Server returned invalid JSON from {path}.",
            http_status=response.status_code,
            request_id=header_request_id or None,
        ) from exc

    if not response.is_success:
        err_dict = parsed if isinstance(parsed, dict) else {}
        body_req_id = err_dict.get("requestId")
        request_id = (
            body_req_id.strip()
            if isinstance(body_req_id, str) and body_req_id.strip()
            else (header_request_id or None)
        )
        raw_code = err_dict.get("errorCode")
        error_code = (
            raw_code.strip()
            if isinstance(raw_code, str) and raw_code.strip()
            else map_status_to_fallback_code(response.status_code)
        )
        raw_desc = err_dict.get("errorDescription")
        error_desc = (
            redact_secrets(raw_desc.strip(), extra_secrets)
            if isinstance(raw_desc, str) and raw_desc.strip()
            else None
        )
        raise create_api_error(
            error_code,
            error_description=error_desc,
            http_status=response.status_code,
            request_id=request_id,
            retry_after_seconds=retry_after,
        )

    if not isinstance(parsed, dict):
        raise create_api_error(
            "ERROR_INTERNAL",
            error_description=f"Expected JSON object from {path}.",
            http_status=response.status_code,
            request_id=header_request_id or None,
        )

    return parsed, header_request_id


def parse_create_task_response(data: dict[str, Any], request_id: str) -> CreateTaskResult:
    task_id = data.get("taskId")
    if data.get("errorId") != 0 or not isinstance(task_id, str) or not task_id:
        raise create_api_error(
            "ERROR_INTERNAL",
            error_description="Unexpected /createTask response payload from server.",
            http_status=200,
            request_id=request_id or None,
        )
    return CreateTaskResult(task_id=task_id, request_id=request_id)


def parse_task_result_response(
    data: dict[str, Any],
    fallback_task_id: str,
    request_id: str,
) -> TaskResult:
    raw_task_id = data.get("taskId")
    resolved_task_id = (
        raw_task_id if isinstance(raw_task_id, str) and raw_task_id else fallback_task_id
    )
    status = data.get("status")

    if status == "processing":
        return TaskResult(
            error_id=0,
            task_id=resolved_task_id,
            status="processing",
            request_id=request_id,
        )

    if status == "ready":
        sol_raw = data.get("solution")
        if not isinstance(sol_raw, dict) or not isinstance(sol_raw.get("token"), str):
            raise create_api_error(
                "ERROR_INTERNAL",
                error_description="Ready task result is missing solution.token.",
                http_status=200,
                request_id=request_id or None,
                task_id=resolved_task_id,
            )
        user_agent = sol_raw.get("userAgent")
        solution = TaskSolution(
            token=sol_raw["token"],
            user_agent=user_agent if isinstance(user_agent, str) else None,
        )
        cost = to_decimal(data.get("cost"), default=Decimal("0"))
        create_time = data.get("createTime") if isinstance(data.get("createTime"), int) else None
        end_time = data.get("endTime") if isinstance(data.get("endTime"), int) else None
        return TaskResult(
            error_id=0,
            task_id=resolved_task_id,
            status="ready",
            request_id=request_id,
            solution=solution,
            cost=cost,
            create_time=create_time,
            end_time=end_time,
        )

    if status == "failed":
        raw_code = data.get("errorCode")
        error_code = (
            raw_code.strip()
            if isinstance(raw_code, str) and raw_code.strip()
            else "ERROR_WORKER_FAILURE"
        )
        raw_desc = data.get("errorDescription")
        error_desc = (
            redact_secrets(raw_desc.strip())
            if isinstance(raw_desc, str) and raw_desc.strip()
            else (
                lookup_error_description(error_code)
                or f"Task failed with error code {error_code}."
            )
        )
        return TaskResult(
            error_id=1,
            task_id=resolved_task_id,
            status="failed",
            request_id=request_id,
            cost=Decimal("0"),
            error_code=error_code,
            error_description=error_desc,
        )

    raise create_api_error(
        str(data.get("errorCode") or "ERROR_INTERNAL"),
        error_description=str(
            data.get("errorDescription") or "Unexpected /getTaskResult response payload."
        ),
        http_status=200,
        request_id=request_id or None,
        task_id=resolved_task_id,
    )


def parse_balance_response(data: dict[str, Any], request_id: str) -> BalanceResult:
    if data.get("errorId") != 0 or "balance" not in data:
        raise create_api_error(
            "ERROR_INTERNAL",
            error_description="Unexpected /getBalance response payload from server.",
            http_status=200,
            request_id=request_id or None,
        )
    balance = to_decimal(data["balance"])
    prices: dict[TaskType, Decimal] = {}
    raw_prices = data.get("prices")
    if isinstance(raw_prices, dict):
        for key, val in raw_prices.items():
            if isinstance(key, str) and is_task_type(key) and val is not None:
                prices[cast(TaskType, key)] = to_decimal(val)
    return BalanceResult(balance=balance, prices=prices, request_id=request_id)


def parse_public_prices_response(data: dict[str, Any], request_id: str) -> PublicPrices:
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        raise create_api_error(
            "ERROR_INTERNAL",
            error_description="Unexpected /api/public/prices response payload from server.",
            http_status=200,
            request_id=request_id or None,
        )
    items: list[PublicPriceItem] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        raw_price = raw.get("price_usd")
        price_dec = None if raw_price is None else to_decimal(raw_price)
        items.append(
            PublicPriceItem(
                type=cast(TaskType, str(raw["type"])),
                price_usd=price_dec,
                proxy_required=bool(raw.get("proxy_required", False)),
                invisible=bool(raw.get("invisible", False)),
                enterprise=bool(raw.get("enterprise", False)),
                enabled=bool(raw.get("enabled", False)),
            )
        )
    updated_at = data.get("updated_at")
    return PublicPrices(
        items=items,
        updated_at=updated_at if isinstance(updated_at, str) else None,
        request_id=request_id,
    )


def parse_public_stats_response(data: dict[str, Any], request_id: str) -> PublicStats:
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        raise create_api_error(
            "ERROR_INTERNAL",
            error_description="Unexpected /api/public/stats response payload from server.",
            http_status=200,
            request_id=request_id or None,
        )
    items: list[PublicStatsItem] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        items.append(
            PublicStatsItem(
                type=cast(TaskType, str(raw["type"])),
                samples=int(raw.get("samples", 0)),
                success_rate=(
                    None if raw.get("success_rate") is None else to_decimal(raw["success_rate"])
                ),
                p50_ms=None if raw.get("p50_ms") is None else to_decimal(raw["p50_ms"]),
                p95_ms=None if raw.get("p95_ms") is None else to_decimal(raw["p95_ms"]),
            )
        )
    return PublicStats(window="24h", items=items, request_id=request_id)


def map_status_to_fallback_code(status: int) -> str:
    return {
        400: "ERROR_INVALID_FIELD",
        401: "ERROR_KEY_DOES_NOT_EXIST",
        402: "ERROR_ZERO_BALANCE",
        403: "ERROR_BLOCKED",
        404: "ERROR_NOT_FOUND",
        405: "ERROR_METHOD_NOT_ALLOWED",
        410: "ERROR_TASK_EXPIRED",
        413: "ERROR_PAYLOAD_TOO_LARGE",
        415: "ERROR_UNSUPPORTED_MEDIA_TYPE",
        429: "ERROR_RATE_LIMITED",
        503: "ERROR_SERVICE_OVERLOADED",
        504: "ERROR_GATEWAY_TIMEOUT",
    }.get(status, "ERROR_INTERNAL")
