# 0003. Two levels of mocking, each where it belongs

**Context.** An HTTP mock inside the process (`respx`) is fast and precise, but nothing travels
over a socket: a "timeout" is an exception the mock raises, not a slow server. A virtual service
over a real network shows the real behaviour, at the cost of Docker and seconds per test.

**Decision.** `respx` for the unit tests of the retry rules and the clients; WireMock for the
component tests of checkout as a whole, and for anything whose truth depends on the network.

**Consequences.** 101 tests run in about 2 seconds without Docker, so the logic is quick to
change. The 25 component tests confirm it holds over a real network; some cases appear at both
levels on purpose.
