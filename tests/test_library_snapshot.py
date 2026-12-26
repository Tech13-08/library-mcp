"""Tests for DOM snapshot pruning against saved catalog pages"""

from pathlib import Path

import pytest

from src.library_snapshot import snapshot_tree

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "html"
FIXTURES = sorted(FIXTURE_DIR.glob("*.html"))


def test_snapshot_fixtures_exist():
    assert {path.name for path in FIXTURES} == {
        "cerritos.html",
        "la-county.html",
        "long-beach.html",
        "santa-monica.html",
    }


@pytest.mark.parametrize("path", FIXTURES, ids=lambda path: path.name)
def test_snapshot_fixture(path):
    tree = snapshot_tree(path.read_text(), "Steelheart")
    assert "Steelheart" in tree
    assert len(tree) < 12000
