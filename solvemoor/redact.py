from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, Optional

_API_KEY_PATTERN = re.compile(r"\bsm_(?:live|worker|test)_[A-Za-z0-9_-]{4,}\b")
_URL_CREDENTIALS_PATTERN = re.compile(
    r"((?:https?|socks5)://)([^/\s@:]+):([^/\s@]+)@",
    re.IGNORECASE,
)


def redact_secrets(
    text: str,
    extra_secrets: Optional[Iterable[Optional[str]]] = None,
) -> str:
    """Scrubs Solvemoor API keys, proxy credentials, and explicit secrets from text."""
    result = _API_KEY_PATTERN.sub("[REDACTED_API_KEY]", text)
    result = _URL_CREDENTIALS_PATTERN.sub(r"\1[REDACTED]@", result)
    if extra_secrets is not None:
        for secret in extra_secrets:
            if secret:
                result = result.replace(secret, "[REDACTED]")
    return result


def mask_api_key(api_key: Optional[str]) -> str:
    """Returns a non-sensitive placeholder for API keys."""
    if not api_key:
        return "[UNSET]"
    return "[REDACTED]"


def redact_proxy(proxy: Any) -> str:
    """Returns a log-safe string representation of a proxy without credentials."""
    if isinstance(proxy, str):
        return _URL_CREDENTIALS_PATTERN.sub(r"\1[REDACTED]@", proxy)
    if hasattr(proxy, "host") and hasattr(proxy, "port"):
        scheme = str(getattr(proxy, "type", "http") or "http").lower()
        has_auth = bool(getattr(proxy, "username", None) or getattr(proxy, "password", None))
        auth = "[REDACTED]@" if has_auth else ""
        return f"{scheme}://{auth}{proxy.host}:{proxy.port}"
    if isinstance(proxy, dict):
        scheme = str(proxy.get("type", "http") or "http").lower()
        has_auth = bool(proxy.get("username") or proxy.get("password"))
        auth = "[REDACTED]@" if has_auth else ""
        return f"{scheme}://{auth}{proxy.get('host', '')}:{proxy.get('port', '')}"
    return "[REDACTED_PROXY]"
