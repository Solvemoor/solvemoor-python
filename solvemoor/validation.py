from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

from .errors import ValidationError
from .models import TASK_TYPES, ProxyConfig, TaskInput

MAX_WEBSITE_URL_LENGTH = 2048
MAX_WEBSITE_KEY_LENGTH = 64
MAX_USER_AGENT_LENGTH = 512
MAX_CLIENT_BODY_BYTES = 262_144  # 256 KiB

_TASK_TYPE_SET = frozenset(TASK_TYPES)
_PROXY_REQUIRED_SET = frozenset(
    {
        "PopularCaptchaToken",
        "PopularCaptchaInvisibleToken",
        "PopularCaptchaEnterpriseToken",
        "PopularCaptchaEnterpriseInvisibleToken",
    }
)
_VALID_PROXY_SCHEMES = frozenset({"http", "https", "socks5"})
_UUID_PATTERN = re.compile(
    r"^(?:urn:uuid:)?\{?[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}\}?$",
    re.IGNORECASE,
)


def is_task_type(value: str) -> bool:
    return value in _TASK_TYPE_SET


def is_proxy_required_task_type(task_type: str) -> bool:
    return task_type in _PROXY_REQUIRED_SET


def normalize_task_payload(task: TaskInput) -> dict[str, Any]:
    """Converts a TaskSpec dataclass or raw dict into a validated Client API task payload."""
    if hasattr(task, "to_payload") and callable(task.to_payload):
        payload = task.to_payload()
    elif isinstance(task, dict):
        payload = dict(task)
        if isinstance(payload.get("proxy"), ProxyConfig):
            payload["proxy"] = payload["proxy"].to_payload()
    else:
        raise ValidationError(
            "ERROR_MISSING_FIELD",
            "A required field is missing. Field: task.",
            field="task",
        )

    validate_task_payload(payload)
    return payload


def validate_task_payload(payload: dict[str, Any]) -> None:
    """Validates a task dict client-side, matching gateway/internal/tasks/resolver.go."""
    raw_type = payload.get("type")
    task_type = raw_type.strip() if isinstance(raw_type, str) else ""
    if not task_type:
        raise ValidationError(
            "ERROR_MISSING_FIELD",
            "A required field is missing. Field: type.",
            field="type",
        )
    if not is_task_type(task_type):
        raise ValidationError(
            "ERROR_TASK_TYPE_NOT_SUPPORTED",
            "The task type is not supported. Field: type.",
            field="type",
        )

    raw_url = payload.get("websiteURL")
    website_url = raw_url.strip() if isinstance(raw_url, str) else ""
    if not website_url:
        raise ValidationError(
            "ERROR_MISSING_FIELD",
            "A required field is missing. Field: websiteURL.",
            field="websiteURL",
        )
    validate_website_url(website_url)

    raw_key = payload.get("websiteKey")
    website_key = raw_key.strip() if isinstance(raw_key, str) else ""
    if not website_key:
        raise ValidationError(
            "ERROR_MISSING_FIELD",
            "A required field is missing. Field: websiteKey.",
            field="websiteKey",
        )
    if len(website_key) > MAX_WEBSITE_KEY_LENGTH or not _UUID_PATTERN.match(website_key):
        raise ValidationError(
            "ERROR_INVALID_WEBSITE_KEY",
            "websiteKey has an invalid format. Field: websiteKey.",
            field="websiteKey",
        )

    user_agent = payload.get("userAgent")
    if user_agent is not None:
        if not isinstance(user_agent, str):
            raise ValidationError(
                "ERROR_INVALID_FIELD",
                "A field has an invalid type or format. Field: userAgent.",
                field="userAgent",
            )
        if len(user_agent.strip()) > MAX_USER_AGENT_LENGTH:
            raise ValidationError(
                "ERROR_INVALID_FIELD",
                f"userAgent must be at most {MAX_USER_AGENT_LENGTH} characters. Field: userAgent.",
                field="userAgent",
            )

    rqdata = payload.get("rqdata")
    if rqdata is not None and not isinstance(rqdata, str):
        raise ValidationError(
            "ERROR_INVALID_FIELD",
            "A field has an invalid type or format. Field: rqdata.",
            field="rqdata",
        )

    if is_proxy_required_task_type(task_type):
        validate_proxy_input(payload.get("proxy"))


def validate_website_url(raw: str) -> None:
    if len(raw) > MAX_WEBSITE_URL_LENGTH or any(ch in raw for ch in ("\r", "\n", "\t")):
        raise ValidationError(
            "ERROR_INVALID_WEBSITE_URL",
            "websiteURL is not a valid URL. Field: websiteURL.",
            field="websiteURL",
        )
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValidationError(
            "ERROR_INVALID_WEBSITE_URL",
            "websiteURL must be an absolute http:// or https:// URL. Field: websiteURL.",
            field="websiteURL",
        )


def validate_proxy_input(proxy: Any) -> None:
    if proxy is None:
        raise ValidationError(
            "ERROR_INVALID_PROXY",
            "The proxy is missing or invalid. Field: proxy.",
            field="proxy",
        )
    if isinstance(proxy, str):
        _validate_proxy_url(proxy)
        return
    if isinstance(proxy, ProxyConfig):
        _validate_proxy_object(proxy.to_payload())
        return
    if isinstance(proxy, dict):
        _validate_proxy_object(proxy)
        return
    raise ValidationError(
        "ERROR_INVALID_PROXY",
        "The proxy is missing or invalid. Field: proxy.",
        field="proxy",
    )


def _validate_proxy_url(raw: str) -> None:
    trimmed = raw.strip()
    if not trimmed or any(ch.isspace() for ch in trimmed):
        raise ValidationError(
            "ERROR_INVALID_PROXY",
            "The proxy is missing or invalid. Field: proxy.",
            field="proxy",
        )
    parsed = urlparse(trimmed)
    if parsed.scheme.lower() not in _VALID_PROXY_SCHEMES or not parsed.hostname:
        raise ValidationError(
            "ERROR_INVALID_PROXY",
            "Proxy URL must use http://, https://, or socks5:// with a valid host. Field: proxy.",
            field="proxy",
        )


def _validate_proxy_object(obj: dict[str, Any]) -> None:
    raw_host = obj.get("host")
    host = raw_host.strip() if isinstance(raw_host, str) else ""
    if not host or any(ch in host for ch in (" ", "\t", "\r", "\n", "/")) or "://" in host:
        raise ValidationError(
            "ERROR_INVALID_PROXY",
            "Proxy host is missing or invalid. Field: proxy.",
            field="proxy",
        )

    stripped_host = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    if not stripped_host:
        raise ValidationError(
            "ERROR_INVALID_PROXY",
            "Proxy host is missing or invalid. Field: proxy.",
            field="proxy",
        )
    try:
        ipaddress.ip_address(stripped_host)
    except ValueError:
        if any(ch in stripped_host for ch in ("[", "]", "@", "?", "#")):
            raise ValidationError(
                "ERROR_INVALID_PROXY",
                "Proxy host is missing or invalid. Field: proxy.",
                field="proxy",
            ) from None

    raw_port = obj.get("port")
    if isinstance(raw_port, bool):
        port = -1
    elif isinstance(raw_port, int):
        port = raw_port
    elif isinstance(raw_port, str) and raw_port.strip().isdigit():
        port = int(raw_port.strip())
    else:
        port = -1

    if port < 1 or port > 65535:
        raise ValidationError(
            "ERROR_INVALID_PROXY",
            "Proxy port must be an integer between 1 and 65535. Field: proxy.",
            field="proxy",
        )

    raw_scheme = obj.get("type")
    scheme = (
        "http"
        if raw_scheme is None or str(raw_scheme).strip() == ""
        else str(raw_scheme).strip().lower()
    )
    if scheme not in _VALID_PROXY_SCHEMES:
        raise ValidationError(
            "ERROR_INVALID_PROXY",
            "Proxy type must be http, https, or socks5. Field: proxy.",
            field="proxy",
        )

    username = obj.get("username")
    password = obj.get("password")
    clean_user = username.strip() if isinstance(username, str) else ""
    clean_pass = password if isinstance(password, str) else ""
    if not clean_user and clean_pass:
        raise ValidationError(
            "ERROR_INVALID_PROXY",
            "Proxy password requires a username. Field: proxy.",
            field="proxy",
        )


def validate_base_url(base_url: str, *, allow_insecure_http: bool = False) -> str:
    parsed = urlparse(base_url)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or not parsed.netloc:
        raise ValidationError(
            "ERROR_INVALID_FIELD",
            "base_url must be a valid http:// or https:// URL. Field: base_url.",
            field="base_url",
        )
    hostname = (parsed.hostname or "").lower()
    if (
        scheme == "http"
        and not allow_insecure_http
        and hostname not in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValidationError(
            "ERROR_INVALID_FIELD",
            (
                "Refusing to send API credentials over insecure http:// to a non-local host. "
                "Use https:// or set allow_insecure_http=True explicitly. Field: base_url."
            ),
            field="base_url",
        )
    return base_url.rstrip("/")
