"""The whole proof with one command: lint, types, every test with the coverage gate, then the
planted-defect proof.

Run: uv run python scripts/run_all.py           everything (about three minutes, needs Docker)
     uv run python scripts/run_all.py --fast    without the planted-defect proof (about 40 s)

The exit code is not zero if any step fails.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(title: str, *command: str) -> bool:
    print(f"\n== {title}", flush=True)
    started = time.monotonic()
    ok = subprocess.run([sys.executable, *command], cwd=ROOT, check=False).returncode == 0
    print(f"-- {'ok' if ok else 'FAILED'} in {time.monotonic() - started:.1f} s", flush=True)
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--fast", action="store_true", help="skip the planted-defect proof")
    args = parser.parse_args()

    steps = [
        ("Lint", ["-m", "ruff", "check", "."]),
        ("Format", ["-m", "ruff", "format", "--check", "."]),
        ("Types", ["-m", "mypy"]),
        ("Tests: unit, spike and component (WireMock in Docker)", ["-m", "pytest", "--cov", "-q"]),
    ]
    if not args.fast:
        steps.append(
            ("Planted defects: each caught by its named tests", ["scripts/prove_defects.py"])
        )

    for title, command in steps:
        if not run(title, *command):
            print(f"\nSTOPPED at: {title}", file=sys.stderr)
            return 1
    print("\nAll steps passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
