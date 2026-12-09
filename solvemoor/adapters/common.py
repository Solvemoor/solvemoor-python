from __future__ import annotations

import re
from typing import Any, Optional, Union, cast

from ..async_client import AsyncSolvemoorClient
from ..client import SolvemoorClient
from ..errors import ValidationError
from ..models import (
    PopularCaptchaEnterpriseInvisibleTokenTask,
    PopularCaptchaEnterpriseTokenTask,
    PopularCaptchaInvisibleTokenProxyLessTask,
    PopularCaptchaInvisibleTokenTask,
    PopularCaptchaTokenProxyLessTask,
    PopularCaptchaTokenTask,
    ProxyConfig,
    ProxyInput,
    ProxyProtocol,
    TaskSpec,
)

_SCHEME_PREFIX_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")


def resolve_sync_client(
    client_or_api_key: Union[SolvemoorClient, str],
    **client_kwargs: Any,
) -> tuple[SolvemoorClient, bool]:
    if isinstance(client_or_api_key, SolvemoorClient):
        return client_or_api_key, False
    return SolvemoorClient(api_key=client_or_api_key, **client_kwargs), True


def resolve_async_client(
    client_or_api_key: Union[AsyncSolvemoorClient, str],
    **client_kwargs: Any,
) -> tuple[AsyncSolvemoorClient, bool]:
    if isinstance(client_or_api_key, AsyncSolvemoorClient):
        return client_or_api_key, False
    return AsyncSolvemoorClient(api_key=client_or_api_key, **client_kwargs), True


def normalize_proxy_protocol(raw: Optional[str]) -> ProxyProtocol:
    lower = (raw or "http").strip().lower()
    if lower in ("http", "https", "socks5"):
        return cast(ProxyProtocol, lower)
    raise ValidationError(
        "ERROR_INVALID_PROXY",
        "Proxy protocol must be http, https, or socks5. Field: proxy.",
        field="proxy",
    )


def build_popular_captcha_task(
    *,
    website_url: str,
    website_key: str,
    invisible: bool = False,
    enterprise: bool = False,
    proxy: Optional[ProxyInput] = None,
    rqdata: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> TaskSpec:
    clean_rqdata = rqdata if rqdata else None
    clean_ua = user_agent if user_agent else None

    if enterprise:
        if proxy is None:
            raise ValidationError(
                "ERROR_TASK_TYPE_NOT_SUPPORTED",
                (
                    "Solvemoor Enterprise task types require a proxy "
                    "(proxyless enterprise task types are not supported)."
                ),
                field="proxy",
            )
        if invisible:
            return PopularCaptchaEnterpriseInvisibleTokenTask(
                website_url=website_url,
                website_key=website_key,
                proxy=proxy,
                rqdata=clean_rqdata,
                user_agent=clean_ua,
            )
        return PopularCaptchaEnterpriseTokenTask(
            website_url=website_url,
            website_key=website_key,
            proxy=proxy,
            rqdata=clean_rqdata,
            user_agent=clean_ua,
        )

    if proxy is not None:
        if invisible:
            return PopularCaptchaInvisibleTokenTask(
                website_url=website_url,
                website_key=website_key,
                proxy=proxy,
                rqdata=clean_rqdata,
                user_agent=clean_ua,
            )
        return PopularCaptchaTokenTask(
            website_url=website_url,
            website_key=website_key,
            proxy=proxy,
            rqdata=clean_rqdata,
            user_agent=clean_ua,
        )

    if invisible:
        return PopularCaptchaInvisibleTokenProxyLessTask(
            website_url=website_url,
            website_key=website_key,
            rqdata=clean_rqdata,
            user_agent=clean_ua,
        )
    return PopularCaptchaTokenProxyLessTask(
        website_url=website_url,
        website_key=website_key,
        rqdata=clean_rqdata,
        user_agent=clean_ua,
    )


def build_proxy_config_from_fields(
    *,
    proxy_type: Optional[str] = None,
    proxy_address: Optional[str] = None,
    proxy_port: Optional[Union[int, str]] = None,
    proxy_login: Optional[str] = None,
    proxy_password: Optional[str] = None,
) -> Optional[ProxyConfig]:
    host = proxy_address.strip() if isinstance(proxy_address, str) else ""
    if not host:
        return None

    if isinstance(proxy_port, int) and not isinstance(proxy_port, bool):
        port = proxy_port
    elif isinstance(proxy_port, str) and proxy_port.strip().isdigit():
        port = int(proxy_port.strip())
    else:
        raise ValidationError(
            "ERROR_INVALID_PROXY",
            "Proxy port must be an integer between 1 and 65535. Field: proxy.",
            field="proxy",
        )

    return ProxyConfig(
        host=host,
        port=port,
        username=proxy_login or None,
        password=proxy_password or None,
        type=normalize_proxy_protocol(proxy_type),
    )


def parse_compat_proxy_string(
    raw: str,
    *,
    default_protocol: Optional[str] = None,
) -> ProxyInput:
    """Parses common third-party proxy string formats into a Solvemoor ProxyInput."""
    trimmed = raw.strip()
    if not trimmed:
        raise ValidationError(
            "ERROR_INVALID_PROXY",
            "The proxy is missing or invalid. Field: proxy.",
            field="proxy",
        )

    if _SCHEME_PREFIX_RE.match(trimmed):
        return trimmed

    if "@" in trimmed:
        scheme = normalize_proxy_protocol(default_protocol)
        return f"{scheme}://{trimmed}"

    parts = trimmed.split(":")
    if len(parts) == 2 and parts[1].isdigit():
        return ProxyConfig(
            host=parts[0],
            port=int(parts[1]),
            type=normalize_proxy_protocol(default_protocol),
        )
    if len(parts) == 3 and parts[0].lower() in ("http", "https", "socks5"):
        if not parts[2].isdigit():
            raise ValidationError(
                "ERROR_INVALID_PROXY",
                "The proxy is missing or invalid. Field: proxy.",
                field="proxy",
            )
        return ProxyConfig(
            host=parts[1],
            port=int(parts[2]),
            type=normalize_proxy_protocol(parts[0]),
        )
    if len(parts) == 4 and parts[1].isdigit():
        return ProxyConfig(
            host=parts[0],
            port=int(parts[1]),
            username=parts[2],
            password=parts[3],
            type=normalize_proxy_protocol(default_protocol),
        )
    if len(parts) >= 5 and parts[0].lower() in ("http", "https", "socks5"):
        if not parts[2].isdigit():
            raise ValidationError(
                "ERROR_INVALID_PROXY",
                "The proxy is missing or invalid. Field: proxy.",
                field="proxy",
            )
        return ProxyConfig(
            host=parts[1],
            port=int(parts[2]),
            username=parts[3],
            password=":".join(parts[4:]),
            type=normalize_proxy_protocol(parts[0]),
        )

    scheme = normalize_proxy_protocol(default_protocol)
    return f"{scheme}://{trimmed}"
