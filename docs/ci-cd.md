# CI/CD

One workflow, `.github/workflows/ci.yml`, for pull requests, merges to `main`, a nightly run
(05:41 UTC) and manual runs.

| Job | What | Typical time |
|---|---|---|
| Lint and type-check | Ruff, Ruff format, mypy strict | 17 s |
| Tests (Python 3.12, 3.13, 3.14) | every test with the 95% coverage gate, then: no WireMock container left | about 50 s each |
| Planted defects | control run, each defect planted and caught, then `git diff --exit-code` | about 2 min |
| Publish report | on `main` and nightly only: Allure and the scenario page to `gh-pages` | about 1 min |

Docker is part of GitHub's Ubuntu runners; Testcontainers starts WireMock in each job and removes
it. No account, no token, no data leaves GitHub.

## Protections

- Actions pinned by commit SHA; Dependabot proposes updates weekly, a week after release.
- `contents: read` for every job; only the publishing job may write, and only to `gh-pages`.
- The Allure command line is checked by SHA-256 before it is unpacked.
- Ruleset `protect-main` (`.github/rulesets/protect-main.json`): changes only through pull
  requests, linear history, no force pushes or deletion, and the lint, three test and
  planted-defect checks must pass on an up-to-date branch.
- Repository: squash merges only, branches deleted after merge, Dependabot security alerts.

## The report

- [Allure](https://pelin-dragos.github.io/service-virtualization-testing/), with the trend kept
  between runs.
- [Scenario page](https://pelin-dragos.github.io/service-virtualization-testing/scenarios/),
  written by `scripts/scenario_page.py` from the JUnit report of the Python 3.14 run and the
  planted-defect results.
