from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from typing import Any

import httpx
import pytest

from solvemoor import AsyncSolvemoorClient, SolvemoorClient, ValidationError
from solvemoor.compat import (
    AntiCaptchaCompat,
    AsyncAntiCaptchaCompat,
    AsyncCapSolverCompat,
    AsyncNopeCHACompat,
    AsyncTwoCaptchaCompat,
    CapSolverCompat,
    NopeCHACompat,
    TwoCaptchaCompat,
)

SITEKEY = "11111111-2222-4333-8444-555555555555"
URL_TARGET = "https://example.com/challenge"
API_KEY = "sm_live_0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"


def _make_recording_transport() -> tuple[httpx.MockTransport, list[dict[str, Any]]]:
    submitted: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/createTask":
            body = json.loads(request.content.decode("utf-8"))
            submitted.append(body["task"])
            return httpx.Response(
                200,
                json={"errorId": 0, "taskId": "task-compat-1"},
                headers={"X-Request-Id": "req-c1"},
            )
        if request.url.path == "/getTaskResult":
            return httpx.Response(
                200,
                content=(
                    b'{"errorId":0,"taskId":"task-compat-1","status":"ready",'
                    b'"solution":{"token":"P1_compat_tok","userAgent":"Mozilla/5.0"},"cost":0.0007}'
                ),
                headers={"Content-Type": "application/json", "X-Request-Id": "req-c2"},
            )
        if request.url.path == "/getBalance":
            return httpx.Response(
                200,
                content=b'{"errorId":0,"balance":12.34567890,"prices":{}}',
                headers={"Content-Type": "application/json", "X-Request-Id": "req-c3"},
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler), submitted


def test_sync_migration_adapters() -> None:
    transport, submitted = _make_recording_transport()
    with SolvemoorClient(
        api_key=API_KEY,
        initial_delay=0.0,
        poll_interval=0.005,
        transport=transport,
    ) as client:
        # 1. NopeCHA
        nopecha = NopeCHACompat(client)
        tok = nopecha.solve_token(
            type="hcaptcha_enterprise",
            sitekey=SITEKEY,
            url=URL_TARGET,
            invisible=True,
            data={"rqdata": "rq-nc"},
            useragent="NC-UA",
            proxy={
                "scheme": "socks5",
                "host": "203.0.113.10",
                "port": 1080,
                "username": "u",
                "password": "p",
            },
        )
        assert tok == "P1_compat_tok"
        assert submitted[-1]["type"] == "PopularCaptchaEnterpriseInvisibleToken"
        assert submitted[-1]["rqdata"] == "rq-nc"
        assert submitted[-1]["proxy"]["type"] == "socks5"

        with pytest.raises(ValidationError) as v_nc:
            nopecha.solve_token(type="recaptcha2", sitekey=SITEKEY, url=URL_TARGET)
        assert v_nc.value.error_code == "ERROR_TASK_TYPE_NOT_SUPPORTED"

        # 2. 2Captcha
        tc = TwoCaptchaCompat(client)
        res_tc = tc.hcaptcha(
            sitekey=SITEKEY,
            url=URL_TARGET,
            invisible=1,
            enterprise=1,
            data="rq-2c",
            proxy={"type": "HTTPS", "uri": "user:pass@203.0.113.20:8080"},
        )
        assert res_tc["code"] == "P1_compat_tok"
        assert res_tc["captchaId"] == "task-compat-1"
        assert res_tc["cost"] == Decimal("0.0007")
        assert submitted[-1]["type"] == "PopularCaptchaEnterpriseInvisibleToken"
        assert submitted[-1]["proxy"] == "https://user:pass@203.0.113.20:8080"
        assert tc.balance() == Decimal("12.34567890")

        # 3. CapSolver
        cs = CapSolverCompat(client)
        res_cs = cs.solve(
            {
                "type": "HCaptchaTask",
                "websiteURL": URL_TARGET,
                "websiteKey": SITEKEY,
                "proxy": "http:203.0.113.30:8080:usr:pwd",
            }
        )
        assert res_cs["gRecaptchaResponse"] == "P1_compat_tok"
        assert res_cs["token"] == "P1_compat_tok"
        assert submitted[-1]["type"] == "PopularCaptchaToken"
        assert submitted[-1]["proxy"] == {
            "host": "203.0.113.30",
            "port": 8080,
            "type": "http",
            "username": "usr",
            "password": "pwd",
        }

        with pytest.raises(ValidationError) as v_cs:
            cs.solve(
                {
                    "type": "AntiTurnstileTaskProxyLess",
                    "websiteURL": URL_TARGET,
                    "websiteKey": SITEKEY,
                }
            )
        assert v_cs.value.error_code == "ERROR_TASK_TYPE_NOT_SUPPORTED"

        # 4. Anti-Captcha (fluent + solve_task)
        ac = AntiCaptchaCompat(client)
        ac.set_website_url(URL_TARGET)
        ac.set_website_key(SITEKEY)
        ac.set_is_invisible(True)
        ac.set_proxy_type("http")
        ac.set_proxy_address("203.0.113.40")
        ac.set_proxy_port(8080)
        ac.set_proxy_login("login")
        ac.set_proxy_password("secret")
        ac.set_enterprise_payload({"rqdata": "rq-ac"})
        assert ac.solve_and_return_solution() == "P1_compat_tok"
        assert submitted[-1]["type"] == "PopularCaptchaEnterpriseInvisibleToken"
        assert submitted[-1]["rqdata"] == "rq-ac"

        res_ac = ac.solve_task(
            {
                "type": "HCaptchaTaskProxyless",
                "websiteURL": URL_TARGET,
                "websiteKey": SITEKEY,
            }
        )
        assert res_ac["solution"]["gRecaptchaResponse"] == "P1_compat_tok"
        assert submitted[-1]["type"] == "PopularCaptchaTokenProxyLess"
        assert ac.get_balance() == Decimal("12.34567890")

        with pytest.raises(ValidationError) as v_ac:
            ac.solve_task(
                {
                    "type": "ImageToTextTask",
                    "websiteURL": URL_TARGET,
                    "websiteKey": SITEKEY,
                }
            )
        assert v_ac.value.error_code == "ERROR_TASK_TYPE_NOT_SUPPORTED"


def test_async_migration_adapters() -> None:
    transport, submitted = _make_recording_transport()

    async def run() -> None:
        async with AsyncSolvemoorClient(
            api_key=API_KEY,
            initial_delay=0.0,
            poll_interval=0.005,
            transport=transport,
        ) as client:
            assert (
                await AsyncNopeCHACompat(client).solve_token(
                    type="hcaptcha", sitekey=SITEKEY, url=URL_TARGET
                )
                == "P1_compat_tok"
            )
            assert (
                (
                    await AsyncTwoCaptchaCompat(client).hcaptcha(
                        sitekey=SITEKEY, url=URL_TARGET
                    )
                )["code"]
                == "P1_compat_tok"
            )
            assert (
                (
                    await AsyncCapSolverCompat(client).solve(
                        {
                            "type": "HCaptchaTaskProxyLess",
                            "websiteURL": URL_TARGET,
                            "websiteKey": SITEKEY,
                        }
                    )
                )["gRecaptchaResponse"]
                == "P1_compat_tok"
            )
            assert (
                (
                    await AsyncAntiCaptchaCompat(client).solve_task(
                        {
                            "type": "HCaptchaTaskProxyless",
                            "websiteURL": URL_TARGET,
                            "websiteKey": SITEKEY,
                        }
                    )
                )["solution"]["token"]
                == "P1_compat_tok"
            )

    asyncio.run(run())
    assert len(submitted) == 4
    assert all(t["type"] == "PopularCaptchaTokenProxyLess" for t in submitted)
