from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from solvemoor import (
    CLIENT_ERROR_CATALOG,
    CLIENT_ERROR_CODES,
    TASK_TYPES,
    AsyncSolvemoorClient,
    AuthenticationError,
    AuthError,
    BalanceError,
    InsufficientBalanceError,
    NetworkError,
    PopularCaptchaEnterpriseTokenTask,
    ProxyConfig,
    RateLimitError,
    ServerError,
    ServiceUnavailableError,
    SolveError,
    SolvemoorClient,
    TaskExpiredError,
    TaskFailedError,
    TaskNotFoundError,
    TaskSolution,
    ValidationError,
    create_api_error,
    extract_field_from_description,
    parse_retry_after_seconds,
    redact_proxy,
    redact_secrets,
)

# sdks/python/tests/ -> sdks/python -> sdks -> repo root
REPO_ROOT = Path(__file__).resolve().parents[3]


def _parse_go_client_errors(go_source: str) -> list[tuple[str, int, str]]:
    block_match = re.search(r"var ClientErrors = \[\]Error\{([\s\S]*?)\n\}", go_source)
    assert block_match is not None, "Could not find var ClientErrors in errors.go"
    pattern = re.compile(
        r'\{Code:\s*"([^"]+)",\s*HTTPStatus:\s*(\d+),\s*Description:\s*"([^"]+)",\s*Group:\s*GroupClient\}'
    )
    return [
        (m.group(1), int(m.group(2)), m.group(3))
        for m in pattern.finditer(block_match.group(1))
    ]


def _parse_openapi_task_types(yaml_text: str) -> list[str]:
    match = re.search(
        r"    TaskType:\r?\n      type: string\r?\n      enum:\r?\n((?:        - [^\r\n]+\r?\n)+)",
        yaml_text,
    )
    assert match is not None, "Could not locate TaskType enum in docs/openapi.yaml"
    return [
        re.sub(r"^\s*-\s*", "", line).strip()
        for line in match.group(1).strip().splitlines()
    ]


def test_contract_parity_with_go_error_catalog() -> None:
    errors_path = REPO_ROOT / "gateway" / "internal" / "errs" / "errors.go"
    errors_go = errors_path.read_text(encoding="utf-8")
    go_entries = _parse_go_client_errors(errors_go)

    assert len(go_entries) == 32
    assert len(CLIENT_ERROR_CODES) == 32
    assert list(CLIENT_ERROR_CODES) == [code for code, _, _ in go_entries]

    for code, http_status, description in go_entries:
        entry = CLIENT_ERROR_CATALOG[code]
        assert entry.http_status == http_status
        assert entry.description == description

        exc = create_api_error(code, request_id="req-parity")
        assert exc.error_code == code
        assert exc.code == code
        assert exc.http_status == http_status
        assert exc.error_description == description
        assert exc.request_id == "req-parity"


def test_contract_parity_with_openapi_task_types() -> None:
    openapi_text = (REPO_ROOT / "docs" / "openapi.yaml").read_text(encoding="utf-8")
    spec_types = _parse_openapi_task_types(openapi_text)
    assert len(spec_types) == 6
    assert list(TASK_TYPES) == spec_types


def test_error_subclasses_aliases_field_and_retry_after() -> None:
    assert isinstance(create_api_error("ERROR_KEY_DISABLED"), AuthError)
    assert isinstance(create_api_error("ERROR_BLOCKED"), AuthenticationError)
    assert isinstance(create_api_error("ERROR_ZERO_BALANCE"), BalanceError)
    assert isinstance(create_api_error("ERROR_ZERO_BALANCE"), InsufficientBalanceError)
    assert isinstance(create_api_error("ERROR_MISSING_FIELD"), ValidationError)
    assert isinstance(create_api_error("ERROR_NO_SUCH_TASK"), TaskNotFoundError)
    assert isinstance(create_api_error("ERROR_TASK_EXPIRED"), TaskExpiredError)
    assert isinstance(create_api_error("ERROR_CAPTCHA_UNSOLVABLE"), SolveError)
    assert isinstance(create_api_error("ERROR_WORKER_FAILURE"), TaskFailedError)
    assert isinstance(create_api_error("ERROR_RATE_LIMITED"), RateLimitError)
    assert isinstance(create_api_error("ERROR_NO_SLOT_AVAILABLE"), ServiceUnavailableError)
    assert isinstance(create_api_error("ERROR_INTERNAL"), ServerError)

    assert extract_field_from_description("A required field is missing. Field: rqdata.") == "rqdata"
    err = create_api_error(
        "ERROR_MISSING_FIELD",
        error_description="A required field is missing. Field: rqdata.",
    )
    assert err.field == "rqdata"

    assert parse_retry_after_seconds("25") == 25
    assert parse_retry_after_seconds("0") == 0
    assert parse_retry_after_seconds("invalid") is None
    ref = datetime(2026, 12, 5, 10, 0, 0, tzinfo=timezone.utc)
    assert parse_retry_after_seconds("Sat, 05 Dec 2026 10:00:20 GMT", now=ref) == 20


def test_secret_scrubbing_across_repr_and_errors() -> None:
    secret_key = "sm_live_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    secret_pass = "UltraSecretProxyPass#9"
    secret_rqdata = "rqdata_top_secret_payload"
    secret_token = "P1_secret_solved_captcha_token"

    sync_client = SolvemoorClient(api_key=secret_key)
    async_client = AsyncSolvemoorClient(api_key=secret_key)
    try:
        assert secret_key not in repr(sync_client)
        assert "sm_live_" not in repr(sync_client)
        assert secret_key not in repr(async_client)
        assert "sm_live_" not in repr(async_client)
    finally:
        sync_client.close()

    proxy = ProxyConfig(host="203.0.113.5", port=8080, username="alice", password=secret_pass)
    assert secret_pass not in repr(proxy)
    assert "alice" not in repr(proxy)

    task = PopularCaptchaEnterpriseTokenTask(
        website_url="https://example.com",
        website_key="00000000-0000-4000-8000-000000000000",
        proxy=proxy,
        rqdata=secret_rqdata,
    )
    assert secret_pass not in repr(task)
    assert secret_rqdata not in repr(task)

    solution = TaskSolution(token=secret_token, user_agent="Mozilla/5.0")
    assert secret_token not in repr(solution)

    # Network error redaction
    def exploding(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(
            f"failed key={secret_key} proxy=http://alice:{secret_pass}@203.0.113.5:8080 "
            f"rq={secret_rqdata}"
        )

    with (
        SolvemoorClient(
            api_key=secret_key,
            max_retries=0,
            transport=httpx.MockTransport(exploding),
        ) as client,
        pytest.raises(NetworkError) as exc_info,
    ):
        client.create_task(task)

    msg = str(exc_info.value)
    assert secret_key not in msg
    assert secret_pass not in msg
    assert secret_rqdata not in msg
    assert exc_info.value.__cause__ is None

    scrubbed = redact_secrets(f"sm_live_abcdef1234 socks5://u:{secret_pass}@1.2.3.4:1080")
    assert "sm_live_abcdef1234" not in scrubbed
    assert secret_pass not in scrubbed
    assert redact_proxy(f"http://u:{secret_pass}@1.2.3.4:8080") == "http://[REDACTED]@1.2.3.4:8080"


def test_sdk_contains_no_confidential_vendor_references() -> None:
    sdk_root = REPO_ROOT / "sdks" / "python"
    pattern = re.compile(r"any[\s_.-]*solv", re.IGNORECASE)
    files = [sdk_root / "pyproject.toml", sdk_root / "README.md"]
    files.extend(sorted((sdk_root / "solvemoor").rglob("*.py")))
    files.extend(sorted((sdk_root / "tests").rglob("*.py")))
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert pattern.search(text) is None, f"Unexpected confidential vendor string in {path}"
