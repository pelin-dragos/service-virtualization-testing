# Metrics

Measured 2026-12-10 on a Windows 11 laptop with Docker Desktop (local) and on GitHub's Ubuntu
runners (CI run 48609596924). Times are wall-clock as reported by pytest.

## Run time by level

| Level | Tests | Local | CI (Ubuntu) |
|---|---|---|---|
| Unit (`-m "not docker"`, no Docker) | 101 | 2.2 s | not run alone |
| Spike (WireMock itself) | 5 | 5.3 s | not run alone |
| Component (25 scenarios, two WireMock containers) | 25 | 19.7-20.1 s | not run alone |
| Whole suite with coverage | 131 | about 28 s | 25.6-30.3 s per Python |
| Planted-defect proof (control run and 10 defects) | 17 named | about 2 min 20 s | 118 s |

A unit test costs about 20 ms; a component scenario about 0.8 s, most of it in the cases that
wait on purpose (a slow neighbour, `Retry-After`). The containers start once per session, about
3 seconds.

## Scenarios per neighbour

| Neighbour | Scenarios |
|---|---|
| Payment provider | 16 (14 failure cases, `Retry-After` waited for, `Retry-After` too long) |
| E-mail service | 6 (5 failure cases, e-mail down then sent from the outbox) |
| Both working | 3 |

## Planted defects

10 planted, 10 caught: 8 resilience defects in checkout and 2 drifts of the payment provider's
specification. Control run: 17 of 17 named tests pass on unchanged code. The runner was also
checked against a miss: a defect no component test can see is reported "not caught", and one
caught for the wrong reason is reported as such. Details: [planted-defects.md](planted-defects.md).

## Flaky rate

0 of 375 component test runs failed: 10 consecutive runs of the 25 scenarios on 2026-12-10
(19.7-20.1 s each, spread 0.4 s), plus the 5 consecutive runs of stage 4. On CI, 4 runs of the
suite (three Pythons and the proof's control run), all green. No retries or reruns are
configured, so a flaky test would show as a failure.

## Coverage

100% of lines in `src/` (367 statements), gate at 95%.
