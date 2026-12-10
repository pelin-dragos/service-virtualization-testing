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

    def stub(self, mapping: Json, *, breaks_spec: str | None = None) -> str:
        """Adds the stub, unless its answer is one the real service could never give.

        A failure test sometimes needs exactly that (a broken body, for example). It then says
        why in ``breaks_spec``; there is no way to break the specification without a reason.
        """
        request, response = mapping["request"], mapping["response"]
        if breaks_spec is not None:
            if not breaks_spec.strip():
                raise ValueError("breaks_spec needs a reason")
        elif "fault" not in response:  # a broken connection has no status or body to check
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

    def stub_all(self, mappings: list[Json]) -> None:
        for mapping in mappings:
            self.stub(mapping)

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
