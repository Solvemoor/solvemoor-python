from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, Optional, Union

from .redact import redact_proxy

TaskType = Literal[
    "PopularCaptchaToken",
    "PopularCaptchaTokenProxyLess",
    "PopularCaptchaInvisibleToken",
    "PopularCaptchaInvisibleTokenProxyLess",
    "PopularCaptchaEnterpriseToken",
    "PopularCaptchaEnterpriseInvisibleToken",
]

TASK_TYPES: tuple[TaskType, ...] = (
    "PopularCaptchaToken",
    "PopularCaptchaTokenProxyLess",
    "PopularCaptchaInvisibleToken",
    "PopularCaptchaInvisibleTokenProxyLess",
    "PopularCaptchaEnterpriseToken",
    "PopularCaptchaEnterpriseInvisibleToken",
)

ProxyProtocol = Literal["http", "https", "socks5"]


@dataclass(frozen=True)
class ProxyConfig:
    """Structured proxy configuration accepted by Solvemoor proxy-required task types."""

    host: str
    port: Union[int, str]
    username: Optional[str] = None
    password: Optional[str] = None
    type: ProxyProtocol = "http"

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "host": self.host,
            "port": self.port,
            "type": self.type,
        }
        if self.username is not None:
            payload["username"] = self.username
        if self.password is not None:
            payload["password"] = self.password
        return payload

    def __repr__(self) -> str:
        auth = "[REDACTED]@" if (self.username or self.password) else ""
        return f"ProxyConfig({self.type}://{auth}{self.host}:{self.port})"


ProxyInput = Union[str, ProxyConfig, dict[str, Any]]


def _serialize_proxy(proxy: ProxyInput) -> Union[str, dict[str, Any]]:
    if isinstance(proxy, ProxyConfig):
        return proxy.to_payload()
    return proxy


@dataclass(frozen=True)
class PopularCaptchaTokenTask:
    website_url: str
    website_key: str
    proxy: ProxyInput
    user_agent: Optional[str] = None
    rqdata: Optional[str] = None
    type: Literal["PopularCaptchaToken"] = "PopularCaptchaToken"

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "websiteURL": self.website_url,
            "websiteKey": self.website_key,
            "proxy": _serialize_proxy(self.proxy),
        }
        if self.user_agent is not None:
            payload["userAgent"] = self.user_agent
        if self.rqdata is not None:
            payload["rqdata"] = self.rqdata
        return payload

    def __repr__(self) -> str:
        rq = "'[REDACTED]'" if self.rqdata else "None"
        return (
            f"PopularCaptchaTokenTask(website_url={self.website_url!r}, "
            f"website_key={self.website_key!r}, proxy={redact_proxy(self.proxy)!r}, "
            f"rqdata={rq})"
        )


@dataclass(frozen=True)
class PopularCaptchaTokenProxyLessTask:
    website_url: str
    website_key: str
    user_agent: Optional[str] = None
    rqdata: Optional[str] = None
    type: Literal["PopularCaptchaTokenProxyLess"] = "PopularCaptchaTokenProxyLess"

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "websiteURL": self.website_url,
            "websiteKey": self.website_key,
        }
        if self.user_agent is not None:
            payload["userAgent"] = self.user_agent
        if self.rqdata is not None:
            payload["rqdata"] = self.rqdata
        return payload

    def __repr__(self) -> str:
        rq = "'[REDACTED]'" if self.rqdata else "None"
        return (
            f"PopularCaptchaTokenProxyLessTask(website_url={self.website_url!r}, "
            f"website_key={self.website_key!r}, rqdata={rq})"
        )


@dataclass(frozen=True)
class PopularCaptchaInvisibleTokenTask:
    website_url: str
    website_key: str
    proxy: ProxyInput
    user_agent: Optional[str] = None
    rqdata: Optional[str] = None
    type: Literal["PopularCaptchaInvisibleToken"] = "PopularCaptchaInvisibleToken"

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "websiteURL": self.website_url,
            "websiteKey": self.website_key,
            "proxy": _serialize_proxy(self.proxy),
        }
        if self.user_agent is not None:
            payload["userAgent"] = self.user_agent
        if self.rqdata is not None:
            payload["rqdata"] = self.rqdata
        return payload

    def __repr__(self) -> str:
        rq = "'[REDACTED]'" if self.rqdata else "None"
        return (
            f"PopularCaptchaInvisibleTokenTask(website_url={self.website_url!r}, "
            f"website_key={self.website_key!r}, proxy={redact_proxy(self.proxy)!r}, "
            f"rqdata={rq})"
        )


@dataclass(frozen=True)
class PopularCaptchaInvisibleTokenProxyLessTask:
    website_url: str
    website_key: str
    user_agent: Optional[str] = None
    rqdata: Optional[str] = None
    type: Literal["PopularCaptchaInvisibleTokenProxyLess"] = (
        "PopularCaptchaInvisibleTokenProxyLess"
    )

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "websiteURL": self.website_url,
            "websiteKey": self.website_key,
        }
        if self.user_agent is not None:
            payload["userAgent"] = self.user_agent
        if self.rqdata is not None:
            payload["rqdata"] = self.rqdata
        return payload

    def __repr__(self) -> str:
        rq = "'[REDACTED]'" if self.rqdata else "None"
        return (
            f"PopularCaptchaInvisibleTokenProxyLessTask(website_url={self.website_url!r}, "
            f"website_key={self.website_key!r}, rqdata={rq})"
        )


@dataclass(frozen=True)
class PopularCaptchaEnterpriseTokenTask:
    """Standard keys must provide non-empty rqdata (D-007); partner keys may omit it."""

    website_url: str
    website_key: str
    proxy: ProxyInput
    rqdata: Optional[str] = None
    user_agent: Optional[str] = None
    type: Literal["PopularCaptchaEnterpriseToken"] = "PopularCaptchaEnterpriseToken"

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "websiteURL": self.website_url,
            "websiteKey": self.website_key,
            "proxy": _serialize_proxy(self.proxy),
        }
        if self.user_agent is not None:
            payload["userAgent"] = self.user_agent
        if self.rqdata is not None:
            payload["rqdata"] = self.rqdata
        return payload

    def __repr__(self) -> str:
        rq = "'[REDACTED]'" if self.rqdata else "None"
        return (
            f"PopularCaptchaEnterpriseTokenTask(website_url={self.website_url!r}, "
            f"website_key={self.website_key!r}, proxy={redact_proxy(self.proxy)!r}, "
            f"rqdata={rq})"
        )


@dataclass(frozen=True)
class PopularCaptchaEnterpriseInvisibleTokenTask:
    """Standard keys must provide non-empty rqdata (D-007); partner keys may omit it."""

    website_url: str
    website_key: str
    proxy: ProxyInput
    rqdata: Optional[str] = None
    user_agent: Optional[str] = None
    type: Literal["PopularCaptchaEnterpriseInvisibleToken"] = (
        "PopularCaptchaEnterpriseInvisibleToken"
    )

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "websiteURL": self.website_url,
            "websiteKey": self.website_key,
            "proxy": _serialize_proxy(self.proxy),
        }
        if self.user_agent is not None:
            payload["userAgent"] = self.user_agent
        if self.rqdata is not None:
            payload["rqdata"] = self.rqdata
        return payload

    def __repr__(self) -> str:
        rq = "'[REDACTED]'" if self.rqdata else "None"
        return (
            f"PopularCaptchaEnterpriseInvisibleTokenTask(website_url={self.website_url!r}, "
            f"website_key={self.website_key!r}, proxy={redact_proxy(self.proxy)!r}, "
            f"rqdata={rq})"
        )


TaskSpec = Union[
    PopularCaptchaTokenTask,
    PopularCaptchaTokenProxyLessTask,
    PopularCaptchaInvisibleTokenTask,
    PopularCaptchaInvisibleTokenProxyLessTask,
    PopularCaptchaEnterpriseTokenTask,
    PopularCaptchaEnterpriseInvisibleTokenTask,
]

TaskInput = Union[TaskSpec, dict[str, Any]]


@dataclass(frozen=True)
class CreateTaskResult:
    task_id: str
    request_id: str
    error_id: Literal[0] = 0


@dataclass(frozen=True)
class TaskSolution:
    """Solved captcha token payload. `__repr__` always redacts `token`."""

    token: str
    user_agent: Optional[str] = None

    def __repr__(self) -> str:
        return f"TaskSolution(token='[REDACTED]', user_agent={self.user_agent!r})"


@dataclass(frozen=True)
class TaskResult:
    error_id: int
    task_id: str
    status: Literal["processing", "ready", "failed"]
    request_id: str
    solution: Optional[TaskSolution] = None
    cost: Optional[Decimal] = None
    error_code: Optional[str] = None
    error_description: Optional[str] = None
    create_time: Optional[int] = None
    end_time: Optional[int] = None


@dataclass(frozen=True)
class SolvedTask:
    task_id: str
    solution: TaskSolution
    cost: Decimal
    elapsed_ms: int
    request_id: str


@dataclass(frozen=True)
class BalanceResult:
    balance: Decimal
    prices: dict[TaskType, Decimal]
    request_id: str
    error_id: Literal[0] = 0


@dataclass(frozen=True)
class PublicPriceItem:
    type: TaskType
    price_usd: Optional[Decimal]
    proxy_required: bool
    invisible: bool
    enterprise: bool
    enabled: bool


@dataclass(frozen=True)
class PublicPrices:
    items: list[PublicPriceItem]
    updated_at: Optional[str]
    request_id: str


@dataclass(frozen=True)
class PublicStatsItem:
    type: TaskType
    samples: int
    success_rate: Optional[Decimal]
    p50_ms: Optional[Decimal]
    p95_ms: Optional[Decimal]


@dataclass(frozen=True)
class PublicStats:
    window: Literal["24h"]
    items: list[PublicStatsItem]
    request_id: str


@dataclass(frozen=True)
class PollTickInfo:
    task_id: str
    attempt: int
    elapsed_ms: int
