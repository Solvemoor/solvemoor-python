from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional, Union

from ..async_client import AsyncSolvemoorClient
from ..client import SolvemoorClient
from ..errors import ValidationError
from ..models import TaskSpec
from .common import (
    build_popular_captcha_task,
    build_proxy_config_from_fields,
    parse_compat_proxy_string,
    resolve_async_client,
    resolve_sync_client,
)


def _map_anticaptcha_task(params: dict[str, Any]) -> TaskSpec:
    task_type = str(params.get("type", "")).strip()
    website_url = str(params.get("websiteURL", ""))
    website_key = str(params.get("websiteKey", ""))
    is_invisible = bool(params.get("isInvisible", False))
    user_agent = params.get("userAgent")

    enterprise_payload = params.get("enterprisePayload")
    rqdata: Optional[str] = None
    if isinstance(enterprise_payload, dict) and enterprise_payload.get("rqdata"):
        rqdata = str(enterprise_payload["rqdata"])
    elif params.get("rqdata"):
        rqdata = str(params["rqdata"])

    if "proxy" in params and params["proxy"] is not None:
        raw_proxy = params["proxy"]
        proxy = (
            parse_compat_proxy_string(raw_proxy, default_protocol=params.get("proxyType"))
            if isinstance(raw_proxy, str)
            else raw_proxy
        )
    else:
        proxy = build_proxy_config_from_fields(
            proxy_type=params.get("proxyType"),
            proxy_address=params.get("proxyAddress"),
            proxy_port=params.get("proxyPort"),
            proxy_login=params.get("proxyLogin"),
            proxy_password=params.get("proxyPassword"),
        )

    if task_type in ("HCaptchaTaskProxyless", "HCaptchaTaskProxyLess"):
        return build_popular_captcha_task(
            website_url=website_url,
            website_key=website_key,
            invisible=is_invisible,
            enterprise=False,
            rqdata=rqdata,
            user_agent=user_agent,
        )
    if task_type == "HCaptchaTask":
        if proxy is None:
            raise ValidationError(
                "ERROR_INVALID_PROXY",
                "HCaptchaTask requires proxy fields. Field: proxy.",
                field="proxy",
            )
        return build_popular_captcha_task(
            website_url=website_url,
            website_key=website_key,
            invisible=is_invisible,
            enterprise=bool(params.get("enterprise", False)),
            proxy=proxy,
            rqdata=rqdata,
            user_agent=user_agent,
        )
    if task_type == "HCaptchaEnterpriseTask":
        return build_popular_captcha_task(
            website_url=website_url,
            website_key=website_key,
            invisible=is_invisible,
            enterprise=True,
            proxy=proxy,
            rqdata=rqdata,
            user_agent=user_agent,
        )

    raise ValidationError(
        "ERROR_TASK_TYPE_NOT_SUPPORTED",
        (
            f"Unsupported Anti-Captcha task type '{task_type}'. "
            "Supported types: HCaptchaTaskProxyless, HCaptchaTask, HCaptchaEnterpriseTask."
        ),
        field="type",
    )


class AntiCaptchaAdapter:
    """Synchronous drop-in migration adapter for `anticaptchaofficial` callers."""

    def __init__(
        self,
        client_or_api_key: Union[SolvemoorClient, str],
        **client_kwargs: Any,
    ) -> None:
        self.client, self._owns_client = resolve_sync_client(client_or_api_key, **client_kwargs)
        self._website_url: str = ""
        self._website_key: str = ""
        self._user_agent: Optional[str] = None
        self._is_invisible: bool = False
        self._enterprise: bool = False
        self._rqdata: Optional[str] = None
        self._proxy_type: Optional[str] = None
        self._proxy_address: Optional[str] = None
        self._proxy_port: Optional[Union[int, str]] = None
        self._proxy_login: Optional[str] = None
        self._proxy_password: Optional[str] = None

    def __enter__(self) -> AntiCaptchaAdapter:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    # Fluent builder setters matching anticaptchaofficial's Python API
    def set_website_url(self, url: str) -> None:
        self._website_url = url

    def set_website_key(self, key: str) -> None:
        self._website_key = key

    def set_user_agent(self, user_agent: str) -> None:
        self._user_agent = user_agent

    def set_is_invisible(self, value: bool) -> None:
        self._is_invisible = bool(value)

    def set_enterprise_payload(self, payload: dict[str, Any]) -> None:
        if isinstance(payload, dict) and payload.get("rqdata"):
            self._rqdata = str(payload["rqdata"])
            self._enterprise = True

    def set_proxy_type(self, proxy_type: str) -> None:
        self._proxy_type = proxy_type

    def set_proxy_address(self, address: str) -> None:
        self._proxy_address = address

    def set_proxy_port(self, port: Union[int, str]) -> None:
        self._proxy_port = port

    def set_proxy_login(self, login: str) -> None:
        self._proxy_login = login

    def set_proxy_password(self, password: str) -> None:
        self._proxy_password = password

    def solve_and_return_solution(self, *, timeout: Optional[float] = None) -> str:
        proxy = build_proxy_config_from_fields(
            proxy_type=self._proxy_type,
            proxy_address=self._proxy_address,
            proxy_port=self._proxy_port,
            proxy_login=self._proxy_login,
            proxy_password=self._proxy_password,
        )
        task = build_popular_captcha_task(
            website_url=self._website_url,
            website_key=self._website_key,
            invisible=self._is_invisible,
            enterprise=self._enterprise,
            proxy=proxy,
            rqdata=self._rqdata,
            user_agent=self._user_agent,
        )
        return self.client.solve(task, timeout=timeout).solution.token

    def solve_task(
        self,
        params: dict[str, Any],
        *,
        timeout: Optional[float] = None,
    ) -> dict[str, Any]:
        task = _map_anticaptcha_task(params)
        solved = self.client.solve(task, timeout=timeout)
        result: dict[str, Any] = {
            "taskId": solved.task_id,
            "status": "ready",
            "solution": {
                "gRecaptchaResponse": solved.solution.token,
                "token": solved.solution.token,
            },
            "cost": solved.cost,
        }
        if solved.solution.user_agent is not None:
            result["solution"]["userAgent"] = solved.solution.user_agent
        return result

    def get_balance(self) -> Decimal:
        return self.client.get_balance().balance


class AsyncAntiCaptchaAdapter:
    """Asynchronous drop-in migration adapter for Anti-Captcha callers."""

    def __init__(
        self,
        client_or_api_key: Union[AsyncSolvemoorClient, str],
        **client_kwargs: Any,
    ) -> None:
        self.client, self._owns_client = resolve_async_client(client_or_api_key, **client_kwargs)

    async def __aenter__(self) -> AsyncAntiCaptchaAdapter:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    async def solve_task(
        self,
        params: dict[str, Any],
        *,
        timeout: Optional[float] = None,
    ) -> dict[str, Any]:
        task = _map_anticaptcha_task(params)
        solved = await self.client.solve(task, timeout=timeout)
        result: dict[str, Any] = {
            "taskId": solved.task_id,
            "status": "ready",
            "solution": {
                "gRecaptchaResponse": solved.solution.token,
                "token": solved.solution.token,
            },
            "cost": solved.cost,
        }
        if solved.solution.user_agent is not None:
            result["solution"]["userAgent"] = solved.solution.user_agent
        return result

    async def get_balance(self) -> Decimal:
        return (await self.client.get_balance()).balance


AntiCaptchaCompat = AntiCaptchaAdapter
AsyncAntiCaptchaCompat = AsyncAntiCaptchaAdapter
