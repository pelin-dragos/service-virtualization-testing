"""How checkout talks to a neighbour that may be slow, down or wrong.

The rules:
- every call has a timeout;
- only failures that may pass are retried: a timeout, a dropped connection, 429, 502, 503 and
  504. A 4xx is the caller's mistake and a 500 is the neighbour's bug: retrying changes nothing;
- the request is sent again unchanged, so a payment carries the same idempotency key every
  time and a retry can never charge twice;
- ``Retry-After`` is obeyed when it is short enough; a longer wait means giving up now;
- the number of attempts is limited, so a call always ends in bounded time.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

RETRYABLE_STATUS = frozenset({429, 502, 503, 504})

Sleep = Callable[[float], None]


class NeighbourUnavailableError(Exception):
    """The neighbour could not be reached, or did not answer in time, after every attempt."""


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 3
    base_delay_s: float = 0.2
    max_delay_s: float = 2.0
    max_retry_after_s: float = 5.0

    def backoff(self, attempt: int) -> float:
        """Exponential: 0.2 s, 0.4 s, 0.8 s ... capped."""
        return min(self.max_delay_s, self.base_delay_s * 2.0 ** (attempt - 1))


def retry_after_seconds(response: httpx.Response, now: dt.datetime | None = None) -> float | None:
    """The wait a ``Retry-After`` header asks for (seconds or an HTTP date), or ``None``."""
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    if value.strip().isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    now = now or dt.datetime.now(dt.UTC)
    return max(0.0, (when - now).total_seconds())


def send_with_retries(
    http: httpx.Client,
    method: str,
    url: str,
    *,
    policy: RetryPolicy,
    sleep: Sleep,
    **request: Any,
) -> httpx.Response:
    """Sends the request, retrying what may pass. Returns the last response; raises
    ``NeighbourUnavailableError`` when no response came back at all."""
    for attempt in range(1, policy.attempts + 1):
        last_attempt = attempt == policy.attempts
        try:
            response = http.request(method, url, **request)
        except httpx.TransportError as error:  # includes every timeout
            if last_attempt:
                raise NeighbourUnavailableError(f"{method} {url}: {error!r}") from error
            sleep(policy.backoff(attempt))
            continue
        if response.status_code not in RETRYABLE_STATUS or last_attempt:
            return response
        wait = retry_after_seconds(response)
        if wait is None:
            wait = policy.backoff(attempt)
        elif wait > policy.max_retry_after_s:
            return response  # asked to wait longer than a customer would
        sleep(wait)
    raise AssertionError("unreachable")  # pragma: no cover
