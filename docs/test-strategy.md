# Test strategy

## What is at risk

Checkout takes money through a neighbour it does not control and sends e-mail through another.
The expensive failures are not "a neighbour is down" but what checkout does about it:

1. A customer charged twice (a retry with a new key, or a retry after a 500).
2. A customer charged and told the order failed, or told it was paid when it was not (a broken
   or mismatched answer trusted).
3. Checkout hanging, or hammering a neighbour that asked it to wait (no timeout, unbounded
   retries, `Retry-After` ignored).
4. A sale lost because of a side effect (the e-mail failing the order).
5. Green tests against a mock that no longer behaves like the neighbour.

## Levels

| Level | What | Tool | Where | Count |
|---|---|---|---|---|
| Unit | Retry rules, clients, outbox, API validation, spec checks | pytest, `respx` | `tests/unit` | 101 |
| Spike | WireMock itself: stub, delay, fault, scenario, clean-up | Testcontainers | `tests/spike` | 5 |
| Component | Checkout as a whole against two virtual neighbours over a real network | WireMock in Docker | `tests/component` | 25 |
| Planted defects | Each failure test can fail, for the right reason | `scripts/prove_defects.py` | `defects/` | 10 |

Unit tests decide logic; component tests decide anything that depends on the network (timeouts,
resets, slow and broken answers). A rule is tested at the lowest level that can show it, and the
component level shows the rules working together.

## What every component test checks

- The answer checkout gives (status, error code, order state).
- How many times each neighbour was called, read from WireMock's request journal.
- The idempotency key: one per order, the same on every attempt.
- That it ends in time (under 5 seconds with the test timeouts).
- After the test, automatically: no request reached a neighbour without a matching stub, and no
  request was one the real neighbour would refuse.

## Risks and the tests that cover them

| Risk | Scenarios | Planted defects |
|---|---|---|
| 1. Double charge | `503-twice-then-paid`, `reset-once-then-paid`, `500-not-retried` | D02, D03 |
| 2. Trusting a broken answer | `201-with-garbage`, `201-for-another-amount`, `empty-response`, `malformed-chunk` | D07 |
| 3. Hanging or hammering | `slow-every-time`, `503-every-time`, `Retry-After` 1 s and 60 s | D01, D04, D05, D06 |
| 4. Losing a sale to the e-mail | e-mail down, slow, reset, 500 | D08 |
| 5. A lying mock | specification checks on every stub and request | M01, M02 |

## Out of scope

Message queues, contract testing between our own services (project 6), load (project 4),
recording real third-party APIs, real payment or e-mail accounts, gRPC.
