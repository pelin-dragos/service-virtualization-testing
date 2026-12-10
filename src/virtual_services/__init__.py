"""Virtual neighbours for the checkout service: WireMock in Docker and a small admin client."""

from virtual_services.wiremock import WIREMOCK_IMAGE, WireMock, wiremock_container

__all__ = ["WIREMOCK_IMAGE", "WireMock", "wiremock_container"]
