from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx

from checkout.neighbours import (
    CardDeclinedError,
    Charge,
    EmailClient,
    EmailUnavailableError,
    PaymentClient,
    PaymentUnavailableError,
)
from checkout.resilience import RetryPolicy

PAY = "http://pay"
MAIL = "http://mail"
FAST = RetryPolicy(attempts=2)
CHARGED = {"id": "ch_1", "status": "succeeded", "amount_cents": 1250, "currency": "EUR"}


class Answer(httpx.Response):
    """A response that prints its body: test reports name a parameter by how it prints, and
    ``httpx.Response`` prints only its status, so different cases would look like one."""

    def __repr__(self) -> str:
        return f"<Response {self.status_code} {self.content.decode(errors='replace')!r}>"


def charge() -> Charge:
    client = PaymentClient(PAY, policy=FAST, sleep=lambda _: None)
    return client.charge(
        idempotency_key="order-1", amount_cents=1250, currency="EUR", card_token="tok_visa"
    )


@respx.mock
def test_a_charge_sends_the_key_and_the_order() -> None:
    route = respx.post(f"{PAY}/v1/charges").mock(return_value=httpx.Response(201, json=CHARGED))
    assert charge() == Charge("ch_1", 1250, "EUR")
    sent = route.calls[0].request
    assert sent.headers["Idempotency-Key"] == "order-1"
    assert sent.read() == (
        b'{"amount_cents":1250,"currency":"EUR","card_token":"tok_visa","reference":"order-1"}'
    )


@respx.mock
def test_a_declined_card_says_why() -> None:
    respx.post(f"{PAY}/v1/charges").mock(
        return_value=httpx.Response(
            402, json={"error": {"code": "insufficient_funds", "message": "no"}}
        )
    )
    with pytest.raises(CardDeclinedError) as declined:
        charge()
    assert declined.value.reason == "insufficient_funds"


@respx.mock
def test_a_decline_without_a_body_is_still_a_decline() -> None:
    respx.post(f"{PAY}/v1/charges").mock(return_value=httpx.Response(402, text="no"))
    with pytest.raises(CardDeclinedError, match="card_declined"):
        charge()


@respx.mock
@pytest.mark.parametrize(
    "answer",
    [
        Answer(500),
        Answer(400, json={"error": {"code": "invalid_request", "message": "x"}}),
        Answer(201, text="<html>oops</html>"),
        Answer(201, json=["not", "an", "object"]),
        Answer(201, json={"status": "succeeded"}),
        Answer(201, json={**CHARGED, "amount_cents": "lots"}),
        Answer(201, json={**CHARGED, "status": "pending"}),
        Answer(201, json={**CHARGED, "amount_cents": 99}),
        Answer(201, json={**CHARGED, "currency": "USD"}),
    ],
    ids=[
        "500",
        "400",
        "html",
        "array",
        "missing-fields",
        "wrong-type",
        "not-succeeded",
        "other-amount",
        "other-currency",
    ],
)
def test_anything_untrustworthy_means_not_paid(answer: httpx.Response) -> None:
    respx.post(f"{PAY}/v1/charges").mock(return_value=answer)
    with pytest.raises(PaymentUnavailableError):
        charge()


@respx.mock
def test_a_provider_that_never_answers_means_not_paid() -> None:
    route = respx.post(f"{PAY}/v1/charges").mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(PaymentUnavailableError):
        charge()
    assert route.call_count == 2


def send_email() -> str:
    return EmailClient(MAIL, policy=FAST, sleep=lambda _: None).send(
        to="ana@example.com", subject="Hi", text="Body"
    )


@respx.mock
def test_an_email_is_accepted() -> None:
    route = respx.post(f"{MAIL}/v1/messages").mock(
        return_value=httpx.Response(202, json={"id": "msg_1", "status": "queued"})
    )
    assert send_email() == "msg_1"
    assert route.calls[0].request.read() == b'{"to":"ana@example.com","subject":"Hi","text":"Body"}'


@respx.mock
@pytest.mark.parametrize(
    "answer",
    [
        Answer(500),
        Answer(202, text="ok"),
        Answer(202, json={"status": "queued"}),
        httpx.ConnectError("down"),
    ],
    ids=["500", "not-json", "no-id", "down"],
)
def test_an_email_that_is_not_accepted_is_reported(answer: Any) -> None:
    route = respx.post(f"{MAIL}/v1/messages")
    if isinstance(answer, Exception):
        route.mock(side_effect=answer)
    else:
        route.mock(return_value=answer)
    with pytest.raises(EmailUnavailableError):
        send_email()
