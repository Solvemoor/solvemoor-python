from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional, Union

from ..async_client import AsyncSolvemoorClient
from ..client import SolvemoorClient
from ..models import ProxyConfig, ProxyInput, TaskSpec
from .common import (
    build_popular_captcha_task,
    parse_compat_proxy_string,
    resolve_async_client,
    resolve_sync_client,
)


def _convert_twocaptcha_proxy(
    proxy: Any,
    proxytype: Optional[str] = None,
) -> Optional[ProxyInput]:
    if proxy is None:
        return None
    if isinstance(proxy, ProxyConfig):
        return proxy
    if isinstance(proxy, str):
        return parse_compat_proxy_string(proxy, default_protocol=proxytype)
    if isinstance(proxy, dict):
        # 2captcha-python passes {"type": "HTTPS", "uri": "user:pass@ip:port"}
        if "uri" in proxy:
            return parse_compat_proxy_string(
                str(proxy["uri"]),
                default_protocol=str(proxy.get("type") or proxytype or "http"),
            )
        return proxy
    return None


def _build_twocaptcha_task(
    *,
    sitekey: str,
    url: Optional[str] = None,
    pageurl: Optional[str] = None,
    invisible: Union[bool, int] = False,
    enterprise: Union[bool, int] = False,
    data: Optional[str] = None,
    proxy: Any = None,
    proxytype: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> TaskSpec:
    resolved_url = pageurl or url or ""
    return build_popular_captcha_task(
        website_url=resolved_url,
        website_key=sitekey,
        invisible=bool(invisible),
        enterprise=bool(enterprise),
        proxy=_convert_twocaptcha_proxy(proxy, proxytype),
        rqdata=data,
        user_agent=user_agent,
    )


class TwoCaptchaAdapter:
    """Synchronous drop-in migration adapter for 2Captcha (`2captcha-python`) callers."""

    def __init__(
        self,
        client_or_api_key: Union[SolvemoorClient, str],
        **client_kwargs: Any,
    ) -> None:
        self.client, self._owns_client = resolve_sync_client(client_or_api_key, **client_kwargs)

    def __enter__(self) -> TwoCaptchaAdapter:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def hcaptcha(
        self,
        sitekey: str,
        url: Optional[str] = None,
        *,
        pageurl: Optional[str] = None,
        invisible: Union[bool, int] = False,
        enterprise: Union[bool, int] = False,
        data: Optional[str] = None,
        proxy: Any = None,
        proxytype: Optional[str] = None,
        userAgent: Optional[str] = None,
        user_agent: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> dict[str, Any]:
        task = _build_twocaptcha_task(
            sitekey=sitekey,
            url=url,
            pageurl=pageurl,
            invisible=invisible,
            enterprise=enterprise,
            data=data,
            proxy=proxy,
            proxytype=proxytype,
            user_agent=userAgent or user_agent,
        )
        solved = self.client.solve(task, timeout=timeout)
        result: dict[str, Any] = {
            "captchaId": solved.task_id,
            "code": solved.solution.token,
            "cost": solved.cost,
        }
        if solved.solution.user_agent is not None:
            result["userAgent"] = solved.solution.user_agent
        return result

    def balance(self) -> Decimal:
        return self.client.get_balance().balance


class AsyncTwoCaptchaAdapter:
    """Asynchronous drop-in migration adapter for 2Captcha callers."""

    def __init__(
        self,
        client_or_api_key: Union[AsyncSolvemoorClient, str],
        **client_kwargs: Any,
    ) -> None:
        self.client, self._owns_client = resolve_async_client(client_or_api_key, **client_kwargs)

    async def __aenter__(self) -> AsyncTwoCaptchaAdapter:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    async def hcaptcha(
        self,
        sitekey: str,
        url: Optional[str] = None,
        *,
        pageurl: Optional[str] = None,
        invisible: Union[bool, int] = False,
        enterprise: Union[bool, int] = False,
        data: Optional[str] = None,
        proxy: Any = None,
        proxytype: Optional[str] = None,
        userAgent: Optional[str] = None,
        user_agent: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> dict[str, Any]:
        task = _build_twocaptcha_task(
            sitekey=sitekey,
            url=url,
            pageurl=pageurl,
            invisible=invisible,
            enterprise=enterprise,
            data=data,
            proxy=proxy,
            proxytype=proxytype,
            user_agent=userAgent or user_agent,
        )
        solved = await self.client.solve(task, timeout=timeout)
        result: dict[str, Any] = {
            "captchaId": solved.task_id,
            "code": solved.solution.token,
            "cost": solved.cost,
        }
        if solved.solution.user_agent is not None:
            result["userAgent"] = solved.solution.user_agent
        return result

    async def balance(self) -> Decimal:
        return (await self.client.get_balance()).balance


TwoCaptchaCompat = TwoCaptchaAdapter
AsyncTwoCaptchaCompat = AsyncTwoCaptchaAdapter
