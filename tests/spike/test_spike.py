"""Stage-1 spike: a real WireMock in Docker, started and removed by Testcontainers."""

from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest

from virtual_services import WireMock, wiremock_container

pytestmark = pytest.mark.docker

CHARGE = {"method": "POST", "url": "/v1/charges"}


@pytest.fixture(scope="module")
def wiremock() -> Iterator[WireMock]:
    with wiremock_container() as server:
        yield server


@pytest.fixture(autouse=True)
def clean(wiremock: WireMock) -> None:
    wiremock.reset()


def test_a_stub_answers_and_the_request_is_verified(wiremock: WireMock) -> None:
    wiremock.stub(
        {
            "request": {**CHARGE, "headers": {"Idempotency-Key": {"equalTo": "order-1"}}},
            "response": {"status": 201, "jsonBody": {"id": "ch_1", "status": "paid"}},
        }
    )

    response = httpx.post(
        f"{wiremock.base_url}/v1/charges", headers={"Idempotency-Key": "order-1"}, json={}
    )

    assert response.status_code == 201
    assert response.json()["status"] == "paid"
    assert wiremock.count({**CHARGE, "headers": {"Idempotency-Key": {"equalTo": "order-1"}}}) == 1
    assert wiremock.unmatched() == []


def test_a_slow_neighbour_hits_the_client_timeout(wiremock: WireMock) -> None:
    # The delay is four times the timeout, so the result does not depend on machine speed.
    wiremock.stub({"request": CHARGE, "response": {"status": 201, "fixedDelayMilliseconds": 2000}})

    with pytest.raises(httpx.ReadTimeout):
        httpx.post(f"{wiremock.base_url}/v1/charges", json={}, timeout=0.5)

    assert wiremock.count(CHARGE) == 1


def test_a_connection_reset_is_a_transport_error(wiremock: WireMock) -> None:
    wiremock.stub({"request": CHARGE, "response": {"fault": "CONNECTION_RESET_BY_PEER"}})

    with pytest.raises(httpx.TransportError):
        httpx.post(f"{wiremock.base_url}/v1/charges", json={})


def test_a_scenario_fails_once_then_succeeds(wiremock: WireMock) -> None:
    for state, next_state, status in [("Started", "recovered", 503), ("recovered", None, 201)]:
        mapping = {
            "scenarioName": "flaky provider",
            "requiredScenarioState": state,
            "request": CHARGE,
            "response": {"status": status},
        }
        if next_state:
            mapping["newScenarioState"] = next_state
        wiremock.stub(mapping)

    statuses = [
        httpx.post(f"{wiremock.base_url}/v1/charges", json={}).status_code for _ in range(3)
    ]

    assert statuses == [503, 201, 201]


def test_the_container_is_removed_afterwards() -> None:
    with wiremock_container() as server:
        url = f"{server.base_url}/__admin/health"
        assert httpx.get(url).status_code == 200
    with pytest.raises(httpx.TransportError):
        httpx.get(url, timeout=2)
