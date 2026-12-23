import pytest

from src.config import load_config
from src.executor import EmptyResult, LayoutChanged, run_tool

CFG = load_config("configs/la-county-library.yaml")
HTML = open("tests/fixtures/catalog-search.html").read()


def test_parses_fixture():
    results = run_tool(CFG, "search_catalog", HTML)
    assert len(results) == 3
    assert results[0] == {
        "title": "Steelheart",
        "author": "Sanderson, Brandon",
        "format": "Book",
        "call_number": "FIC SANDERSON",
        "availability": "3",
    }
    assert results[1]["availability"] == "Unlimited"


def test_empty_page():
    with pytest.raises(EmptyResult):
        run_tool(CFG, "search_catalog", "<html><body>No results</body></html>")


def test_missing_required_field():
    html = "<div><a href='#'>Title</a><span>Available:</span></div>"
    with pytest.raises(LayoutChanged, match="availability"):
        run_tool(CFG, "search_catalog", html)


def test_unknown_tool():
    with pytest.raises(LayoutChanged, match="no tool"):
        run_tool(CFG, "place_hold", HTML)