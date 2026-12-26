"""Tests for library config loading and validation"""

from pathlib import Path

import pytest

from src.library_config import ConfigError, load_config, save_config

VALID = """
slug: test-library
name: Test Library
system: test-system
tools:
  search_catalog:
    url_template: "https://example.org/search?q={query}"
    wait_for: {selector: ".result", timeout_ms: 15000}
    result_selector: ".result"
    fields:
      title: {selector: "a.title", required: true}
      availability: {selector: ".avail", required: true}
"""


def _write(tmp_path: Path, text: str) -> str:
    """Write config text into temp file and return its path"""
    path = tmp_path / "cfg.yaml"
    path.write_text(text)
    return str(path)


def test_valid_loads(tmp_path):
    cfg = load_config(_write(tmp_path, VALID))
    assert cfg.slug == "test-library"
    assert cfg.system == "test-system"
    tool = cfg.tools["search_catalog"]
    assert tool.result_selector == ".result"
    assert tool.wait_for.selector == ".result"
    assert tool.fields["title"].required


def test_round_trip(tmp_path):
    cfg = load_config(_write(tmp_path, VALID))
    out = str(tmp_path / "out.yaml")
    save_config(cfg, out)
    assert load_config(out) == cfg


def test_missing_slug(tmp_path):
    bad = VALID.replace("slug: test-library", "slug: ''")
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, bad))


def test_unknown_top_level_key(tmp_path):
    bad = VALID + "\nversion: 2\n"
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, bad))


def test_unknown_field_key(tmp_path):
    bad = VALID.replace('selector: "a.title"', 'css: "a.title"')
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, bad))


def test_bad_pattern(tmp_path):
    bad = VALID.replace(
        'availability: {selector: ".avail", required: true}',
        'availability: {selector: ".avail", pattern: "(", required: true}',
    )
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, bad))


def test_bad_url_placeholder(tmp_path):
    bad = VALID.replace("{query}", "{title}")
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, bad))


def test_wait_for_both_modes(tmp_path):
    bad = VALID.replace(
        'wait_for: {selector: ".result", timeout_ms: 15000}',
        'wait_for: {selector: ".result", text_pattern: "Available", timeout_ms: 15000}',
    )
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, bad))


def test_title_must_be_required(tmp_path):
    bad = VALID.replace(
        'title: {selector: "a.title", required: true}',
        'title: {selector: "a.title", required: false}',
    )
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, bad))
