# 0006. Component tests use shorter timeouts than production

**Context.** Production waits up to 2 seconds for an answer and retries three times, so a slow
neighbour costs checkout about 10 seconds. A suite with several slow cases would take minutes.

**Decision.** Component tests build the clients with a 0.5-second timeout; virtual delays are
1.5 seconds, three times the timeout, so a slow case is never close to the limit. The rules under
test (which failures are retried, how many times, with which key) are the same as production.

**Consequences.** The slowest case takes about 2.3 seconds. The production timeout values are
covered by unit tests, not by the component tests.
