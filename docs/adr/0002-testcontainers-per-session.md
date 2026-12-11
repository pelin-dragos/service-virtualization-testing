# 0002. One WireMock container per neighbour, per test session

**Context.** Starting a container takes about three seconds. A container per test would make the
25 component tests take minutes; one container shared by both neighbours would mix their
stubs and request journals.

**Decision.** Testcontainers starts one container for each neighbour when the first component
test needs it, and removes both at the end of the session. Before each test both are reset
(stubs, scenarios, journal).

**Consequences.** The component suite takes about 20 seconds. Tests stay independent because of
the reset, not because of fresh containers; they cannot run in parallel against the same
containers. A Compose file starts the same two neighbours for running checkout by hand.
