"""Two virtual neighbours in Docker for the whole session, cleaned before each test, and a
check after each test that checkout sent only what the real neighbours would accept."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from checkout.app import create_app
from checkout.neighbours import EmailClient, PaymentClient
from checkout.outbox import Outbox
from virtual_services import Neighbour, Spec, wiremock_container

SPECS = Path(__file__).resolve().parents[2] / "specs"

# The production timeouts (1 s to connect, 2 s to read) scaled down so slow-neighbour tests stay
# quick. The rules under test do not change; the virtual delays are three times this timeout.
TEST_TIMEOUT = httpx.Timeout(0.5)


@pytest.fixture(scope="session")
def payment_provider() -> Iterator[Neighbour]:
    with wiremock_container() as server:
        yield Neighbour(server, Spec(SPECS / "payment-provider.yaml"))


@pytest.fixture(scope="session")
def email_service() -> Iterator[Neighbour]:
    with wiremock_container() as server:
        yield Neighbour(server, Spec(SPECS / "email-service.yaml"))


@pytest.fixture(autouse=True)
def honest_traffic(payment_provider: Neighbour, email_service: Neighbour) -> Iterator[None]:
    payment_provider.reset()
    email_service.reset()
    yield
    for neighbour in (payment_provider, email_service):
        assert neighbour.wiremock.unmatched() == [], f"{neighbour.spec.name}: a request hit no stub"
        assert neighbour.request_problems() == [], f"{neighbour.spec.name}: invalid request sent"


@pytest.fixture
def outbox() -> Outbox:
    return Outbox()


@pytest.fixture
def checkout(payment_provider: Neighbour, email_service: Neighbour, outbox: Outbox) -> TestClient:
    app = create_app(
        PaymentClient(payment_provider.base_url, timeout=TEST_TIMEOUT),
        EmailClient(email_service.base_url, timeout=TEST_TIMEOUT),
        outbox=outbox,
    )
    return TestClient(app)


@pytest.fixture
def order() -> dict[str, object]:
    return {
        "email": "ana@example.com",
        "amount_cents": 1250,
        "currency": "EUR",
        "card_token": "tok_visa",
    }
