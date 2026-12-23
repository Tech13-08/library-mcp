import pathlib

import pytest

from src.config import FieldLocator, LibraryConfig, ToolConfig
from src.executor import EmptyResult, LayoutChanged, run_tool
from src.snapshot import snapshot_tree

HTML = """
<div class="result"><a class="title">Steelheart</a>
<span class="avail">Available: 3</span></div>
<div class="result"><a class="title">Firefight</a>
<span class="avail">Available: 0</span></div>
"""


def cfg():
    return LibraryConfig(
        site="t", name="T", version=2,
        tools={"search_catalog": ToolConfig(
            url_pattern="https://example.org/?q={query}",
            wait_for=None,
            result={"selector": ".result"},
            fields={
                "title": FieldLocator("a.title", required=True),
                "availability": FieldLocator(".avail", pattern=r"Available: (\d+)", required=True),
                "author": FieldLocator(".author"),
            },
        )},
    )


def test_parses():
    rows = run_tool(cfg(), "search_catalog", HTML)
    assert rows[0] == {"title": "Steelheart", "availability": "3", "author": None}
    assert len(rows) == 2


def test_empty():
    with pytest.raises(EmptyResult):
        run_tool(cfg(), "search_catalog", "<p>nothing</p>")


def test_missing_required():
    with pytest.raises(LayoutChanged):
        run_tool(cfg(), "search_catalog", '<div class="result"><a class="title">X</a></div>')


def test_snapshot_fixtures():
    for f in pathlib.Path("tests/fixtures/html").glob("*.html"):
        tree = snapshot_tree(f.read_text())
        assert "Steelheart" in tree, f.name
        assert len(tree) < 12000, f.name
