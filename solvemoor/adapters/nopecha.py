from __future__ import annotations

from typing import Any, Optional, Union

from ..async_client import AsyncSolvemoorClient
from ..client import SolvemoorClient
from ..errors import ValidationError
from ..models import ProxyConfig, ProxyInput, TaskSpec
from .common import (
    build_popular_captcha_task,
    normalize_proxy_protocol,
    parse_compat_proxy_string,
    resolve_async_client,
    resolve_sync_client,
)

_SUPPORTED_NOPECHA_TYPES = frozenset({"hcaptcha", "hcaptcha_enterprise", "popularcaptcha"})


def _convert_nopecha_proxy(proxy: Any) -> Optional[ProxyInput]:
    if proxy is None:
        return None
    if isinstance(proxy, ProxyConfig):
        return proxy
    if isinstance(proxy, str):
        return parse_compat_proxy_string(proxy)
    if isinstance(proxy, dict):
        scheme = proxy.get("scheme") or proxy.get("type")
        raw_port = proxy.get("port")
        if isinstance(raw_port, int) and not isinstance(raw_port, bool):
            port = raw_port
        elif isinstance(raw_port, str) and raw_port.strip().isdigit():
            port = int(raw_port.strip())
        else:
            raise ValidationError(
                "ERROR_INVALID_PROXY",
                "Proxy port must be an integer between 1 and 65535. Field: proxy.",
                field="proxy",
            )
        return ProxyConfig(
            host=str(proxy.get("host", "")),
            port=port,
            username=proxy.get("username") or None,
            password=proxy.get("password") or None,
            type=normalize_proxy_protocol(scheme),
        )
    raise ValidationError(
        "ERROR_INVALID_PROXY",
        "The proxy is missing or invalid. Field: proxy.",
        field="proxy",
    )


def _build_nopecha_task(
    *,
    sitekey: str,
    url: str,
    type: str = "hcaptcha",
    data: Optional[dict[str, Any]] = None,
    rqdata: Optional[str] = None,
    proxy: Any = None,
    useragent: Optional[str] = None,
    user_agent: Optional[str] = None,
    invisible: bool = False,
    enterprise: bool = False,
) -> TaskSpec:
    norm_type = (type or "hcaptcha").strip().lower()
    if norm_type not in _SUPPORTED_NOPECHA_TYPES:
        raise ValidationError(
            "ERROR_TASK_TYPE_NOT_SUPPORTED",
            (
                f"Unsupported NopeCHA task type '{type}'. "
                "Only hcaptcha / PopularCaptcha tasks are supported."
            ),
            field="type",
        )
    use_enterprise = bool(enterprise) or norm_type == "hcaptcha_enterprise"
    resolved_rqdata = (
        str(data["rqdata"])
        if isinstance(data, dict) and data.get("rqdata")
        else rqdata
    )
    return build_popular_captcha_task(
        website_url=url,
        website_key=sitekey,
        invisible=invisible,
        enterprise=use_enterprise,
        proxy=_convert_nopecha_proxy(proxy),
        rqdata=resolved_rqdata,
        user_agent=useragent or user_agent,
    )


class NopeCHAAdapter:
    """Synchronous drop-in migration adapter for NopeCHA callers."""

    def __init__(
        self,
        client_or_api_key: Union[SolvemoorClient, str],
        **client_kwargs: Any,
    ) -> None:
        self.client, self._owns_client = resolve_sync_client(client_or_api_key, **client_kwargs)

    def __enter__(self) -> NopeCHAAdapter:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def solve_token(
        self,
        *,
        sitekey: str,
        url: str,
        type: str = "hcaptcha",
        data: Optional[dict[str, Any]] = None,
        rqdata: Optional[str] = None,
        proxy: Any = None,
        useragent: Optional[str] = None,
        user_agent: Optional[str] = None,
        invisible: bool = False,
        enterprise: bool = False,
        timeout: Optional[float] = None,
    ) -> str:
        task = _build_nopecha_task(
            sitekey=sitekey,
            url=url,
            type=type,
            data=data,
            rqdata=rqdata,
            proxy=proxy,
            useragent=useragent,
            user_agent=user_agent,
            invisible=invisible,
            enterprise=enterprise,
        )
        solved = self.client.solve(task, timeout=timeout)
        return solved.solution.token


class AsyncNopeCHAAdapter:
    """Asynchronous drop-in migration adapter for NopeCHA callers."""

    def __init__(
        self,
        client_or_api_key: Union[AsyncSolvemoorClient, str],
        **client_kwargs: Any,
    ) -> None:
        self.client, self._owns_client = resolve_async_client(client_or_api_key, **client_kwargs)

    async def __aenter__(self) -> AsyncNopeCHAAdapter:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    async def solve_token(
        self,
        *,
        sitekey: str,
        url: str,
        type: str = "hcaptcha",
        data: Optional[dict[str, Any]] = None,
        rqdata: Optional[str] = None,
        proxy: Any = None,
        useragent: Optional[str] = None,
        user_agent: Optional[str] = None,
        invisible: bool = False,
        enterprise: bool = False,
        timeout: Optional[float] = None,
    ) -> str:
        task = _build_nopecha_task(
            sitekey=sitekey,
            url=url,
            type=type,
            data=data,
            rqdata=rqdata,
            proxy=proxy,
            useragent=useragent,
            user_agent=user_agent,
            invisible=invisible,
            enterprise=enterprise,
        )
        solved = await self.client.solve(task, timeout=timeout)
        return solved.solution.token


NopeCHACompat = NopeCHAAdapter
AsyncNopeCHACompat = AsyncNopeCHAAdapter
