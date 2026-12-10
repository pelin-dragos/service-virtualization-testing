from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from checkout.app import create_app
from checkout.neighbours import EmailClient, PaymentClient
from checkout.outbox import Outbox
from checkout.resilience import RetryPolicy

PAY = "http://pay"
MAIL = "http://mail"
ORDER = {"email": "ana@example.com", "amount_cents": 1250, "currency": "EUR", "card_token": "t"}
CHARGED = {"id": "ch_1", "status": "succeeded", "amount_cents": 1250, "currency": "EUR"}
QUEUED = {"id": "msg_1", "status": "queued"}


@pytest.fixture
def neighbours() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def outbox() -> Outbox:
    return Outbox()


@pytest.fixture
def email() -> EmailClient:
    return EmailClient(MAIL, policy=RetryPolicy(attempts=1), sleep=lambda _: None)


@pytest.fixture
def client(outbox: Outbox, email: EmailClient) -> TestClient:
    payment = PaymentClient(PAY, policy=RetryPolicy(attempts=2), sleep=lambda _: None)
    ids = iter(["a1", "a2", "a3"])
    return TestClient(create_app(payment, email, outbox=outbox, new_id=lambda: next(ids)))


def test_a_paid_order_is_confirmed(client: TestClient, neighbours: respx.MockRouter) -> None:
    charge = neighbours.post(f"{PAY}/v1/charges").mock(httpx.Response(201, json=CHARGED))
    mail = neighbours.post(f"{MAIL}/v1/messages").mock(httpx.Response(202, json=QUEUED))

    response = client.post("/orders", json=ORDER)

    assert response.status_code == 201
    assert response.json() == {
        "order_id": "a1",
        "status": "paid",
        "charge_id": "ch_1",
        "amount_cents": 1250,
        "currency": "EUR",
        "confirmation": "sent",
    }
    assert charge.calls[0].request.headers["Idempotency-Key"] == "order-a1"
    assert b"12.50 EUR" in mail.calls[0].request.read()
    assert client.get("/orders/a1").json()["confirmation"] == "sent"


def test_a_declined_card_is_402(client: TestClient, neighbours: respx.MockRouter) -> None:
    neighbours.post(f"{PAY}/v1/charges").mock(
        httpx.Response(402, json={"error": {"code": "expired_card", "message": "x"}})
    )
    mail = neighbours.post(f"{MAIL}/v1/messages")

    response = client.post("/orders", json=ORDER)

    assert response.status_code == 402
    assert response.json()["error"]["code"] == "card_declined"
    assert "expired_card" in response.json()["error"]["message"]
    assert not mail.called
    assert client.get("/orders/a1").status_code == 404


def test_no_payment_answer_is_503_never_500(
    client: TestClient, neighbours: respx.MockRouter
) -> None:
    neighbours.post(f"{PAY}/v1/charges").mock(httpx.Response(201, text="garbage"))
    response = client.post("/orders", json=ORDER)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "payment_unavailable"


def test_an_email_failure_does_not_fail_the_order(
    client: TestClient, neighbours: respx.MockRouter, outbox: Outbox, email: EmailClient
) -> None:
    neighbours.post(f"{PAY}/v1/charges").mock(httpx.Response(201, json=CHARGED))
    mail = neighbours.post(f"{MAIL}/v1/messages").mock(httpx.Response(503))

    response = client.post("/orders", json=ORDER)

    assert response.status_code == 201
    assert response.json()["confirmation"] == "pending"
    assert [p.order_id for p in outbox.pending()] == ["a1"]
    assert client.get("/orders/a1").json()["confirmation"] == "pending"

    mail.mock(httpx.Response(202, json=QUEUED))
    assert outbox.flush(email) == ["a1"]
    assert outbox.pending() == []
    assert client.get("/orders/a1").json()["confirmation"] == "sent"


def test_flush_keeps_what_still_fails(
    client: TestClient, neighbours: respx.MockRouter, outbox: Outbox, email: EmailClient
) -> None:
    neighbours.post(f"{PAY}/v1/charges").mock(httpx.Response(201, json=CHARGED))
    neighbours.post(f"{MAIL}/v1/messages").mock(httpx.Response(503))
    client.post("/orders", json=ORDER)

    assert outbox.flush(email) == []
    assert len(outbox.pending()) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"email": "not-an-email"},
        {"amount_cents": 0},
        {"amount_cents": 1_000_001},
        {"currency": "eur"},
        {"card_token": ""},
    ],
)
def test_an_invalid_order_is_refused_before_any_call(
    client: TestClient, neighbours: respx.MockRouter, change: dict[str, object]
) -> None:
    charge = neighbours.post(f"{PAY}/v1/charges")
    assert client.post("/orders", json={**ORDER, **change}).status_code == 422
    assert not charge.called


def test_an_unknown_order_is_404(client: TestClient) -> None:
    response = client.get("/orders/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "order_not_found"
