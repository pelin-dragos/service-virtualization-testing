"""The defect catalogue cannot rot: every change still applies to exactly one place, and
every test it names still exists."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from defects.catalogue import CATALOGUE, Defect

ROOT = Path(__file__).resolve().parents[2]


def test_ids_are_unique() -> None:
    assert len({d.id for d in CATALOGUE}) == len(CATALOGUE)


@pytest.mark.parametrize("defect", CATALOGUE, ids=[d.id for d in CATALOGUE])
def test_each_defect_still_applies_once(defect: Defect) -> None:
    assert (ROOT / defect.file).read_text(encoding="utf-8").count(defect.find) == 1
    assert defect.replace != defect.find


@pytest.mark.parametrize("defect", CATALOGUE, ids=[d.id for d in CATALOGUE])
def test_each_named_test_exists(defect: Defect) -> None:
    for node in defect.caught_by:
        path, _, rest = node.partition("::")
        name, _, case = rest.partition("[")
        source = (ROOT / path).read_text(encoding="utf-8")
        assert re.search(rf"^def {name}\(", source, re.MULTILINE), node
        if case:
            assert f'"{case.rstrip("]")}"' in source, node
