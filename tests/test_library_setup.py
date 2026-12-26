"""Tests for library setup and validated config saving"""

import pytest
import yaml

from src import library_config as config, library_setup as setup
from src.library_config import slugify
from src.library_setup import UnknownSystem, save_validated_config, setup_from_template


def _cfg():
    return {
        "slug": "test-library",
        "name": "Test Library",
        "tools": {
            "search_catalog": {
                "url_template": "https://example.org/search?q={query}",
                "wait_for": {"selector": ".result", "timeout_ms": 15000},
                "result_selector": ".result",
                "fields": {
                    "title": {"selector": "a.title", "required": True},
                    "availability": {"selector": ".avail", "required": True},
                },
            }
        },
    }


def _results():
    return {
        "Steelheart": [{"title": "Steelheart", "availability": "Available"}],
        "Dune": [{"title": "Dune", "availability": "Available"}],
    }


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Cerritos Library", "cerritos-library"),
        ("St. Louis Public Library", "st-louis-public-library"),
        ("LA County Library", "la-county-library"),
        ("  Weird   Spaces!! Library  ", "weird-spaces-library"),
        ("!!!", ""),
    ],
)
def test_slugify(name, expected):
    assert slugify(name) == expected


def test_save_validated_config_valid(tmp_path, monkeypatch):
    configs_dir = tmp_path / "configs"
    monkeypatch.setattr(setup, "LIBRARY_CONFIGS_DIR", configs_dir)
    monkeypatch.setattr(setup, "validate_config", lambda path: _results())
    monkeypatch.setattr(setup, "fetch_url", lambda url: "<html>briefcitCell bibItemsEntry</html>")

    saved = save_validated_config(_cfg())

    final_path = configs_dir / "test-library.yaml"
    assert saved["path"] == str(final_path)
    assert saved["coverage"] == {"title": 1.0, "availability": 1.0}
    saved_cfg = yaml.safe_load(final_path.read_text())
    assert saved_cfg["slug"] == "test-library"
    assert saved_cfg["system"] == "innovative"
    assert list(configs_dir.glob("*.tmp")) == []


def test_save_validated_config_invalid_keeps_existing(tmp_path, monkeypatch):
    configs_dir = tmp_path / "configs"
    configs_dir.mkdir()
    final_path = configs_dir / "test-library.yaml"
    final_path.write_text("old config\n")
    monkeypatch.setattr(setup, "LIBRARY_CONFIGS_DIR", configs_dir)

    def fake_validate(path):
        raise ValueError("availability coverage too low")

    monkeypatch.setattr(setup, "validate_config", fake_validate)

    with pytest.raises(ValueError, match="availability coverage"):
        save_validated_config(_cfg())

    assert final_path.read_text() == "old config\n"
    assert list(configs_dir.glob("*.tmp")) == []


def test_save_validated_config_invalid_slug(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "LIBRARY_CONFIGS_DIR", tmp_path / "configs")
    cfg = _cfg()
    cfg["slug"] = "Bad Slug"

    with pytest.raises(ValueError, match="invalid slug"):
        save_validated_config(cfg)


def test_setup_from_template_requires_steelheart(monkeypatch):
    def fake_fetch(url):
        raise AssertionError("fetch should not run")

    monkeypatch.setattr(setup, "fetch_url", fake_fetch)

    with pytest.raises(ValueError, match="Steelheart"):
        setup_from_template("New Library", "https://example.org/search?q=Dune")


def test_setup_from_template_unknown_system(monkeypatch):
    monkeypatch.setattr(setup, "fetch_url", lambda url: "<html>unknown catalog</html>")

    with pytest.raises(UnknownSystem):
        setup_from_template("New Library", "https://example.org/search?q=Steelheart")


def test_setup_from_template_known_system(tmp_path, monkeypatch):
    templates_dir = tmp_path / "templates"
    configs_dir = tmp_path / "configs"
    templates_dir.mkdir()
    template = {
        "system": "bibliocommons",
        "tools": {
            "search_catalog": {
                "wait_for": {"selector": ".avail", "timeout_ms": 15000},
                "result_selector": ".result",
                "fields": {
                    "title": {"selector": "a.title", "required": True},
                    "availability": {"selector": ".avail", "required": False},
                },
            }
        },
    }
    (templates_dir / "bibliocommons.yaml").write_text(yaml.safe_dump(template))
    monkeypatch.setattr(setup, "LIBRARY_TEMPLATES_DIR", templates_dir)
    monkeypatch.setattr(setup, "LIBRARY_CONFIGS_DIR", configs_dir)
    monkeypatch.setattr(
        setup,
        "fetch_url",
        lambda url: "<html>cp-search-result-item cp-availability-status</html>",
    )
    monkeypatch.setattr(setup, "validate_config", lambda path: _results())

    result = setup_from_template("Glendale Library", "https://example.org/search?q=Steelheart")

    assert result["slug"] == "glendale-library"
    assert result["system"] == "bibliocommons"
    assert result["coverage"] == {"title": 1.0, "availability": 1.0}
    saved = yaml.safe_load((configs_dir / "glendale-library.yaml").read_text())
    assert saved["system"] == "bibliocommons"
    tool = saved["tools"]["search_catalog"]
    assert tool["url_template"] == "https://example.org/search?q={query}"
    assert tool["result_selector"] == ".result"


def test_setup_dirs_are_absolute():
    assert config.LIBRARY_CONFIGS_DIR.is_absolute()
    assert setup.LIBRARY_TEMPLATES_DIR.is_absolute()
