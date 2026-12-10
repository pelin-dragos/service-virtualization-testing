# 0007. No recording of real APIs

**Context.** WireMock can stand in front of a real service, record its answers and replay them.
It is a quick way to get realistic stubs.

**Decision.** Not used. The neighbours are fictional, and recording a real third party would
bring its data (and possibly personal data or tokens) into the repository.

**Consequences.** Every stub is written by hand and checked against the specification. With a
real neighbour, recording would be worth it only in a sandbox account, with the recordings
cleaned and reviewed before they are committed.
