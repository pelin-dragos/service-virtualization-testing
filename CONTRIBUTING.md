# Contributing

1. Create a branch; `main` only changes through pull requests.
2. `uv sync`, then `uv run pre-commit install`.
3. Run `uv run python scripts/run_all.py` before opening the pull request (needs Docker).

## Adding a failure scenario

Add a case to the table in `tests/component/test_payment_failures.py` or
`tests/component/test_email_failures.py`, or a new test with a one-line docstring that says what
checkout must do (the scenario page shows it). Stubs go through a `Neighbour`, so they must fit
the specification in `specs/`; a stub that breaks it on purpose says why with `breaks_spec`.

## Adding a resilience rule

Add a planted defect to `defects/catalogue.py` that breaks the rule, with the tests that must
catch it, and run `uv run python scripts/prove_defects.py <id>`. Then regenerate the catalogue
page with `uv run python scripts/prove_defects.py --report docs` and delete `docs/planted-defects.json`.

## Changing a neighbour's specification

Say in the pull request what the real neighbour changed. Stubs that no longer fit will be
refused; update them, do not loosen the check.

Commit messages follow Conventional Commits.
