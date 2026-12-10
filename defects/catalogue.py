"""Planted defects: one small change each to checkout's resilience code or to a neighbour's
specification, and the tests that must fail when it is planted.

A failure test that has never failed proves nothing. ``scripts/prove_defects.py`` plants each
defect in turn, runs the tests named for it, and requires every one of them to fail, with the
reason given when there is one; it then puts the code back and checks the same tests pass.
"""

from __future__ import annotations

from dataclasses import dataclass

PAYMENTS = "tests/component/test_payment_failures.py::test_checkout_answers_each_payment_failure"
EMAILS = (
    "tests/component/test_email_failures.py::test_the_order_is_paid_whatever_the_email_service_does"
)


@dataclass(frozen=True)
class Defect:
    id: str
    what: str
    file: str
    find: str  # must occur exactly once in ``file``
    replace: str
    caught_by: tuple[str, ...]  # pytest node ids that must fail
    reason: str = ""  # text every failure must contain, when the cause matters


CATALOGUE = (
    Defect(
        "D01",
        "No timeout on calls to a neighbour",
        "src/checkout/resilience.py",
        "response = http.request(method, url, **request)",
        "response = http.request(method, url, timeout=None, **request)",
        (f"{PAYMENTS}[slow-every-time]", f"{PAYMENTS}[slow-once-then-fast]", f"{EMAILS}[slow]"),
    ),
    Defect(
        "D02",
        "A 500 is retried, so a charge that may have gone through is sent again",
        "src/checkout/resilience.py",
        "RETRYABLE_STATUS = frozenset({429, 502, 503, 504})",
        "RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})",
        (f"{PAYMENTS}[500-not-retried]", f"{EMAILS}[500-not-retried]"),
    ),
    Defect(
        "D03",
        "Every attempt carries a new idempotency key",
        "src/checkout/resilience.py",
        "response = http.request(method, url, **request)",
        'response = http.request(method, url, **({**request, "headers": '
        '{"Idempotency-Key": f"order-{attempt}"}} if "headers" in request else request))',
        (f"{PAYMENTS}[503-twice-then-paid]", f"{PAYMENTS}[reset-once-then-paid]"),
        reason="same idempotency key",
    ),
    Defect(
        "D04",
        "Retry-After is ignored",
        "src/checkout/resilience.py",
        "wait = retry_after_seconds(response)",
        "wait = None",
        (
            "tests/component/test_payment_failures.py::test_retry_after_is_waited_for",
            "tests/component/test_payment_failures.py::test_a_long_retry_after_gives_up_at_once",
            "tests/component/test_email_failures.py::test_email_rate_limit_is_waited_for",
        ),
    ),
    Defect(
        "D05",
        "Retries without a bound: ten attempts instead of three",
        "src/checkout/resilience.py",
        "attempts: int = 3",
        "attempts: int = 10",
        (f"{PAYMENTS}[slow-every-time]", f"{PAYMENTS}[503-every-time]"),
    ),
    Defect(
        "D06",
        "A dropped connection is not retried",
        "src/checkout/resilience.py",
        "except httpx.TransportError as error:",
        "except httpx.TimeoutException as error:",
        (f"{PAYMENTS}[reset-once-then-paid]", f"{EMAILS}[connection-reset]"),
    ),
    Defect(
        "D07",
        "A charge for another amount is trusted",
        "src/checkout/neighbours.py",
        'if body.get("status") != "succeeded" or (',
        'if body.get("status") != "succeeded" and (',
        (f"{PAYMENTS}[201-for-another-amount]",),
    ),
    Defect(
        "D08",
        "A failed e-mail fails the order",
        "src/checkout/app.py",
        "        except EmailUnavailableError:\n            outbox.add(message)",
        "        except EmailUnavailableError:\n"
        '            return error(503, "email_unavailable", "planted defect")',
        (
            "tests/component/test_email_down.py::test_an_order_sells_while_email_is_down_and_is_confirmed_later",
            f"{EMAILS}[slow]",
            f"{EMAILS}[connection-reset]",
        ),
    ),
    # Mock drift: the neighbour changes and the virtual service is not updated.
    Defect(
        "M01",
        "Drift: the provider renames amount_cents to amount in its answer",
        "specs/payment-provider.yaml",
        "      required: [id, status, amount_cents, currency]",
        "      required: [id, status, amount, currency]",
        (
            "tests/component/test_happy_paths.py::test_a_paid_order_is_charged_once_and_confirmed",
            "tests/component/test_happy_paths.py::test_each_order_has_its_own_idempotency_key",
        ),
        reason="stub rejected",
    ),
    Defect(
        "M02",
        "Drift: the provider starts requiring a customer_id in each charge",
        "specs/payment-provider.yaml",
        "      required: [amount_cents, currency, card_token, reference]",
        "      required: [amount_cents, currency, card_token, reference, customer_id]",
        (
            "tests/component/test_happy_paths.py::test_a_paid_order_is_charged_once_and_confirmed",
            "tests/component/test_happy_paths.py::test_a_declined_card_sends_no_email",
        ),
        reason="invalid request sent",
    ),
)
