"""Clients for the payment provider and the e-mail service. They turn every answer, good, bad
or malformed, into a result or one of three named errors; nothing else escapes."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

from checkout.resilience import NeighbourUnavailableError, RetryPolicy, Sleep, send_with_retries

TIMEOUT = httpx.Timeout(2.0, connect=1.0)


class CardDeclinedError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class PaymentUnavailableError(Exception):
    """No trustworthy answer from the payment provider: the order is not paid."""


class EmailUnavailableError(Exception):
    """The e-mail could not be handed over; it can be sent again later."""


@dataclass(frozen=True)
class Charge:
    id: str
    amount_cents: int
    currency: str


def _json_object(response: httpx.Response) -> dict[str, Any] | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


class PaymentClient:
    def __init__(
        self,
        base_url: str,
        *,
        policy: RetryPolicy | None = None,
        sleep: Sleep = time.sleep,
        timeout: httpx.Timeout = TIMEOUT,
        http: httpx.Client | None = None,
    ) -> None:
        self._http = http or httpx.Client(base_url=base_url, timeout=timeout)
        self._policy = policy or RetryPolicy()
        self._sleep = sleep

    def charge(
        self, *, idempotency_key: str, amount_cents: int, currency: str, card_token: str
    ) -> Charge:
        try:
            response = send_with_retries(
                self._http,
                "POST",
                "/v1/charges",
                policy=self._policy,
                sleep=self._sleep,
                headers={"Idempotency-Key": idempotency_key},
                json={
                    "amount_cents": amount_cents,
                    "currency": currency,
                    "card_token": card_token,
                    "reference": idempotency_key,
                },
            )
        except NeighbourUnavailableError as error:
            raise PaymentUnavailableError(str(error)) from error

        body = _json_object(response)
        if response.status_code == 402:
            code = (body or {}).get("error", {}).get("code", "card_declined")
            raise CardDeclinedError(str(code))
        if response.status_code != 201 or body is None:
            raise PaymentUnavailableError(f"payment provider answered {response.status_code}")
        try:
            charge = Charge(
                id=str(body["id"]),
                amount_cents=int(body["amount_cents"]),
                currency=str(body["currency"]),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise PaymentUnavailableError(f"malformed charge: {body!r}") from error
        if body.get("status") != "succeeded" or (charge.amount_cents, charge.currency) != (
            amount_cents,
            currency,
        ):
            raise PaymentUnavailableError(f"charge does not match the order: {body!r}")
        return charge


class EmailClient:
    def __init__(
        self,
        base_url: str,
        *,
        policy: RetryPolicy | None = None,
        sleep: Sleep = time.sleep,
        timeout: httpx.Timeout = TIMEOUT,
        http: httpx.Client | None = None,
    ) -> None:
        self._http = http or httpx.Client(base_url=base_url, timeout=timeout)
        self._policy = policy or RetryPolicy(attempts=2)
        self._sleep = sleep

    def send(self, *, to: str, subject: str, text: str) -> str:
        try:
            response = send_with_retries(
                self._http,
                "POST",
                "/v1/messages",
                policy=self._policy,
                sleep=self._sleep,
                json={"to": to, "subject": subject, "text": text},
            )
        except NeighbourUnavailableError as error:
            raise EmailUnavailableError(str(error)) from error
        body = _json_object(response)
        if response.status_code != 202 or body is None or "id" not in body:
            raise EmailUnavailableError(f"e-mail service answered {response.status_code}")
        return str(body["id"])
