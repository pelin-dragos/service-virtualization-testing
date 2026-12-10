"""Checkout against virtual neighbours over a real network: the paths where nothing breaks."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from virtual_services import Neighbour
from virtual_services.stubs import (
    CHARGES,
    MESSAGES,
    charge_declined,
    charge_succeeds,
    email_accepted,
)

pytestmark = pytest.mark.docker


def test_a_paid_order_is_charged_once_and_confirmed(
    checkout: TestClient,
    payment_provider: Neighbour,
    email_service: Neighbour,
    order: dict[str, object],
) -> None:
    """Answers 201 paid, charges once with the order's key, e-mails the right amount."""

    payment_provider.stub(charge_succeeds(1250, "EUR", charge_id="ch_42"))
    email_service.stub(email_accepted())

    response = checkout.post("/orders", json=order)

    assert response.status_code == 201
    placed = response.json()
    assert (placed["status"], placed["charge_id"], placed["confirmation"]) == (
        "paid",
        "ch_42",
        "sent",
    )

    charges = payment_provider.received()
    assert len(charges) == 1
    assert charges[0]["request"]["headers"]["Idempotency-Key"] == f"order-{placed['order_id']}"

    emails = email_service.received()
    assert len(emails) == 1
    message = json.loads(emails[0]["request"]["body"])
    assert message["to"] == "ana@example.com"
    assert "12.50 EUR" in message["text"]
    assert checkout.get(f"/orders/{placed['order_id']}").json() == placed


def test_a_declined_card_sends_no_email(
    checkout: TestClient,
    payment_provider: Neighbour,
    email_service: Neighbour,
    order: dict[str, object],
) -> None:
    """Answers 402 with the provider's reason, sends no e-mail."""

    payment_provider.stub(charge_declined("insufficient_funds"))

    response = checkout.post("/orders", json=order)

    assert response.status_code == 402
    assert "insufficient_funds" in response.json()["error"]["message"]
    assert payment_provider.wiremock.count({"method": "POST", "url": CHARGES}) == 1
    assert email_service.wiremock.count({"method": "POST", "url": MESSAGES}) == 0


def test_each_order_has_its_own_idempotency_key(
    checkout: TestClient,
    payment_provider: Neighbour,
    email_service: Neighbour,
    order: dict[str, object],
) -> None:
    """Gives two orders two different idempotency keys."""

    payment_provider.stub(charge_succeeds(1250, "EUR"))
    email_service.stub(email_accepted())

    first = checkout.post("/orders", json=order).json()["order_id"]
    second = checkout.post("/orders", json=order).json()["order_id"]

    keys = [r["request"]["headers"]["Idempotency-Key"] for r in payment_provider.received()]
    assert keys == [f"order-{first}", f"order-{second}"]
    assert first != second
