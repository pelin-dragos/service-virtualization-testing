"""Ready-made stubs for the two virtual neighbours. Each returns a WireMock mapping; the
neighbour checks it against the specification before WireMock gets it."""

from __future__ import annotations

from typing import Any

from virtual_services.spec import Json

CHARGES = "/v1/charges"
MESSAGES = "/v1/messages"


def _charge_request(**extra: Any) -> Json:
    return {
        "method": "POST",
        "url": CHARGES,
        "headers": {"Idempotency-Key": {"matches": "order-[0-9a-z]+"}},
        **extra,
    }


def charge_succeeds(amount_cents: int, currency: str, charge_id: str = "ch_1") -> Json:
    """Charges exactly this amount; any other amount matches no stub and shows as unmatched."""
    return {
        "request": _charge_request(
            bodyPatterns=[
                {"matchesJsonPath": f"$[?(@.amount_cents == {amount_cents})]"},
                {"matchesJsonPath": f"$[?(@.currency == '{currency}')]"},
            ]
        ),
        "response": {
            "status": 201,
            "jsonBody": {
                "id": charge_id,
                "status": "succeeded",
                "amount_cents": amount_cents,
                "currency": currency,
            },
        },
    }


def charge_declined(code: str = "card_declined") -> Json:
    return {
        "request": _charge_request(),
        "response": {
            "status": 402,
            "jsonBody": {"error": {"code": code, "message": "The card was declined."}},
        },
    }


def email_accepted(message_id: str = "msg_1") -> Json:
    return {
        "request": {"method": "POST", "url": MESSAGES},
        "response": {"status": 202, "jsonBody": {"id": message_id, "status": "queued"}},
    }
