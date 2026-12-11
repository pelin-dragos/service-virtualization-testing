"""The hand-run virtual neighbours in ``compose.yaml`` obey the same rules as the tests' ones:
the pinned image, and stubs the specifications allow."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from virtual_services import WIREMOCK_IMAGE, Neighbour, Spec, WireMock

ROOT = Path(__file__).resolve().parents[2]


class Recorder(WireMock):
    """Keeps the stubs instead of sending them to a server."""

    def __init__(self) -> None:
        self.stubs: list[dict[str, object]] = []

    def stub(self, mapping: dict[str, object]) -> str:
        self.stubs.append(mapping)
        return "id"


MAPPINGS = sorted((ROOT / "virtual").glob("*/mappings/*.json"))


def test_compose_runs_the_pinned_image() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    assert {s["image"] for s in compose["services"].values()} == {WIREMOCK_IMAGE}


@pytest.mark.parametrize("path", MAPPINGS, ids=[f"{p.parts[-3]}/{p.name}" for p in MAPPINGS])
def test_each_hand_run_stub_fits_its_specification(path: Path) -> None:
    spec = Spec(ROOT / "specs" / f"{path.parts[-3]}.yaml")
    wiremock = Recorder()
    Neighbour(wiremock, spec).stub(json.loads(path.read_text(encoding="utf-8")))
    assert len(wiremock.stubs) == 1
