"""The admin client, against a fake transport: no Docker needed."""

from __future__ import annotations

import json

import httpx
import pytest

from virtual_services import WireMock


def client(handler: httpx.MockTransport) -> WireMock:
    return WireMock(
        "http://wiremock/", http=httpx.Client(base_url="http://wiremock", transport=handler)
    )


def test_stub_posts_the_mapping_and_returns_its_id() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201, json={"id": "abc"})

    assert client(httpx.MockTransport(handle)).stub({"request": {"method": "GET"}}) == "abc"
    assert (seen[0].method, seen[0].url.path) == ("POST", "/__admin/mappings")
    assert json.loads(seen[0].content) == {"request": {"method": "GET"}}


def test_count_and_unmatched_read_the_answers() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/__admin/requests/count":
            return httpx.Response(200, json={"count": 3})
        return httpx.Response(200, json={"requests": [{"url": "/x"}]})

    wiremock = client(httpx.MockTransport(handle))
    assert wiremock.count({"method": "POST"}) == 3
    assert wiremock.unmatched() == [{"url": "/x"}]


def test_reset_and_errors() -> None:
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(500 if request.url.path.endswith("mappings") else 200)

    wiremock = client(httpx.MockTransport(handle))
    wiremock.reset()
    with pytest.raises(httpx.HTTPStatusError):
        wiremock.stub({})
    wiremock.close()
    assert calls == ["/__admin/reset", "/__admin/mappings"]


def test_base_url_loses_its_trailing_slash() -> None:
    assert WireMock("http://wiremock:8080/").base_url == "http://wiremock:8080"
