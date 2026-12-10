"""Proves the failure tests in both directions.

1. Control: with the code as it is, every test named in the catalogue passes.
2. For each planted defect: change the code, run the tests named for it, require every one to
   fail (with the stated reason, if any), and put the code back, whatever happens.

Needs Docker and a clean working tree for the files it changes. With ``--report DIR`` it writes
the results to ``DIR/planted-defects.md`` (the copy in ``docs/`` is made this way) and
``DIR/planted-defects.json`` (read by the scenario page).

    uv run python scripts/prove_defects.py [--report docs] [D03 M01 ...]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from defects.catalogue import CATALOGUE, Defect  # noqa: E402


def node_of(case: ET.Element) -> str:
    path = case.attrib["classname"].replace(".", "/") + ".py"
    return f"{path}::{case.attrib['name']}"


def run(nodes: list[str]) -> dict[str, str | None]:
    """Each node id mapped to ``None`` when it passed, or to its failure text."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "junit.xml"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--no-cov",
                "-p",
                "no:cacheprovider",
                "-p",
                "no:randomly",
                f"--junitxml={report}",
                *nodes,
            ],
            cwd=ROOT,
            capture_output=True,
            check=False,
        )
        if not report.exists():
            return {node: "pytest produced no report" for node in nodes}
        results: dict[str, str | None] = {}
        for case in ET.parse(report).iter("testcase"):
            node = node_of(case)
            results.setdefault(node, None)
            for problem in case:
                if problem.tag in ("failure", "error"):  # a teardown error counts too
                    text = f"{problem.attrib.get('message', '')}\n{problem.text or ''}"
                    results[node] = (results[node] or "") + text
        return {node: results.get(node, "not collected") for node in nodes}


def files_are_clean(defects: list[Defect]) -> bool:
    files = sorted({d.file for d in defects})
    status = subprocess.run(
        ["git", "status", "--porcelain", "--", *files], cwd=ROOT, capture_output=True, text=True
    )
    if status.returncode != 0 or status.stdout.strip():
        print(f"git status (exit {status.returncode}):\n{status.stdout}{status.stderr}")
        return False
    return True


def prove(defect: Defect) -> tuple[bool, str, float]:
    path = ROOT / defect.file
    original = path.read_bytes()
    text = original.decode("utf-8")
    if text.count(defect.find) != 1:
        return False, "the change no longer applies to exactly one place", 0.0
    started = time.monotonic()
    try:
        path.write_bytes(text.replace(defect.find, defect.replace).encode("utf-8"))
        results = run(list(defect.caught_by))
    finally:
        path.write_bytes(original)
    elapsed = time.monotonic() - started
    escaped = [node for node, failure in results.items() if failure is None]
    if escaped:
        return False, "not caught by " + ", ".join(escaped), elapsed
    wrong = [n for n, f in results.items() if defect.reason and defect.reason not in (f or "")]
    if wrong:
        return False, f"failed without '{defect.reason}': " + ", ".join(wrong), elapsed
    return True, f"caught by {len(results)} of {len(results)}", elapsed


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Prove each planted defect is caught.")
    parser.add_argument("ids", nargs="*", help="defect ids to prove (default: all)")
    parser.add_argument("--report", type=Path, help="directory for the .md and .json results")
    args = parser.parse_args(argv)
    unknown = set(args.ids) - {d.id for d in CATALOGUE}
    if unknown:
        parser.error(f"unknown defect ids: {', '.join(sorted(unknown))}")
    report_dir: Path | None = args.report
    defects = [d for d in CATALOGUE if not args.ids or d.id in args.ids]
    if not files_are_clean(defects):
        print("refusing to run: commit or stash changes to the files defects are planted in")
        return 2

    nodes = sorted({node for d in defects for node in d.caught_by})
    control = run(nodes)
    failing = [node for node, failure in control.items() if failure is not None]
    print(f"control: {len(nodes) - len(failing)} of {len(nodes)} named tests pass")
    if failing:
        print("\n".join(f"  {node}: {control[node]}" for node in failing))
        return 1

    results: list[dict[str, Any]] = []
    for defect in defects:
        caught, detail, elapsed = prove(defect)
        print(f"{defect.id} {'CAUGHT' if caught else 'MISSED'} ({elapsed:.1f} s) {detail}")
        results.append(
            {
                "id": defect.id,
                "what": defect.what,
                "file": defect.file,
                "caught_by": list(defect.caught_by),
                "reason": defect.reason,
                "caught": caught,
                "detail": detail,
                "seconds": round(elapsed, 1),
            }
        )
    if not files_are_clean(defects):  # pragma: no cover - the finally in prove() restores them
        print("the working tree was not restored")
        return 1

    if report_dir is not None:
        write_report(report_dir, results, len(nodes))
    return 0 if all(r["caught"] for r in results) else 1


def write_report(directory: Path, results: list[dict[str, Any]], control: int) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    rows = [
        f"| {r['id']} | {r['what']} | `{r['file']}` | {len(r['caught_by'])} | "
        f"{'caught' if r['caught'] else '**missed**'} |"
        for r in results
    ]
    (directory / "planted-defects.md").write_text(
        "# Planted defects\n\n"
        "Generated by `uv run python scripts/prove_defects.py --report docs`. Each defect is "
        "planted alone; every test named for it in `defects/catalogue.py` must fail, then the "
        f"code is restored. Control run first: all {control} named tests pass on unchanged "
        "code.\n\n"
        "| ID | Defect | Planted in | Tests that must fail | Result |\n"
        "|---|---|---|---|---|\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (directory / "planted-defects.json").write_text(
        json.dumps({"control_tests": control, "defects": results}, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
