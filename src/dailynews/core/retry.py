from __future__ import annotations

from collections.abc import Callable
import re
import sys
import time
from typing import TypeVar
from urllib import error


T = TypeVar("T")

MAX_RETRIES = 3
BASE_DELAY_SECONDS = 2.0
ERROR_TEXT_LIMIT = 300
RETRYABLE_STATUS = {408, 425, 429}


def with_retries(
    operation: Callable[[], T],
    *,
    label: str,
    retries: int = MAX_RETRIES,
    base_delay: float = BASE_DELAY_SECONDS,
) -> T:
    """Run operation, retrying transient network errors with exponential backoff."""
    for attempt in range(retries + 1):
        try:
            return operation()
        except Exception as exc:
            if attempt >= retries or not is_retryable(exc):
                raise
            delay = base_delay * (2**attempt)
            print(
                f"{label}: attempt {attempt + 1} failed ({describe_error(exc)}); retrying in {delay:g}s",
                file=sys.stderr,
            )
            time.sleep(delay)
    raise AssertionError("unreachable")


def is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, error.HTTPError):
        return exc.code in RETRYABLE_STATUS or exc.code >= 500
    return isinstance(exc, (error.URLError, TimeoutError, ConnectionError))


def describe_error(exc: BaseException) -> str:
    if isinstance(exc, error.HTTPError):
        return f"HTTP {exc.code}"
    return truncate(f"{type(exc).__name__}: {exc}")


def http_error_body(exc: error.HTTPError) -> str:
    try:
        body = exc.read().decode("utf-8", errors="replace")
    except Exception:
        body = ""
    return truncate(f"HTTP {exc.code} {body}")


def truncate(text: str, limit: int = ERROR_TEXT_LIMIT) -> str:
    """Collapse whitespace and cap length so logs never contain a whole HTML page."""
    collapsed = re.sub(r"\s+", " ", text).strip()
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[:limit] + f"... [{len(collapsed) - limit} more chars]"
