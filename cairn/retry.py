"""Retry with exponential backoff and full jitter, for transient failures only.

One helper, used everywhere a call can fail for reasons that go away on their
own: a session launch hitting an overloaded API, a rate-limited GitHub or Jira
call, a push over a flaky network, a probe that times out. Anything that would
fail the same way again (a schema rejection, a blocked report, a failing test)
is not retried; trying again would only spend money and hide the signal.

Each wait is uniform in [0, min(cap, base * 2**attempt)], the "full jitter" form,
so retries from parallel workers do not line up. A Retry-After hint from the
server, when given, replaces the computed wait.
"""

from __future__ import annotations

import random
import time
from typing import Callable, Optional, TypeVar

from .errors import CairnError

T = TypeVar("T")

ATTEMPTS = 3
TRANSIENT_HTTP = frozenset({408, 425, 429, 500, 502, 503, 504, 529})


class TransientError(CairnError):
    """A failure that may succeed if tried again. `retry_after` is in seconds."""

    def __init__(self, message: str, retry_after: Optional[float] = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def backoff(attempt: int, base: float = 1.0, cap: float = 30.0,
            rng: Callable[[], float] = random.random) -> float:
    return rng() * min(cap, base * 2 ** attempt)


def retry_call(fn: Callable[[], T], *, attempts: int = ATTEMPTS,
               transient: Callable[[BaseException], bool] = lambda e: isinstance(e, TransientError),
               sleep: Optional[Callable[[float], None]] = None, base: float = 1.0) -> T:
    """Call fn; on a transient exception wait and try again, up to `attempts` calls."""
    for attempt in range(attempts):
        try:
            return fn()
        except BaseException as exc:
            if attempt == attempts - 1 or not transient(exc):
                raise
            hint = getattr(exc, "retry_after", None)
            (sleep or time.sleep)(hint if hint is not None else backoff(attempt, base))
    raise AssertionError("unreachable")


def retry_result(fn: Callable[[], T], is_transient: Callable[[T], bool], *,
                 attempts: int = ATTEMPTS, sleep: Optional[Callable[[float], None]] = None,
                 base: float = 1.0) -> list[T]:
    """Call fn until its result is not transient, up to `attempts` calls.

    Returns every attempt's result, oldest first, so the caller can charge the
    cost of each one and report how many tries it took.
    """
    results: list[T] = []
    for attempt in range(attempts):
        results.append(fn())
        if not is_transient(results[-1]) or attempt == attempts - 1:
            break
        (sleep or time.sleep)(backoff(attempt, base))
    return results


def http_transient(exc: BaseException) -> bool:
    """True for errors a well-behaved HTTP client should retry."""
    import socket
    import urllib.error

    if isinstance(exc, TransientError):
        return True
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in TRANSIENT_HTTP:
            return True
        # GitHub signals an exhausted rate limit with 403 and a zero remaining count.
        return exc.code == 403 and exc.headers.get("x-ratelimit-remaining") == "0"
    return isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError, socket.timeout))


def retry_after_seconds(exc: BaseException, cap: float = 60.0) -> Optional[float]:
    """The server's Retry-After (or GitHub reset) hint, capped, if it sent one."""
    headers = getattr(exc, "headers", None)
    if headers is None:
        return None
    value = headers.get("Retry-After")
    if value and value.strip().isdigit():
        return min(cap, float(value))
    reset = headers.get("x-ratelimit-reset")
    if reset and reset.strip().isdigit():
        return min(cap, max(0.0, float(reset) - time.time()))
    return None


_SAFE_METHODS = frozenset({"GET", "HEAD", "PUT", "DELETE", "OPTIONS"})


def send_with_retry(method: str, fn: Callable[[], T], sleep: Optional[Callable[[float], None]] = None) -> T:
    """Send one HTTP request, retrying what is safe to retry.

    A rate limit (429, or GitHub's 403 with no calls left) means the server did
    nothing, so every method is retried. A server error or timeout may hide a
    write that went through, so those are retried only for methods that are
    safe to repeat; a POST is left to the caller's idempotency key.
    """
    import urllib.error

    def ratelimited(exc: BaseException) -> bool:
        return isinstance(exc, urllib.error.HTTPError) and (
            exc.code == 429 or (exc.code == 403 and exc.headers.get("x-ratelimit-remaining") == "0"))

    def attempt() -> T:
        try:
            return fn()
        except Exception as exc:
            safe = method.upper() in _SAFE_METHODS
            if ratelimited(exc) or (safe and http_transient(exc)):
                raise TransientError(str(exc), retry_after_seconds(exc)) from exc
            raise

    return retry_call(attempt, sleep=sleep)
