# service-virtualization-testing

[![CI](https://github.com/pelin-dragos/service-virtualization-testing/actions/workflows/ci.yml/badge.svg)](https://github.com/pelin-dragos/service-virtualization-testing/actions/workflows/ci.yml)

**Reports:** [test results](https://pelin-dragos.github.io/service-virtualization-testing/) · [scenarios and planted defects](https://pelin-dragos.github.io/service-virtualization-testing/scenarios/)

A checkout service has two neighbours it does not control: a payment provider and an e-mail
service. Both are replaced by virtual services (WireMock in Docker), so every way they fail
(slow, down, a dropped connection, a broken answer, a rate limit) can be produced on demand, the
same way every time, without any real account. Two rules keep the tests honest:

- **The tests are tested.** 8 resilience defects are planted in checkout one at a time, and each
  must be caught by the tests named for it beforehand. 10 of 10 are caught, counting two drifts.
- **A virtual service must not lie.** Every stub is checked against the neighbour's OpenAPI file
  before WireMock gets it, and every request checkout sends is checked after each test. When the
  provider's specification changes, the stubs that no longer fit are refused.

All data is synthetic. The neighbours are fictional and only ever exist as virtual services.

## What it shows

- **25 failure scenarios over a real network**: 16 for the payment provider, 6 for the e-mail
  service, 3 where both work. Timeouts, connection resets, empty and malformed answers, 429 with
  `Retry-After`, "fails twice, then succeeds" ([scenario page](https://pelin-dragos.github.io/service-virtualization-testing/scenarios/)).
- **Retries that never charge twice**: only safe failures are retried, always with the same
  idempotency key, a bounded number of times; a 500 is never retried, because the charge may
  have gone through.
- **A best-effort side effect**: when the e-mail service is down the order still sells, and the
  confirmation waits in an outbox.
- **Mocks checked against specifications**: a stub that answers with a field, status or header
  the real service does not have is refused, unless the test states why
  ([decision](docs/adr/0004-stubs-checked-against-specifications.md)).
- **Planted defects, proven both ways**: a control run first (the named tests pass), then each
  defect alone (the named tests fail, for the stated reason)
  ([catalogue](docs/planted-defects.md)).

## Run it

Needs Docker and [uv](https://docs.astral.sh/uv/).

```
uv run python scripts/run_all.py
```

Lint, types, every test with the coverage gate, then the planted-defect proof. About three
minutes. The exit code is not zero if any step fails.

| Command | Effect |
|---|---|
| `uv run pytest -m "not docker"` | unit tests only, no Docker, about 2 seconds |
| `uv run pytest tests/component` | the 25 scenarios against WireMock, about 20 seconds |
| `uv run python scripts/prove_defects.py D03 M01` | prove chosen defects only |
| `scripts/run_all.py --fast` | everything except the planted-defect proof, about 40 seconds |

### Try checkout by hand

```
docker compose up -d --wait
uv run python -m checkout
```

Checkout listens on `127.0.0.1:8000` (API documentation at `/docs`) and calls the two virtual
neighbours on ports 8081 and 8082. Order 1250 EUR: card `tok_visa` is paid (201),
`tok_declined` is declined (402), `tok_provider_down` meets a provider that is down and answers
503 after two waits of one second. Stop with `docker compose down`.

## How it works

```
tests ──> checkout (FastAPI) ──HTTP──> payment provider   (WireMock in Docker)
                              └─HTTP──> e-mail service     (WireMock in Docker)
   └── Neighbour: stubs checked against specs/*.yaml, then sent to WireMock's admin API;
       after each test, every request received is checked against the same specification
```

| Part | Where |
|---|---|
| Checkout: `POST /orders`, `GET /orders/{id}` | `src/checkout/app.py` |
| Retry rules (timeouts, which failures, `Retry-After`, backoff) | `src/checkout/resilience.py` |
| Payment and e-mail clients: every answer becomes a result or a named error | `src/checkout/neighbours.py` |
| Outbox for e-mails that could not be sent | `src/checkout/outbox.py` |
| Neighbours' specifications (OpenAPI 3.1) | `specs/` |
| WireMock admin client and container | `src/virtual_services/wiremock.py` |
| Specification checks for stubs and requests | `src/virtual_services/spec.py`, `neighbour.py` |
| Ready-made stubs and "one answer per call" sequences | `src/virtual_services/stubs.py` |
| Planted defects and the proof | `defects/catalogue.py`, `scripts/prove_defects.py` |

### Two levels of mocking

- **In the process** (`respx`, `tests/unit`): the client and retry logic, 101 tests in about 2
  seconds. Fast, but it cannot show a real timeout or a dropped connection.
- **Over a real network** (WireMock, `tests/component`): checkout as a whole, 25 scenarios in
  about 20 seconds. Slow answers, resets and broken responses behave as they do in production.

Use the first for logic, the second for anything that depends on the network
([decision](docs/adr/0003-two-levels-of-mocking.md)).

## Documents

- [Test strategy](docs/test-strategy.md): what is tested at which level, and what is not
- [Planted defects](docs/planted-defects.md): the catalogue and its last result
- [Metrics](docs/metrics.md): run times, scenarios per neighbour, defects caught, flaky rate
- [CI/CD](docs/ci-cd.md): the workflow, the report, the protections
- Decisions: [WireMock and an own admin client](docs/adr/0001-wiremock-and-own-admin-client.md) ·
  [Testcontainers per session](docs/adr/0002-testcontainers-per-session.md) ·
  [two levels of mocking](docs/adr/0003-two-levels-of-mocking.md) ·
  [stubs checked against specifications](docs/adr/0004-stubs-checked-against-specifications.md) ·
  [planted defects as text changes](docs/adr/0005-planted-defects-as-text-changes.md) ·
  [scaled timeouts in component tests](docs/adr/0006-scaled-timeouts.md) ·
  [no recording of real APIs](docs/adr/0007-no-recording.md)

## Limits, stated

- The neighbours are fictional, so the specifications are ours. With a real provider, the
  specification would come from the provider, and a drift would be found by updating it.
- A customer who sends the same order twice gets two orders: checkout's own API has no
  idempotency key. Only the calls checkout makes are protected.
- The outbox lives in memory and is flushed by hand (`Outbox.flush`). A real service would keep
  it in its database and flush it on a schedule.
- The WireMock image is pinned by digest in Python code, which Dependabot cannot read; it is
  updated by hand, in `src/virtual_services/wiremock.py` and `compose.yaml` together (a test
  checks they match).
- Alternatives not used: MockServer (similar features), recording a real API with WireMock (it
  would bring real data into the repository).

## Licence

[MIT](LICENSE)
