from __future__ import annotations

import datetime as dt

import httpx
import pytest
import respx

from checkout.resilience import (
    NeighbourUnavailableError,
    RetryPolicy,
    retry_after_seconds,
    send_with_retries,
)

URL = "http://neighbour/thing"
POLICY = RetryPolicy(attempts=3, base_delay_s=0.2, max_delay_s=0.3, max_retry_after_s=5)


def send(slept: list[float]) -> httpx.Response:
    with httpx.Client() as http:
        return send_with_retries(http, "POST", URL, policy=POLICY, sleep=slept.append, json={})


@respx.mock
def test_success_is_not_retried() -> None:
    route = respx.post(URL).mock(return_value=httpx.Response(201))
    slept: list[float] = []
    assert send(slept).status_code == 201
    assert (route.call_count, slept) == (1, [])


@respx.mock
@pytest.mark.parametrize("status", [400, 402, 404, 409, 422, 500])
def test_client_errors_and_500_are_not_retried(status: int) -> None:
    route = respx.post(URL).mock(return_value=httpx.Response(status))
    assert send([]).status_code == status
    assert route.call_count == 1


@respx.mock
@pytest.mark.parametrize("status", [429, 502, 503, 504])
def test_passing_failures_are_retried_then_succeed(status: int) -> None:
    route = respx.post(URL).mock(side_effect=[httpx.Response(status), httpx.Response(201)])
    slept: list[float] = []
    assert send(slept).status_code == 201
    assert (route.call_count, slept) == (2, [0.2])


@respx.mock
def test_attempts_are_limited_and_the_last_answer_is_returned() -> None:
    route = respx.post(URL).mock(return_value=httpx.Response(503))
    slept: list[float] = []
    assert send(slept).status_code == 503
    assert (route.call_count, slept) == (3, [0.2, 0.3])  # second delay capped at 0.3


@respx.mock
@pytest.mark.parametrize(
    "fault", [httpx.ReadTimeout("slow"), httpx.ConnectTimeout("slow"), httpx.ConnectError("down")]
)
def test_transport_errors_are_retried_and_then_reported(fault: Exception) -> None:
    route = respx.post(URL).mock(side_effect=fault)
    slept: list[float] = []
    with pytest.raises(NeighbourUnavailableError):
        send(slept)
    assert (route.call_count, len(slept)) == (3, 2)


@respx.mock
def test_retry_after_is_obeyed() -> None:
    respx.post(URL).mock(
        side_effect=[httpx.Response(429, headers={"Retry-After": "2"}), httpx.Response(201)]
    )
    slept: list[float] = []
    assert send(slept).status_code == 201
    assert slept == [2.0]


@respx.mock
def test_a_retry_after_too_long_ends_the_call_now() -> None:
    route = respx.post(URL).mock(return_value=httpx.Response(503, headers={"Retry-After": "60"}))
    slept: list[float] = []
    assert send(slept).status_code == 503
    assert (route.call_count, slept) == (1, [])


@respx.mock
def test_every_attempt_sends_the_same_request() -> None:
    route = respx.post(URL).mock(side_effect=[httpx.ReadTimeout("slow"), httpx.Response(201)])
    with httpx.Client() as http:
        send_with_retries(
            http,
            "POST",
            URL,
            policy=POLICY,
            sleep=lambda _: None,
            headers={"Idempotency-Key": "order-1"},
            json={"a": 1},
        )
    keys = [call.request.headers["Idempotency-Key"] for call in route.calls]
    bodies = [call.request.content for call in route.calls]
    assert keys == ["order-1", "order-1"]
    assert bodies[0] == bodies[1]


NOW = dt.datetime(2026, 12, 10, 12, 0, 0, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (None, None),
        ("3", 3.0),
        ("Thu, 10 Dec 2026 12:00:04 GMT", 4.0),
        ("Thu, 10 Dec 2026 11:59:00 GMT", 0.0),
        ("soon", None),
    ],
)
def test_retry_after_reads_seconds_and_dates(header: str | None, expected: float | None) -> None:
    headers = {"Retry-After": header} if header else {}
    assert retry_after_seconds(httpx.Response(503, headers=headers), NOW) == expected


def test_backoff_grows_and_is_capped() -> None:
    policy = RetryPolicy(base_delay_s=0.2, max_delay_s=1.0)
    assert [policy.backoff(n) for n in (1, 2, 3, 4)] == [0.2, 0.4, 0.8, 1.0]
