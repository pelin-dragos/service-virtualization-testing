# 0001. WireMock, driven by our own small admin client

**Context.** The neighbours need fault injection (delays, resets, broken answers), stateful
scenarios and request verification. WireMock and MockServer both have these. WireMock is more
widely used. Its Python package (`wiremock` 2.7.0) has a Testcontainers module, but that module
declares support only for Testcontainers below 4 and the Docker SDK below 7.

**Decision.** WireMock 3.13.2 (the newest stable; 4.x is still beta), its official image pinned
by digest. Instead of the Python package, a client of about 50 lines on `httpx` with the five
admin calls the tests need: stub, count, unmatched, requests, reset.

**Consequences.** Current Testcontainers and Docker SDK, and nothing hidden. The price: admin API
changes in a new WireMock major are ours to follow, and the image is updated by hand because
Dependabot cannot read a digest in Python code.
