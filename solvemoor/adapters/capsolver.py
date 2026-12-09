from __future__ import annotations

from typing import Any, Optional, Union

from ..async_client import AsyncSolvemoorClient
from ..client import SolvemoorClient
from ..errors import ValidationError
from ..models import BalanceResult, ProxyInput, TaskInput
from ..validation import is_task_type
from .common import (
    build_popular_captcha_task,
    build_proxy_config_from_fields,
    parse_compat_proxy_string,
    resolve_async_client,
    resolve_sync_client,
)


def map_capsolver_task(params: dict[str, Any]) -> TaskInput:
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

    proxy: Optional[ProxyInput]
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

    if is_task_type(task_type):
        native: dict[str, Any] = {
            "type": task_type,
            "websiteURL": website_url,
            "websiteKey": website_key,
        }
        if proxy is not None:
            native["proxy"] = proxy
        if user_agent:
            native["userAgent"] = user_agent
        if rqdata:
            native["rqdata"] = rqdata
        return native

    if task_type == "HCaptchaTask":
        if proxy is None:
            raise ValidationError(
                "ERROR_INVALID_PROXY",
                "HCaptchaTask requires a proxy. Field: proxy.",
                field="proxy",
            )
        return build_popular_captcha_task(
            website_url=website_url,
            website_key=website_key,
            invisible=is_invisible,
            enterprise=False,
            proxy=proxy,
            rqdata=rqdata,
            user_agent=user_agent,
        )

    if task_type in ("HCaptchaTaskProxyLess", "HCaptchaTaskProxyless"):
        return build_popular_captcha_task(
            website_url=website_url,
            website_key=website_key,
            invisible=is_invisible,
            enterprise=False,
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
            f"Unsupported CapSolver task type '{task_type}'. "
            "Supported types: HCaptchaTask, HCaptchaTaskProxyLess, HCaptchaEnterpriseTask."
        ),
        field="type",
    )


class CapSolverAdapter:
    """Synchronous drop-in migration adapter for CapSolver callers."""

    def __init__(
        self,
        client_or_api_key: Union[SolvemoorClient, str],
        **client_kwargs: Any,
    ) -> None:
        self.client, self._owns_client = resolve_sync_client(client_or_api_key, **client_kwargs)

    def __enter__(self) -> CapSolverAdapter:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def solve(
        self,
        params: dict[str, Any],
        *,
        timeout: Optional[float] = None,
    ) -> dict[str, Any]:
        task = map_capsolver_task(params)
        solved = self.client.solve(task, timeout=timeout)
        out: dict[str, Any] = {
            "taskId": solved.task_id,
            "gRecaptchaResponse": solved.solution.token,
            "token": solved.solution.token,
            "cost": solved.cost,
        }
        if solved.solution.user_agent is not None:
            out["userAgent"] = solved.solution.user_agent
        return out

    def get_balance(self) -> BalanceResult:
        return self.client.get_balance()


class AsyncCapSolverAdapter:
    """Asynchronous drop-in migration adapter for CapSolver callers."""

    def __init__(
        self,
        client_or_api_key: Union[AsyncSolvemoorClient, str],
        **client_kwargs: Any,
    ) -> None:
        self.client, self._owns_client = resolve_async_client(client_or_api_key, **client_kwargs)

    async def __aenter__(self) -> AsyncCapSolverAdapter:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    async def solve(
        self,
        params: dict[str, Any],
        *,
        timeout: Optional[float] = None,
    ) -> dict[str, Any]:
        task = map_capsolver_task(params)
        solved = await self.client.solve(task, timeout=timeout)
        out: dict[str, Any] = {
            "taskId": solved.task_id,
            "gRecaptchaResponse": solved.solution.token,
            "token": solved.solution.token,
            "cost": solved.cost,
        }
        if solved.solution.user_agent is not None:
            out["userAgent"] = solved.solution.user_agent
        return out

    async def get_balance(self) -> BalanceResult:
        return await self.client.get_balance()


CapSolverCompat = CapSolverAdapter
AsyncCapSolverCompat = AsyncCapSolverAdapter
