import pytest

from src.config import ConfigError, load_config, save_config

CONFIG = "configs/la-county-library.yaml"


def test_valid_config_loads():
    cfg = load_config(CONFIG)
    assert cfg.site == "la-county-library"
    assert cfg.tools["search_catalog"].fields["title"].required is True
    assert cfg.tools["search_catalog"].fields["author"].required is False


def test_roundtrip(tmp_path):
    cfg = load_config(CONFIG)
    out = tmp_path / "out.yaml"
    save_config(cfg, out)
    assert load_config(out) == cfg


def test_missing_site(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: No Site\nversion: 1\ntools: {}\n")
    with pytest.raises(ConfigError, match="site"):
        load_config(bad)


def test_empty_fields(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "site: test\nname: Test\nversion: 1\ntools:\n  search_catalog:\n    url_pattern: 'https://example.com/search?q={query}'\n    result:\n      item: '.result-item'\n    fields: {}\n"
    )
    with pytest.raises(ConfigError, match="no fields"):
        load_config(bad)


def test_unknown_locator_key(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "site: test\nname: Test\nversion: 1\ntools:\n  search_catalog:\n    url_pattern: 'https://example.com/search?q={query}'\n    result:\n      item: '.result-item'\n    fields:\n      title:\n        css: '.title'\n"
    )
    with pytest.raises(ConfigError, match="unknown locator key"):
        load_config(bad)


def test_bad_regex(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "site: test\nname: Test\nversion: 1\ntools:\n  search_catalog:\n    url_pattern: 'https://example.com/search?q={query}'\n    result:\n      item: '.result-item'\n    fields:\n      title:\n        text_pattern: '[unclosed'\n"
    )
    with pytest.raises(ConfigError, match="bad regex"):
        load_config(bad)


def test_unknown_placeholder(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "site: test\nname: Test\nversion: 1\ntools:\n  search_catalog:\n    url_pattern: 'https://example.com/search?q={isbn}'\n    result:\n      item: '.result-item'\n    fields:\n      title:\n        role: 'title'\n"
    )
    with pytest.raises(ConfigError, match="unknown placeholder"):
        load_config(bad)
