# solvemoor

[![PyPI version](https://img.shields.io/pypi/v/solvemoor.svg)](https://pypi.org/project/solvemoor/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python >= 3.9](https://img.shields.io/badge/python-%3E%3D3.9-blue.svg)](https://www.python.org/)
[![Claim $0.10 Test Credit](https://solvemoor.com/api/public/badge/GH_PY_TRIAL.svg)](https://solvemoor.com/go/GH_PY_TRIAL)

Official Python SDK (sync & async) for the [Solvemoor](https://solvemoor.com) Client API (`https://api.solvemoor.com`).

- **Python >= 3.9**, fully typed (PEP 561 `py.typed`), powered by `httpx`.
- **Exact `decimal.Decimal` monetary precision** — every `balance`, `cost`, and `price` is parsed with `json.loads(..., parse_float=Decimal)` and never touches binary `float`.
- **Both Sync (`SolvemoorClient`) and Async (`AsyncSolvemoorClient`)** with context managers and clean `asyncio.CancelledError` propagation.
- **Anti-double-charge safety** — never auto-retries `/createTask` on ambiguous errors (network drop, timeout, 500, 502, 504), while automatically honoring `Retry-After` on guaranteed pre-hold `429`/`503` rejections.
- **Complete 32-code typed exception hierarchy** matching Solvemoor's Client API error catalog, `X-Request-Id`, and `Retry-After`.
- **Zero secret leakage** — `repr()` and error messages scrub `api_key`, proxy credentials, `rqdata`, and solved tokens.
- **1-line drop-in migration adapters** for NopeCHA, 2Captcha, CapSolver, and Anti-Captcha (sync & async).

## Installation

```bash
pip install solvemoor
```

## Quickstart (Sync)

```python
import os
from solvemoor import SolvemoorClient, PopularCaptchaTokenProxyLessTask

with SolvemoorClient(api_key=os.environ["SOLVEMOOR_API_KEY"]) as client:
    bal = client.get_balance()
    print("Balance (exact Decimal USD):", bal.balance)

    solved = client.solve(
        PopularCaptchaTokenProxyLessTask(
            website_url="https://example.com/login",
            website_key="00000000-0000-4000-8000-000000000000",
        ),
        timeout=120.0,
    )
    print("Task ID:", solved.task_id, "Cost:", solved.cost)
    # Use solved.solution.token in your request (do not log solved tokens)
```

## Quickstart (Async)

```python
import asyncio
from solvemoor import AsyncSolvemoorClient, PopularCaptchaEnterpriseTokenTask, ProxyConfig


async def main() -> None:
    # Reads SOLVEMOOR_API_KEY from environment when api_key is omitted
    async with AsyncSolvemoorClient() as client:
        solved = await client.solve(
            PopularCaptchaEnterpriseTokenTask(
                website_url="https://example.com/checkout",
                website_key="00000000-0000-4000-8000-000000000000",
                proxy=ProxyConfig(
                    host="203.0.113.10",
                    port=8080,
                    username="proxy-user",
                    password="proxy-password",
                    type="http",
                ),
                rqdata="single-use-rqdata-value",
            ),
            timeout=120.0,
        )
        print("Solved:", solved.task_id, solved.cost)


asyncio.run(main())
```

## Supported Task Types

All 6 Solvemoor Client API task types are available as frozen dataclasses (raw Solvemoor Client API camelCase `dict` payloads are also accepted):

- `PopularCaptchaTokenTask` (`proxy` required)
- `PopularCaptchaTokenProxyLessTask`
- `PopularCaptchaInvisibleTokenTask` (`proxy` required)
- `PopularCaptchaInvisibleTokenProxyLessTask`
- `PopularCaptchaEnterpriseTokenTask` (`proxy` required; `rqdata` required for standard keys, optional for partner keys)
- `PopularCaptchaEnterpriseInvisibleTokenTask` (`proxy` required; `rqdata` required for standard keys, optional for partner keys)

## Public Endpoints (No API Key Required)

```python
from solvemoor import SolvemoorClient

with SolvemoorClient() as client:
    prices = client.get_public_prices()
    stats = client.get_public_stats()
```

## Error Handling

```python
from solvemoor import (
    AuthError,
    BalanceError,
    RateLimitError,
    SolveError,
    SolvemoorClient,
    TimeoutError,
    ValidationError,
)

with SolvemoorClient() as client:
    try:
        solved = client.solve({
            "type": "PopularCaptchaTokenProxyLess",
            "websiteURL": "https://example.com/login",
            "websiteKey": "00000000-0000-4000-8000-000000000000",
        })
    except RateLimitError as exc:
        print("Retry after (s):", exc.retry_after_seconds, exc.request_id)
    except BalanceError as exc:
        print("Insufficient balance:", exc.error_code)
    except SolveError as exc:
        print("Solve failed (cost=0):", exc.error_code, exc.task_id, exc.request_id)
    except TimeoutError as exc:
        print("Timed out; task_id can still be polled:", exc.task_id)
    except (AuthError, ValidationError) as exc:
        print(exc.error_code, exc.field, exc.request_id)
```

## 1-Line Migration Adapters (`solvemoor.compat`)

### From CapSolver

```python
from solvemoor.compat import CapSolverCompat

with CapSolverCompat("sm_live_...") as solver:
    res = solver.solve({
        "type": "HCaptchaTaskProxyLess",
        "websiteURL": "https://example.com/login",
        "websiteKey": "00000000-0000-4000-8000-000000000000",
    })
    token = res["gRecaptchaResponse"]
```

### From 2Captcha

```python
from solvemoor.compat import TwoCaptchaCompat

with TwoCaptchaCompat("sm_live_...") as solver:
    res = solver.hcaptcha(
        sitekey="00000000-0000-4000-8000-000000000000",
        url="https://example.com/login",
        proxy={"type": "HTTP", "uri": "user:pass@203.0.113.10:8080"},
    )
    token = res["code"]
```

### From NopeCHA

```python
from solvemoor.compat import NopeCHACompat

with NopeCHACompat("sm_live_...") as nopecha:
    token = nopecha.solve_token(
        type="hcaptcha",
        sitekey="00000000-0000-4000-8000-000000000000",
        url="https://example.com/login",
    )
```

### From Anti-Captcha

```python
from solvemoor.compat import AntiCaptchaCompat

with AntiCaptchaCompat("sm_live_...") as solver:
    solver.set_website_url("https://example.com/login")
    solver.set_website_key("00000000-0000-4000-8000-000000000000")
    token = solver.solve_and_return_solution()
```

## Resources

- [Documentation](https://solvemoor.com/docs) — Client API reference, authentication, and task schemas
- [Solutions](https://solvemoor.com/solutions) — Integration guides and supported workflows
- [Migration Guides](https://solvemoor.com/docs/migrations) — Switching from CapSolver, 2Captcha, NopeCHA, and Anti-Captcha
- [MCP Server](https://solvemoor.com/mcp) — Model Context Protocol endpoint for AI coding assistants
- [LLM Index (`llms.txt`)](https://solvemoor.com/llms.txt) — Machine-readable documentation index
- [Service Status](https://status.solvemoor.com) — Live operational status and incident history

## Development

```bash
pytest
ruff check .
```
