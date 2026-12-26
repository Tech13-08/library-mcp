"""Tests for deterministic tool running against page HTML"""

import pytest

from src.library_config import FieldConfig, LibraryConfig, ToolConfig
from src.library_tool_runner import EmptyResult, LayoutChanged, run_tool

HTML = """
<div class="result"><a class="title">Steelheart</a>
<span class="avail">Available: 3</span></div>
<div class="result"><a class="title">Firefight</a>
<span class="avail">Available: 0</span></div>
"""


def _cfg() -> LibraryConfig:
    """Build small test library config"""
    return LibraryConfig(
        slug="test-library",
        name="Test Library",
        tools={
            "search_catalog": ToolConfig(
                url_template="https://example.org/?q={query}",
                wait_for=None,
                result_selector=".result",
                fields={
                    "title": FieldConfig("a.title", required=True),
                    "availability": FieldConfig(
                        ".avail", pattern=r"Available: (\d+)", required=True
                    ),
                    "author": FieldConfig(".author"),
                },
            )
        },
    )


def test_parses_rows():
    rows = run_tool(_cfg(), "search_catalog", HTML)
    assert rows == [
        {
            "title": "Steelheart",
            "author": None,
            "call_number": None,
            "format": None,
            "availability": "3",
        },
        {
            "title": "Firefight",
            "author": None,
            "call_number": None,
            "format": None,
            "availability": "0",
        },
    ]


def test_empty_result():
    with pytest.raises(EmptyResult):
        run_tool(_cfg(), "search_catalog", "<p>nothing</p>")


def test_missing_required_field():
    html = '<div class="result"><a class="title">X</a></div>'
    with pytest.raises(LayoutChanged):
        run_tool(_cfg(), "search_catalog", html)


def test_required_pattern_mismatch():
    html = """
    <div class="result"><a class="title">X</a>
    <span class="avail">Unknown</span></div>
    """
    with pytest.raises(LayoutChanged):
        run_tool(_cfg(), "search_catalog", html)


def test_run_tool_fills_canonical_fields():
    cfg = LibraryConfig(
        slug="x",
        name="X",
        tools={
            "search_catalog": ToolConfig(
                url_template="https://example.org/search?q={query}",
                wait_for=None,
                result_selector=".result",
                fields={
                    "title": FieldConfig(".title", required=True),
                    "availability": FieldConfig(".availability"),
                },
            )
        },
    )
    html = (
        '<div class="result"><span class="title">Steelheart</span>'
        '<span class="availability">Available</span></div>'
    )
    assert run_tool(cfg, "search_catalog", html) == [
        {
            "title": "Steelheart",
            "author": None,
            "call_number": None,
            "format": None,
            "availability": "Available",
        }
    ]
