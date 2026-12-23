import pytest

from src.config import ConfigError, load_config, save_config

VALID = """
site: test-library
name: Test Library
version: 2
tools:
  search_catalog:
    url_pattern: "https://example.org/search?q={query}"
    wait_for: {selector: ".result", timeout_ms: 15000}
    result: {selector: ".result"}
    fields:
      title: {selector: "a.title", required: true}
      availability: {selector: ".avail", required: true}
"""


def write(tmp_path, text):
    p = tmp_path / "cfg.yaml"
    p.write_text(text)
    return str(p)


def test_valid_loads(tmp_path):
    cfg = load_config(write(tmp_path, VALID))
    assert cfg.site == "test-library"
    assert cfg.tools["search_catalog"].fields["title"].required


def test_round_trip(tmp_path):
    cfg = load_config(write(tmp_path, VALID))
    out = str(tmp_path / "out.yaml")
    save_config(cfg, out)
    assert load_config(out) == cfg


def test_missing_site(tmp_path):
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, VALID.replace("site: test-library", "site: ''")))


def test_unknown_field_key(tmp_path):
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, VALID.replace('selector: "a.title"', 'css: "a.title"')))


def test_bad_pattern(tmp_path):
    bad = VALID.replace(
        'availability: {selector: ".avail", required: true}',
        'availability: {selector: ".avail", pattern: "(", required: true}',
    )
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, bad))
