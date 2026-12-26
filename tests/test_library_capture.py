"""Tests for capture URL building"""

import pytest

from src.library_capture import build_url
from src.library_config import FieldConfig, LibraryConfig, ToolConfig


def _cfg():
    return LibraryConfig(
        slug="test-library",
        name="Test Library",
        tools={
            "search_catalog": ToolConfig(
                url_template="https://example.org/search?q={query}",
                wait_for=None,
                result_selector=".result",
                fields={"title": FieldConfig("a.title", required=True)},
            )
        },
    )


def test_build_url_encodes_query():
    url = build_url(_cfg(), "search_catalog", query="Steelheart & Firefight")
    assert url == "https://example.org/search?q=Steelheart+%26+Firefight"


def test_build_url_unfilled_placeholder():
    with pytest.raises(ValueError, match="unfilled|placeholder"):
        build_url(_cfg(), "search_catalog")
