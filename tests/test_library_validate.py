"""Tests for live config validation checks"""

import pytest

from src import library_validate as validate
from src.library_validate import ValidationError, _looks_like_availability, coverage, validate_config

VALID_CONFIG = """
slug: test-library
name: Test Library
tools:
  search_catalog:
    url_template: "https://example.org/search?q={query}"
    wait_for: {selector: ".result", timeout_ms: 15000}
    result_selector: ".result"
    fields:
      title: {selector: "a.title", required: true}
      availability: {selector: ".avail", required: true}
"""


def _write_config(tmp_path):
    path = tmp_path / "test-library.yaml"
    path.write_text(VALID_CONFIG)
    return str(path)


def _fake_live(monkeypatch, rows_by_query):
    monkeypatch.setattr(validate, "fetch_html", lambda cfg, tool_name, query: query)
    monkeypatch.setattr(validate, "run_tool", lambda cfg, tool_name, html: rows_by_query[html])


def test_coverage():
    results = {
        "Steelheart": [
            {"title": "Steelheart", "availability": "Available", "author": None},
            {"title": "Firefight", "availability": None, "author": "Sanderson"},
        ],
        "Dune": [
            {"title": "Dune", "availability": "Available", "author": "Herbert"},
        ],
    }

    assert coverage(results) == {"title": 1.0, "availability": 0.67, "author": 0.67}
    assert coverage({}) == {}


def test_validate_config_passes(tmp_path, monkeypatch):
    _fake_live(
        monkeypatch,
        {
            "Steelheart": [
                {"title": "Steelheart", "availability": "CHECK SHELF"},
                {"title": "Firefight", "availability": "3"},
            ],
            "Dune": [
                {"title": "Dune", "availability": "Available"},
                {"title": "Dune Messiah", "availability": "Unlimited"},
            ],
        },
    )

    results = validate_config(_write_config(tmp_path))

    assert set(results) == {"Steelheart", "Dune"}


def test_validate_config_low_availability_coverage(tmp_path, monkeypatch):
    _fake_live(
        monkeypatch,
        {
            "Steelheart": [
                {"title": "Steelheart", "availability": "Available"},
                {"title": "Firefight", "availability": None},
            ],
            "Dune": [
                {"title": "Dune", "availability": None},
                {"title": "Dune Messiah", "availability": None},
            ],
        },
    )

    with pytest.raises(ValidationError, match="availability coverage too low"):
        validate_config(_write_config(tmp_path))


def test_validate_config_nonsense_availability_values(tmp_path, monkeypatch):
    _fake_live(
        monkeypatch,
        {
            "Steelheart": [
                {"title": "Steelheart", "availability": "Main Branch"},
                {"title": "Firefight", "availability": "Fiction Section"},
            ],
            "Dune": [
                {"title": "Dune", "availability": "Published 1965"},
                {"title": "Dune Messiah", "availability": "English"},
            ],
        },
    )

    with pytest.raises(ValidationError, match="availability values look wrong"):
        validate_config(_write_config(tmp_path))


def test_validate_config_missing_availability_field(tmp_path, monkeypatch):
    _fake_live(
        monkeypatch,
        {
            "Steelheart": [{"title": "Steelheart"}],
            "Dune": [{"title": "Dune"}],
        },
    )

    with pytest.raises(ValidationError, match="availability coverage too low"):
        validate_config(_write_config(tmp_path))


@pytest.mark.parametrize(
    "value",
    [
        "Available",
        "Available at Main Library",
        "CHECK SHELF",
        "DUE 01-05-27",
        "Checked out",
        "3",
        "3 copies available",
        "Unlimited",
    ],
)
def test_looks_like_availability_clean_values(value):
    assert _looks_like_availability(value)


@pytest.mark.parametrize(
    "value",
    [
        "BRA CHECK SHELF",
        "YOUNG ADULT SANDERSO BRA CHECK SHELF",
        "Main Branch Available",
        "Fiction Section",
        "Published 1965",
    ],
)
def test_looks_like_availability_rejects_polluted_values(value):
    assert not _looks_like_availability(value)
