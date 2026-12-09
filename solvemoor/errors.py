from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Literal, Optional

from .redact import redact_secrets

ErrorCategory = Literal[
    "auth",
    "balance",
    "validation",
    "task_not_found",
    "task_expired",
    "solve",
    "rate_limit",
    "service_unavailable",
    "server",
]


@dataclass(frozen=True)
class ClientErrorCatalogEntry:
    code: str
    http_status: int
    description: str
    category: ErrorCategory
    retryable: bool
    safe_to_retry_create_task: bool


CLIENT_ERROR_CODES: tuple[str, ...] = (
    "ERROR_KEY_DOES_NOT_EXIST",
    "ERROR_KEY_DISABLED",
    "ERROR_ACCOUNT_SUSPENDED",
    "ERROR_IP_NOT_ALLOWED",
    "ERROR_ZERO_BALANCE",
    "ERROR_INVALID_JSON",
    "ERROR_UNSUPPORTED_MEDIA_TYPE",
    "ERROR_PAYLOAD_TOO_LARGE",
    "ERROR_METHOD_NOT_ALLOWED",
    "ERROR_NOT_FOUND",
    "ERROR_MISSING_FIELD",
    "ERROR_INVALID_FIELD",
    "ERROR_TASK_TYPE_NOT_SUPPORTED",
    "ERROR_INVALID_WEBSITE_URL",
    "ERROR_INVALID_WEBSITE_KEY",
    "ERROR_INVALID_PROXY",
    "ERROR_NO_SUCH_TASK",
    "ERROR_TASK_EXPIRED",
    "ERROR_CAPTCHA_UNSOLVABLE",
    "ERROR_TASK_TIMEOUT",
    "ERROR_PROXY_CONNECTION_FAILED",
    "ERROR_PROXY_BANNED",
    "ERROR_SITE_UNREACHABLE",
    "ERROR_WORKER_FAILURE",
    "ERROR_RATE_LIMITED",
    "ERROR_TOO_MANY_CONCURRENT_TASKS",
    "ERROR_NO_SLOT_AVAILABLE",
    "ERROR_SERVICE_OVERLOADED",
    "ERROR_MAINTENANCE",
    "ERROR_BLOCKED",
    "ERROR_INTERNAL",
    "ERROR_GATEWAY_TIMEOUT",
)

CLIENT_ERROR_CATALOG: dict[str, ClientErrorCatalogEntry] = {
    "ERROR_KEY_DOES_NOT_EXIST": ClientErrorCatalogEntry(
        code="ERROR_KEY_DOES_NOT_EXIST",
        http_status=401,
        description="The clientKey is missing or invalid.",
        category="auth",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_KEY_DISABLED": ClientErrorCatalogEntry(
        code="ERROR_KEY_DISABLED",
        http_status=403,
        description="The API key is disabled.",
        category="auth",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_ACCOUNT_SUSPENDED": ClientErrorCatalogEntry(
        code="ERROR_ACCOUNT_SUSPENDED",
        http_status=403,
        description="The account is suspended. Contact @moori_vii on Telegram.",
        category="auth",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_IP_NOT_ALLOWED": ClientErrorCatalogEntry(
        code="ERROR_IP_NOT_ALLOWED",
        http_status=403,
        description="The request IP is not in the key whitelist.",
        category="auth",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_ZERO_BALANCE": ClientErrorCatalogEntry(
        code="ERROR_ZERO_BALANCE",
        http_status=402,
        description="The available balance is not enough to hold the task price.",
        category="balance",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_INVALID_JSON": ClientErrorCatalogEntry(
        code="ERROR_INVALID_JSON",
        http_status=400,
        description="The request body is not valid JSON.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_UNSUPPORTED_MEDIA_TYPE": ClientErrorCatalogEntry(
        code="ERROR_UNSUPPORTED_MEDIA_TYPE",
        http_status=415,
        description="The Content-Type must be application/json.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_PAYLOAD_TOO_LARGE": ClientErrorCatalogEntry(
        code="ERROR_PAYLOAD_TOO_LARGE",
        http_status=413,
        description="The request body is too large.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_METHOD_NOT_ALLOWED": ClientErrorCatalogEntry(
        code="ERROR_METHOD_NOT_ALLOWED",
        http_status=405,
        description="The HTTP method is not allowed for this endpoint.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_NOT_FOUND": ClientErrorCatalogEntry(
        code="ERROR_NOT_FOUND",
        http_status=404,
        description="The endpoint does not exist.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_MISSING_FIELD": ClientErrorCatalogEntry(
        code="ERROR_MISSING_FIELD",
        http_status=400,
        description="A required field is missing.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_INVALID_FIELD": ClientErrorCatalogEntry(
        code="ERROR_INVALID_FIELD",
        http_status=400,
        description="A field has an invalid type or format.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_TASK_TYPE_NOT_SUPPORTED": ClientErrorCatalogEntry(
        code="ERROR_TASK_TYPE_NOT_SUPPORTED",
        http_status=400,
        description="The task type is not supported.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_INVALID_WEBSITE_URL": ClientErrorCatalogEntry(
        code="ERROR_INVALID_WEBSITE_URL",
        http_status=400,
        description="websiteURL is not a valid URL.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_INVALID_WEBSITE_KEY": ClientErrorCatalogEntry(
        code="ERROR_INVALID_WEBSITE_KEY",
        http_status=400,
        description="websiteKey has an invalid format.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_INVALID_PROXY": ClientErrorCatalogEntry(
        code="ERROR_INVALID_PROXY",
        http_status=400,
        description="The proxy is missing or invalid.",
        category="validation",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_NO_SUCH_TASK": ClientErrorCatalogEntry(
        code="ERROR_NO_SUCH_TASK",
        http_status=404,
        description="The task does not exist or does not belong to this key.",
        category="task_not_found",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_TASK_EXPIRED": ClientErrorCatalogEntry(
        code="ERROR_TASK_EXPIRED",
        http_status=410,
        description="The task result is no longer retained.",
        category="task_expired",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_CAPTCHA_UNSOLVABLE": ClientErrorCatalogEntry(
        code="ERROR_CAPTCHA_UNSOLVABLE",
        http_status=200,
        description="The captcha could not be solved after the maximum attempts.",
        category="solve",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_TASK_TIMEOUT": ClientErrorCatalogEntry(
        code="ERROR_TASK_TIMEOUT",
        http_status=200,
        description="The task exceeded its processing time.",
        category="solve",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_PROXY_CONNECTION_FAILED": ClientErrorCatalogEntry(
        code="ERROR_PROXY_CONNECTION_FAILED",
        http_status=200,
        description="The customer proxy could not be reached.",
        category="solve",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_PROXY_BANNED": ClientErrorCatalogEntry(
        code="ERROR_PROXY_BANNED",
        http_status=200,
        description="The target site blocked the customer proxy.",
        category="solve",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_SITE_UNREACHABLE": ClientErrorCatalogEntry(
        code="ERROR_SITE_UNREACHABLE",
        http_status=200,
        description="websiteURL could not be reached.",
        category="solve",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_WORKER_FAILURE": ClientErrorCatalogEntry(
        code="ERROR_WORKER_FAILURE",
        http_status=200,
        description="The worker failed internally after retries.",
        category="solve",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_RATE_LIMITED": ClientErrorCatalogEntry(
        code="ERROR_RATE_LIMITED",
        http_status=429,
        description="The key exceeded its rate limit. Check Retry-After.",
        category="rate_limit",
        retryable=True,
        safe_to_retry_create_task=True,
    ),
    "ERROR_TOO_MANY_CONCURRENT_TASKS": ClientErrorCatalogEntry(
        code="ERROR_TOO_MANY_CONCURRENT_TASKS",
        http_status=429,
        description="The key exceeded its concurrent task limit.",
        category="rate_limit",
        retryable=True,
        safe_to_retry_create_task=True,
    ),
    "ERROR_NO_SLOT_AVAILABLE": ClientErrorCatalogEntry(
        code="ERROR_NO_SLOT_AVAILABLE",
        http_status=503,
        description="No matching worker or queue capacity is available. Check Retry-After.",
        category="service_unavailable",
        retryable=True,
        safe_to_retry_create_task=True,
    ),
    "ERROR_SERVICE_OVERLOADED": ClientErrorCatalogEntry(
        code="ERROR_SERVICE_OVERLOADED",
        http_status=503,
        description="The service is temporarily overloaded.",
        category="service_unavailable",
        retryable=True,
        safe_to_retry_create_task=True,
    ),
    "ERROR_MAINTENANCE": ClientErrorCatalogEntry(
        code="ERROR_MAINTENANCE",
        http_status=503,
        description="The service is in maintenance mode.",
        category="service_unavailable",
        retryable=True,
        safe_to_retry_create_task=True,
    ),
    "ERROR_BLOCKED": ClientErrorCatalogEntry(
        code="ERROR_BLOCKED",
        http_status=403,
        description="The request was blocked by the service abuse policy.",
        category="auth",
        retryable=False,
        safe_to_retry_create_task=False,
    ),
    "ERROR_INTERNAL": ClientErrorCatalogEntry(
        code="ERROR_INTERNAL",
        http_status=500,
        description="An unexpected server error occurred.",
        category="server",
        retryable=True,
        safe_to_retry_create_task=False,
    ),
    "ERROR_GATEWAY_TIMEOUT": ClientErrorCatalogEntry(
        code="ERROR_GATEWAY_TIMEOUT",
        http_status=504,
        description="The gateway timed out waiting for an internal service.",
        category="server",
        retryable=True,
        safe_to_retry_create_task=False,
    ),
}

_FIELD_PATTERN = re.compile(r"\bField:\s*([A-Za-z0-9_.-]+)\.")


def extract_field_from_description(description: Optional[str]) -> Optional[str]:
    """Extracts the offending field name from gateway descriptions like '... Field: rqdata.'."""
    if not description:
        return None
    match = _FIELD_PATTERN.search(description)
    return match.group(1) if match else None


def lookup_error_description(code: str) -> Optional[str]:
    entry = CLIENT_ERROR_CATALOG.get(code)
    return entry.description if entry is not None else None


def parse_retry_after_seconds(
    header_value: Optional[str],
    *,
    now: Optional[datetime] = None,
) -> Optional[int]:
    """Parses HTTP Retry-After (integer seconds or HTTP-date) into non-negative seconds."""
    if not header_value:
        return None
    trimmed = header_value.strip()
    if not trimmed:
        return None

    if trimmed.isdigit():
        return int(trimmed)

    try:
        target = parsedate_to_datetime(trimmed)
    except (TypeError, ValueError):
        return None
    if target is None:
        return None
    if target.tzinfo is None:
        target = target.replace(tzinfo=timezone.utc)
    ref = now if now is not None else datetime.now(timezone.utc)
    delta = (target - ref).total_seconds()
    return max(0, int(math.ceil(delta)))


class SolvemoorError(Exception):
    """Base exception for all Solvemoor SDK errors. Never exposes secrets."""

    def __init__(
        self,
        error_code: str,
        error_description: str,
        *,
        http_status: Optional[int] = None,
        request_id: Optional[str] = None,
        retry_after_seconds: Optional[int] = None,
        field: Optional[str] = None,
        task_id: Optional[str] = None,
        retryable: bool = False,
        safe_to_retry_create_task: bool = False,
    ) -> None:
        safe_desc = redact_secrets(error_description)
        req_suffix = f" [requestId={request_id}]" if request_id else ""
        message = f"{error_code}: {safe_desc}{req_suffix}"
        super().__init__(message)

        self.error_code = error_code
        self.error_description = safe_desc
        self.http_status = http_status
        self.request_id = request_id
        self.retry_after_seconds = retry_after_seconds
        self.field = field or extract_field_from_description(safe_desc)
        self.task_id = task_id
        self.retryable = retryable
        self.safe_to_retry_create_task = safe_to_retry_create_task

    @property
    def code(self) -> str:
        return self.error_code

    @property
    def retry_after(self) -> Optional[int]:
        return self.retry_after_seconds

    @property
    def retry_after_ms(self) -> Optional[int]:
        return self.retry_after_seconds * 1000 if self.retry_after_seconds is not None else None

    @property
    def is_retryable(self) -> bool:
        return self.retryable


class AuthError(SolvemoorError):
    pass


AuthenticationError = AuthError


class BalanceError(SolvemoorError):
    pass


InsufficientBalanceError = BalanceError


class ValidationError(SolvemoorError):
    pass


class TaskNotFoundError(SolvemoorError):
    pass


class TaskExpiredError(SolvemoorError):
    pass


class SolveError(SolvemoorError):
    pass


TaskFailedError = SolveError


class RateLimitError(SolvemoorError):
    pass


class ServiceUnavailableError(SolvemoorError):
    pass


class ServerError(SolvemoorError):
    pass


class TimeoutError(SolvemoorError):  # noqa: A001
    pass


SolvemoorTimeoutError = TimeoutError


class NetworkError(SolvemoorError):
    pass


_CATEGORY_CLASS_MAP: dict[ErrorCategory, type[SolvemoorError]] = {
    "auth": AuthError,
    "balance": BalanceError,
    "validation": ValidationError,
    "task_not_found": TaskNotFoundError,
    "task_expired": TaskExpiredError,
    "solve": SolveError,
    "rate_limit": RateLimitError,
    "service_unavailable": ServiceUnavailableError,
    "server": ServerError,
}


def create_api_error(
    error_code: str,
    *,
    error_description: Optional[str] = None,
    http_status: Optional[int] = None,
    request_id: Optional[str] = None,
    retry_after_seconds: Optional[int] = None,
    task_id: Optional[str] = None,
    field: Optional[str] = None,
) -> SolvemoorError:
    """Instantiates the most specific SolvemoorError subclass for a Client API error."""
    catalog_entry = CLIENT_ERROR_CATALOG.get(error_code)

    resolved_desc = (
        error_description.strip()
        if error_description and error_description.strip()
        else (
            catalog_entry.description
            if catalog_entry is not None
            else f"API request failed with error code {error_code}."
        )
    )
    resolved_status = (
        http_status
        if http_status is not None
        else (catalog_entry.http_status if catalog_entry is not None else None)
    )
    retryable = (
        catalog_entry.retryable
        if catalog_entry is not None
        else (
            resolved_status == 429 or (resolved_status is not None and resolved_status >= 500)
        )
    )
    safe_retry_create = (
        catalog_entry.safe_to_retry_create_task if catalog_entry is not None else False
    )

    if catalog_entry is not None:
        exc_cls = _CATEGORY_CLASS_MAP[catalog_entry.category]
    elif resolved_status in (401, 403):
        exc_cls = AuthError
    elif resolved_status == 402:
        exc_cls = BalanceError
    elif resolved_status == 429:
        exc_cls = RateLimitError
        retryable = True
    elif resolved_status == 503:
        exc_cls = ServiceUnavailableError
        retryable = True
    elif resolved_status is not None and resolved_status >= 500:
        exc_cls = ServerError
        retryable = True
        safe_retry_create = False
    elif resolved_status is not None and 400 <= resolved_status < 500:
        exc_cls = ValidationError
    else:
        exc_cls = SolvemoorError

    return exc_cls(
        error_code,
        resolved_desc,
        http_status=resolved_status,
        request_id=request_id,
        retry_after_seconds=retry_after_seconds,
        field=field,
        task_id=task_id,
        retryable=retryable,
        safe_to_retry_create_task=safe_retry_create,
    )
