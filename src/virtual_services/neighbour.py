"""A virtual neighbour: a WireMock server that only accepts stubs its specification allows,
and can say whether everything it received fit that specification too."""

from __future__ import annotations

from typing import Any

from virtual_services.spec import Json, Spec, SpecViolationError, body_of
from virtual_services.wiremock import WireMock


def _url_of(request: Json) -> str:
    for key in ("url", "urlPath"):
        if key in request:
            return str(request[key])
    raise ValueError("a stub for a neighbour must match an exact url or urlPath")


class Neighbour:
    def __init__(self, wiremock: WireMock, spec: Spec) -> None:
        self.wiremock = wiremock
        self.spec = spec

    @property
    def base_url(self) -> str:
        return self.wiremock.base_url

    def stub(self, mapping: Json) -> str:
        """Adds the stub, unless its answer is one the real service could never give."""
        request, response = mapping["request"], mapping["response"]
        if "fault" not in response:  # a broken connection has no status or body to check
            problems = self.spec.response_problems(
                _url_of(request),
                request["method"],
                int(response.get("status", 200)),
                response.get("jsonBody"),
                dict(response.get("headers", {})),
            )
            if problems:
                raise SpecViolationError(f"stub rejected: {'; '.join(problems)}")
        return self.wiremock.stub(mapping)

    def received(self) -> list[Json]:
        return self.wiremock.requests()

    def request_problems(self) -> list[str]:
        """Every request received that the real service would have refused."""
        problems = []
        for entry in self.received():
            sent: dict[str, Any] = entry["request"]
            path = str(sent["url"]).split("?")[0]
            headers = {name: str(value) for name, value in sent.get("headers", {}).items()}
            for problem in self.spec.request_problems(
                path, sent["method"], body_of(sent.get("body")), headers
            ):
                problems.append(f"{sent['method']} {path}: {problem}")
        return problems

    def reset(self) -> None:
        self.wiremock.reset()
