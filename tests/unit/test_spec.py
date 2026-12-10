"""The honesty check, without Docker: honest stubs pass, dishonest ones are refused, and a
request the real neighbour would refuse is reported."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from virtual_services import Neighbour, Spec, SpecViolationError, WireMock
from virtual_services.spec import body_of
from virtual_services.stubs import charge_declined, charge_succeeds, email_accepted, in_sequence

SPECS = Path(__file__).resolve().parents[2] / "specs"
PAYMENTS = Spec(SPECS / "payment-provider.yaml")
EMAIL = Spec(SPECS / "email-service.yaml")


class FakeWireMock(WireMock):
    def __init__(self, received: list[dict[str, Any]] | None = None) -> None:
        self.base_url = "http://fake"
        self.stubs: list[dict[str, Any]] = []
        self._received = received or []

    def stub(self, mapping: dict[str, Any]) -> str:
        self.stubs.append(mapping)
        return "id"

    def requests(self) -> list[dict[str, Any]]:
        return self._received


@pytest.mark.parametrize(
    ("spec", "mapping"),
    [
        (PAYMENTS, charge_succeeds(1250, "EUR")),
        (PAYMENTS, charge_declined()),
        (EMAIL, email_accepted()),
        (
            PAYMENTS,
            {
                "request": {"method": "POST", "url": "/v1/charges"},
                "response": {"fault": "CONNECTION_RESET_BY_PEER"},
            },
        ),
        (
            PAYMENTS,
            {
                "request": {"method": "POST", "urlPath": "/v1/charges"},
                "response": {"status": 503, "headers": {"Retry-After": "1"}},
            },
        ),
    ],
    ids=["charged", "declined", "email", "fault", "503-retry-after"],
)
def test_honest_stubs_reach_wiremock(spec: Spec, mapping: dict[str, Any]) -> None:
    wiremock = FakeWireMock()
    Neighbour(wiremock, spec).stub(mapping)
    assert wiremock.stubs == [mapping]


def _charged(**body: Any) -> dict[str, Any]:
    mapping = charge_succeeds(1250, "EUR")
    mapping["response"]["jsonBody"] = {**mapping["response"]["jsonBody"], **body}
    return mapping


@pytest.mark.parametrize(
    ("mapping", "reason"),
    [
        (_charged(fee_cents=30), "Additional properties"),
        (_charged(amount_cents="1250"), "is not of type 'integer'"),
        (_charged(status="paid"), "is not one of"),
        (
            {
                "request": {"method": "POST", "url": "/v1/charges"},
                "response": {"status": 200, "jsonBody": {}},
            },
            "never answers 200",
        ),
        (
            {"request": {"method": "GET", "url": "/v1/charges"}, "response": {"status": 200}},
            "is not in",
        ),
        (
            {
                "request": {"method": "POST", "url": "/v1/charges"},
                "response": {"status": 500, "jsonBody": {"x": 1}},
            },
            "has no body",
        ),
        (
            {
                "request": {"method": "POST", "url": "/v1/charges"},
                "response": {
                    "status": 201,
                    "headers": {"X-Debug": "1"},
                    "jsonBody": charge_succeeds(1, "EUR")["response"]["jsonBody"],
                },
            },
            "X-Debug",
        ),
    ],
    ids=[
        "extra-field",
        "wrong-type",
        "unknown-status-value",
        "undeclared-status",
        "undeclared-operation",
        "body-on-500",
        "undeclared-header",
    ],
)
def test_dishonest_stubs_are_refused(mapping: dict[str, Any], reason: str) -> None:
    wiremock = FakeWireMock()
    with pytest.raises(SpecViolationError, match=reason):
        Neighbour(wiremock, PAYMENTS).stub(mapping)
    assert wiremock.stubs == []


def test_a_stub_must_name_its_url() -> None:
    with pytest.raises(ValueError, match="url"):
        Neighbour(FakeWireMock(), PAYMENTS).stub(
            {"request": {"method": "POST", "urlPattern": "/v1/.*"}, "response": {"status": 201}}
        )


def recorded(body: str, headers: dict[str, str]) -> dict[str, Any]:
    return {
        "request": {"method": "POST", "url": "/v1/charges?x=1", "body": body, "headers": headers}
    }


def test_valid_requests_have_no_problems() -> None:
    body = '{"amount_cents": 1250, "currency": "EUR", "card_token": "t", "reference": "order-1"}'
    neighbour = Neighbour(FakeWireMock([recorded(body, {"Idempotency-Key": "order-1"})]), PAYMENTS)
    assert neighbour.request_problems() == []


def test_requests_the_provider_would_refuse_are_reported() -> None:
    received = [
        recorded('{"amount_cents": 0, "currency": "eur"}', {}),
        {"request": {"method": "DELETE", "url": "/v1/charges", "headers": {}}},
    ]
    problems = Neighbour(FakeWireMock(received), PAYMENTS).request_problems()
    assert any("Idempotency-Key is missing" in p for p in problems)
    assert any("amount_cents" in p for p in problems)
    assert any("'card_token' is a required property" in p for p in problems)
    assert any("DELETE /v1/charges is not in" in p for p in problems)


def test_bodies_are_read_as_json_when_they_are() -> None:
    assert body_of(None) is None
    assert body_of('{"a": 1}') == {"a": 1}
    assert body_of("plain") == "plain"


def test_a_spec_break_needs_a_reason() -> None:
    wiremock = FakeWireMock()
    broken = {"request": {"method": "POST", "url": "/v1/charges"}, "response": {"status": 299}}
    with pytest.raises(ValueError, match="reason"):
        Neighbour(wiremock, PAYMENTS).stub(broken, breaks_spec=" ")
    Neighbour(wiremock, PAYMENTS).stub(broken, breaks_spec="a provider that invents statuses")
    assert wiremock.stubs == [broken]


def test_sequences_chain_scenario_states() -> None:
    first, second, last = in_sequence(
        "s", {"method": "GET"}, [{"status": 1}, {"status": 2}, {"status": 3}]
    )
    assert (first["requiredScenarioState"], first["newScenarioState"]) == ("Started", "call 2")
    assert (second["requiredScenarioState"], second["newScenarioState"]) == ("call 2", "call 3")
    assert last["requiredScenarioState"] == "call 3"
    assert "newScenarioState" not in last
    with pytest.raises(ValueError, match="at least one"):
        in_sequence("s", {}, [])
