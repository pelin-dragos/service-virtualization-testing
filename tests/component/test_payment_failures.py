"""The payment provider fails in every way we can produce. For each failure: what checkout
answers, how many times it tried, and that every try carried the same idempotency key."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from virtual_services import Neighbour
from virtual_services.stubs import CHARGES, email_accepted, in_sequence

pytestmark = pytest.mark.docker

SLOW_MS = 1500  # three times the 0.5 s test timeout set in conftest
CHARGE_REQUEST = {"method": "POST", "url": CHARGES}
PAID: dict[str, Any] = {
    "status": 201,
    "jsonBody": {"id": "ch_1", "status": "succeeded", "amount_cents": 1250, "currency": "EUR"},
}
SLOW_PAID = {**PAID, "fixedDelayMilliseconds": SLOW_MS}


def status(code: int, **extra: Any) -> dict[str, Any]:
    return {"status": code, **extra}


def fault(kind: str) -> dict[str, Any]:
    return {"fault": kind}


@dataclass(frozen=True)
class Case:
    id: str
    answers: list[dict[str, Any]]
    expected: int
    attempts: int
    breaks_spec: str | None = None


CASES = [
    Case("slow-every-time", [SLOW_PAID], 503, 3),
    Case("slow-once-then-fast", [SLOW_PAID, PAID], 201, 2),
    Case("connection-reset", [fault("CONNECTION_RESET_BY_PEER")], 503, 3),
    Case("reset-once-then-paid", [fault("CONNECTION_RESET_BY_PEER"), PAID], 201, 2),
    Case("empty-response", [fault("EMPTY_RESPONSE")], 503, 3),
    Case("malformed-chunk", [fault("MALFORMED_RESPONSE_CHUNK")], 503, 3),
    Case("random-data-then-close", [fault("RANDOM_DATA_THEN_CLOSE")], 503, 3),
    Case("500-not-retried", [status(500)], 503, 1),
    Case(
        "400-not-retried",
        [status(400, jsonBody={"error": {"code": "invalid_request", "message": "x"}})],
        503,
        1,
    ),
    Case("502-then-paid", [status(502), PAID], 201, 2),
    Case("503-every-time", [status(503)], 503, 3),
    Case("503-twice-then-paid", [status(503), status(503), PAID], 201, 3),
    Case(
        "201-with-garbage",
        [status(201, body="<html>Service temporarily unavailable</html>")],
        503,
        1,
        breaks_spec="a broken provider answers HTML with a success status",
    ),
    Case(
        "201-for-another-amount",
        [status(201, jsonBody={**PAID["jsonBody"], "amount_cents": 1})],
        503,
        1,
    ),
]


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_checkout_answers_each_payment_failure(
    case: Case,
    checkout: TestClient,
    payment_provider: Neighbour,
    email_service: Neighbour,
    order: dict[str, object],
) -> None:
    for mapping in in_sequence(case.id, CHARGE_REQUEST, case.answers):
        payment_provider.stub(mapping, breaks_spec=case.breaks_spec)
    email_service.stub(email_accepted())

    started = time.monotonic()
    response = checkout.post("/orders", json=order)
    elapsed = time.monotonic() - started

    assert response.status_code == case.expected
    if case.expected == 503:
        assert response.json()["error"]["code"] == "payment_unavailable"
        assert email_service.received() == []
    keys = {r["request"]["headers"]["Idempotency-Key"] for r in payment_provider.received()}
    assert len(payment_provider.received()) == case.attempts
    assert len(keys) == 1, "every attempt must carry the same idempotency key"
    assert elapsed < 5, "a failing neighbour must not hold checkout for long"


def test_retry_after_is_waited_for(
    checkout: TestClient,
    payment_provider: Neighbour,
    email_service: Neighbour,
    order: dict[str, object],
) -> None:
    """Waits the 1 s Retry-After asks for, then charges: 201."""

    payment_provider.stub_all(
        in_sequence(
            "rate-limited",
            CHARGE_REQUEST,
            [
                status(
                    429,
                    headers={"Retry-After": "1"},
                    jsonBody={"error": {"code": "rate_limited", "message": "slow down"}},
                ),
                PAID,
            ],
        )
    )
    email_service.stub(email_accepted())

    started = time.monotonic()
    response = checkout.post("/orders", json=order)

    assert response.status_code == 201
    assert time.monotonic() - started >= 1.0
    assert len(payment_provider.received()) == 2


def test_a_long_retry_after_gives_up_at_once(
    checkout: TestClient, payment_provider: Neighbour, order: dict[str, object]
) -> None:
    """Answers 503 at once when Retry-After asks for 60 s."""

    payment_provider.stub(
        {"request": CHARGE_REQUEST, "response": status(503, headers={"Retry-After": "60"})}
    )

    started = time.monotonic()
    response = checkout.post("/orders", json=order)

    assert response.status_code == 503
    assert time.monotonic() - started < 1.0
    assert len(payment_provider.received()) == 1
