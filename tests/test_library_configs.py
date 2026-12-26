"""Tests that saved configs and templates use current schema"""

from pathlib import Path

import pytest
import yaml

from src.library_config import load_config

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATHS = sorted((ROOT / "library_configs").glob("*.yaml"))
TEMPLATE_PATHS = sorted((ROOT / "library_templates").glob("*.yaml"))


def test_config_and_template_files_exist():
    assert len(CONFIG_PATHS) >= 9
    assert {path.stem for path in TEMPLATE_PATHS} == {
        "bibliocommons",
        "innovative",
        "sirsidynix",
        "vega",
    }


@pytest.mark.parametrize("path", CONFIG_PATHS, ids=lambda path: path.name)
def test_saved_config_loads(path):
    cfg = load_config(str(path))
    assert cfg.slug == path.stem
    tool = cfg.tools["search_catalog"]
    assert "{query}" in tool.url_template
    assert tool.result_selector
    assert tool.fields["title"].required
    assert "availability" in tool.fields


@pytest.mark.parametrize("path", TEMPLATE_PATHS, ids=lambda path: path.name)
def test_template_shape(path):
    raw = yaml.safe_load(path.read_text())
    assert raw["system"] == path.stem
    tool = raw["tools"]["search_catalog"]
    assert "url_pattern" not in tool
    assert "result" not in tool
    assert tool["result_selector"]
    assert tool["fields"]["title"]["required"] is True
    assert "availability" in tool["fields"]
