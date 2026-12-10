"""The e-mail service is down: checkout must still sell, and the e-mail must go out later."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from checkout.neighbours import EmailClient
from checkout.outbox import Outbox
from virtual_services import Neighbour
from virtual_services.stubs import CHARGES, MESSAGES, charge_succeeds, email_accepted

pytestmark = pytest.mark.docker

EMAIL_DOWN = {"request": {"method": "POST", "url": MESSAGES}, "response": {"status": 503}}


def test_an_order_sells_while_email_is_down_and_is_confirmed_later(
    checkout: TestClient,
    payment_provider: Neighbour,
    email_service: Neighbour,
    outbox: Outbox,
    order: dict[str, object],
) -> None:
    """Answers 201 paid with the e-mail pending, then sends it from the outbox."""

    payment_provider.stub(charge_succeeds(1250, "EUR"))
    email_service.stub(EMAIL_DOWN)

    response = checkout.post("/orders", json=order)

    assert response.status_code == 201
    placed = response.json()
    assert (placed["status"], placed["confirmation"]) == ("paid", "pending")
    assert payment_provider.wiremock.count({"method": "POST", "url": CHARGES}) == 1
    assert email_service.wiremock.count({"method": "POST", "url": MESSAGES}) == 2
    assert [p.order_id for p in outbox.pending()] == [placed["order_id"]]

    email_service.reset()  # the e-mail service is back
    email_service.stub(email_accepted())

    assert outbox.flush(EmailClient(email_service.base_url)) == [placed["order_id"]]
    assert outbox.pending() == []
    assert checkout.get(f"/orders/{placed['order_id']}").json()["confirmation"] == "sent"
