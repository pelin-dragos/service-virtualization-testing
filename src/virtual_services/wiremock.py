"""A small client for the WireMock admin API, and a WireMock server started with Testcontainers.

The admin API is plain JSON over HTTP, so a few methods on ``httpx`` cover what the tests need.
The official Python package was not used: its Testcontainers module supports Testcontainers
below version 4 only.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import HttpWaitStrategy

# WireMock 3.13.2 (third image build), pinned by the digest of its multi-platform index.
# 4.x exists only as a beta.
WIREMOCK_IMAGE = (
    "wiremock/wiremock:3.13.2-3"
    "@sha256:0d4ecb3e4dc8213fd7a4d37d6a78f6e6b553a6d2e15bd51b0999781282ac61b3"
)
WIREMOCK_PORT = 8080

Json = dict[str, Any]


class WireMock:
    def __init__(self, base_url: str, *, http: httpx.Client | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._http = http or httpx.Client(base_url=self.base_url, timeout=10)

    def stub(self, mapping: Json) -> str:
        """Adds a stub mapping and returns its id."""
        response = self._http.post("/__admin/mappings", json=mapping)
        response.raise_for_status()
        return str(response.json()["id"])

    def count(self, request_pattern: Json) -> int:
        """How many received requests match the pattern."""
        response = self._http.post("/__admin/requests/count", json=request_pattern)
        response.raise_for_status()
        return int(response.json()["count"])

    def unmatched(self) -> list[Json]:
        """Requests that no stub matched: usually a sign that a test or the service is wrong."""
        response = self._http.get("/__admin/requests/unmatched")
        response.raise_for_status()
        requests: list[Json] = response.json()["requests"]
        return requests

    def requests(self) -> list[Json]:
        """Every request received since the last reset, oldest first."""
        response = self._http.get("/__admin/requests")
        response.raise_for_status()
        entries: list[Json] = response.json()["requests"]
        return list(reversed(entries))  # WireMock lists the newest first

    def reset(self) -> None:
        """Removes every stub, scenario state and recorded request."""
        self._http.post("/__admin/reset").raise_for_status()

    def close(self) -> None:
        self._http.close()


@contextmanager
def wiremock_container(image: str = WIREMOCK_IMAGE) -> Iterator[WireMock]:
    """Starts WireMock in Docker, waits until it is healthy, yields a client, then removes it."""
    container = (
        DockerContainer(image)
        .with_exposed_ports(WIREMOCK_PORT)
        .with_command("--disable-banner")
        .waiting_for(HttpWaitStrategy(WIREMOCK_PORT, "/__admin/health").for_status_code(200))
    )
    with container:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(WIREMOCK_PORT)
        wiremock = WireMock(f"http://{host}:{port}")
        try:
            yield wiremock
        finally:
            wiremock.close()
