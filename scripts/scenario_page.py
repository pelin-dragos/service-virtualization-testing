"""Writes the scenario page: for each neighbour and each way it fails, what checkout must do and
whether it did, then the planted defects and what caught them.

    uv run python scripts/scenario_page.py JUNIT_XML DEFECTS_JSON OUT_HTML

``JUNIT_XML`` is pytest's ``--junitxml`` from a run of ``tests/component``; ``DEFECTS_JSON`` is
written by ``scripts/prove_defects.py --report DIR``.
"""

from __future__ import annotations

import html
import importlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

NEIGHBOURS = {
    "test_happy_paths": "Both (working)",
    "test_payment_failures": "Payment provider",
    "test_email_failures": "E-mail service",
    "test_email_down": "E-mail service",
}


def expected(module: Any, function: str, case: str) -> str:
    """What checkout must do: from the case table when there is one, else the docstring."""
    if case and module.__name__.endswith("test_payment_failures"):
        for c in module.CASES:
            if c.id == case:
                tries = "attempt" if c.attempts == 1 else "attempts"
                return f"answers {c.expected} after {c.attempts} {tries}, one idempotency key"
    if case and module.__name__.endswith("test_email_failures"):
        _, confirmation, attempts = module.CASES[case]
        return f"order paid, confirmation {confirmation}, {attempts} e-mail attempt(s)"
    doc = getattr(module, function).__doc__
    if not doc:
        raise SystemExit(f"{module.__name__}.{function} needs a docstring: what checkout must do")
    return " ".join(doc.split()).rstrip(".")


def scenario_rows(junit: Path) -> list[tuple[str, str, str, str, float]]:
    rows = []
    for case in ET.parse(junit).iter("testcase"):
        module_name = case.attrib["classname"]
        stem = module_name.rsplit(".", 1)[-1]
        if stem not in NEIGHBOURS:
            continue
        function, _, rest = case.attrib["name"].partition("[")
        scenario = rest.rstrip("]") or function.removeprefix("test_").replace("_", " ")
        module = importlib.import_module(module_name)
        failed = any(child.tag in ("failure", "error") for child in case)
        skipped = any(child.tag == "skipped" for child in case)
        result = "failed" if failed else "skipped" if skipped else "passed"
        rows.append(
            (
                NEIGHBOURS[stem],
                scenario,
                expected(module, function, rest.rstrip("]")),
                result,
                float(case.attrib.get("time", 0)),
            )
        )
    return sorted(rows, key=lambda r: (r[0], r[1]))


STYLE = """
:root { color-scheme: light dark; --ok: #1a7f37; --bad: #cf222e; --line: #d0d7de; }
@media (prefers-color-scheme: dark) { :root { --ok: #3fb950; --bad: #ff7b72; --line: #30363d; } }
body { font: 16px/1.5 system-ui, sans-serif; max-width: 72rem; margin: 2rem auto; padding: 0 1rem; }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; margin: 1rem 0 2rem; }
caption { text-align: left; font-weight: 600; padding-bottom: .5rem; }
th, td { border-bottom: 1px solid var(--line); padding: .4rem .6rem; text-align: left;
         vertical-align: top; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
.passed, .caught { color: var(--ok); font-weight: 600; }
.failed, .missed { color: var(--bad); font-weight: 600; }
code { font-size: .9em; }
"""


def page(rows: list[tuple[str, str, str, str, float]], defects: dict[str, Any]) -> str:
    e = html.escape
    passed = sum(r[3] == "passed" for r in rows)
    caught = sum(d["caught"] for d in defects["defects"])
    scenario_html = "\n".join(
        f"<tr><td>{e(n)}</td><td>{e(s)}</td><td>{e(x)}</td>"
        f'<td class="{r}">{r}</td><td class="num">{t:.2f}</td></tr>'
        for n, s, x, r, t in rows
    )
    defect_html = "\n".join(
        f"<tr><td>{e(d['id'])}</td><td>{e(d['what'])}</td><td><code>{e(d['file'])}</code></td>"
        f"<td>{len(d['caught_by'])}</td>"
        f'<td class="{"caught" if d["caught"] else "missed"}">'
        f"{'caught' if d['caught'] else 'missed'}</td><td>{e(d['detail'])}</td></tr>"
        for d in defects["defects"]
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Checkout against failing neighbours: scenarios</title>
<style>{STYLE}</style>
</head>
<body>
<main>
<h1>Checkout against failing neighbours</h1>
<p>Checkout is tested against virtual payment and e-mail services (WireMock in Docker). Every
stub is checked against the neighbour's OpenAPI file, and every request checkout sends is
checked too. {passed} of {len(rows)} scenarios passed.
<a href="../">Full test report (Allure)</a>.</p>
<div class="scroll"><table>
<caption>Scenarios: neighbour, failure, what checkout must do, result</caption>
<thead><tr><th scope="col">Neighbour</th><th scope="col">Scenario</th>
<th scope="col">Checkout must</th><th scope="col">Result</th>
<th scope="col">Seconds</th></tr></thead>
<tbody>
{scenario_html}
</tbody>
</table></div>
<h2>Planted defects</h2>
<p>Each defect is planted alone in the code (or in a neighbour's specification, for drift);
the tests named for it must fail, then the code is restored. Control run first: all
{defects["control_tests"]} named tests pass on unchanged code. {caught} of
{len(defects["defects"])} defects caught.</p>
<div class="scroll"><table>
<caption>Planted defects and what caught them</caption>
<thead><tr><th scope="col">ID</th><th scope="col">Defect</th><th scope="col">Planted in</th>
<th scope="col">Tests that must fail</th><th scope="col">Result</th>
<th scope="col">Detail</th></tr></thead>
<tbody>
{defect_html}
</tbody>
</table></div>
</main>
</body>
</html>
"""


def main(argv: list[str]) -> int:
    junit, defects_json, out = (Path(a) for a in argv)
    rows = scenario_rows(junit)
    defects = json.loads(defects_json.read_text(encoding="utf-8"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page(rows, defects), encoding="utf-8", newline="\n")
    print(f"{out}: {len(rows)} scenarios, {len(defects['defects'])} defects")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
