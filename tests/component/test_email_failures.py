"""The e-mail service fails: the order is paid every time, and the e-mail is either sent
after a short wait or kept in the outbox."""

from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from checkout.outbox import Outbox
from virtual_services import Neighbour
from virtual_services.stubs import MESSAGES, charge_succeeds, email_accepted, in_sequence

pytestmark = pytest.mark.docker

SLOW_MS = 1500  # three times the 0.5 s test timeout set in conftest
MESSAGE_REQUEST = {"method": "POST", "url": MESSAGES}
ACCEPTED = email_accepted()["response"]


# id: (answers in order, the last one repeating; expected confirmation; e-mail attempts)
CASES: dict[str, tuple[list[dict[str, Any]], str, int]] = {
    "slow": ([{**ACCEPTED, "fixedDelayMilliseconds": SLOW_MS}], "pending", 2),
    "connection-reset": ([{"fault": "CONNECTION_RESET_BY_PEER"}], "pending", 2),
    "500-not-retried": ([{"status": 500}], "pending", 1),
    "503-then-accepted": ([{"status": 503}, ACCEPTED], "sent", 2),
}


@pytest.mark.parametrize(
    ("answers", "confirmation", "attempts"), list(CASES.values()), ids=list(CASES)
)
def test_the_order_is_paid_whatever_the_email_service_does(
    answers: list[dict[str, Any]],
    confirmation: str,
    attempts: int,
    checkout: TestClient,
    payment_provider: Neighbour,
    email_service: Neighbour,
    outbox: Outbox,
    order: dict[str, object],
) -> None:
    payment_provider.stub(charge_succeeds(1250, "EUR"))
    email_service.stub_all(in_sequence("email", MESSAGE_REQUEST, answers))

    response = checkout.post("/orders", json=order)

    assert response.status_code == 201
    assert response.json()["confirmation"] == confirmation
    assert len(email_service.received()) == attempts
    assert len(outbox.pending()) == (1 if confirmation == "pending" else 0)


def test_email_rate_limit_is_waited_for(
    checkout: TestClient,
    payment_provider: Neighbour,
    email_service: Neighbour,
    order: dict[str, object],
) -> None:
    """Waits the 1 s Retry-After asks for, then sends the e-mail."""

    payment_provider.stub(charge_succeeds(1250, "EUR"))
    email_service.stub_all(
        in_sequence(
            "email-rate-limited",
            MESSAGE_REQUEST,
            [{"status": 429, "headers": {"Retry-After": "1"}}, ACCEPTED],
        )
    )

    started = time.monotonic()
    response = checkout.post("/orders", json=order)

    assert response.json()["confirmation"] == "sent"
    assert time.monotonic() - started >= 1.0
