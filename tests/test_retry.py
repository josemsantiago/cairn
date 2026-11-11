import io
import urllib.error

import pytest

from cairn.retry import TransientError, retry_call, send_with_retry

NO_WAIT = lambda seconds: None


def _http_error(code, headers=None):
    return urllib.error.HTTPError("https://api.example", code, "x", headers or {}, io.BytesIO())


def _flaky(errors, value="ok"):
    calls = []

    def fn():
        calls.append(1)
        if len(calls) <= len(errors):
            raise errors[len(calls) - 1]
        return value
    return fn, calls


def test_a_rate_limit_is_retried_even_for_a_post():
    fn, calls = _flaky([_http_error(429, {"Retry-After": "1"})])
    assert send_with_retry("POST", fn, sleep=NO_WAIT) == "ok"
    assert len(calls) == 2


def test_a_server_error_is_retried_for_a_read_but_not_for_a_post():
    read, read_calls = _flaky([_http_error(502)])
    assert send_with_retry("GET", read, sleep=NO_WAIT) == "ok"
    post, post_calls = _flaky([_http_error(502)])
    with pytest.raises(urllib.error.HTTPError):
        send_with_retry("POST", post, sleep=NO_WAIT)
    assert (len(read_calls), len(post_calls)) == (2, 1)


def test_retries_stop_after_three_attempts():
    fn, calls = _flaky([TransientError("busy")] * 5)
    with pytest.raises(TransientError):
        retry_call(fn, sleep=NO_WAIT)
    assert len(calls) == 3


def test_a_permanent_error_is_not_retried():
    fn, calls = _flaky([ValueError("bad input")])
    with pytest.raises(ValueError):
        retry_call(fn, sleep=NO_WAIT)
    assert len(calls) == 1
