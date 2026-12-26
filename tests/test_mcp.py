"""Tests for MCP tool wrappers without live catalog access"""

import pytest

from src import library_config as config, mcp_server, library_service as service, library_setup as setup
from src.library_setup import UnknownSystem

VALID_CONFIG = """
slug: cerritos-library
name: Cerritos Library
system: innovative
tools:
  search_catalog:
    url_template: "https://example.org/search?q={query}"
    wait_for: {selector: ".result", timeout_ms: 15000}
    result_selector: ".result"
    fields:
      title: {selector: "a.title", required: true}
      availability: {selector: ".avail", required: true}
"""


def test_resolve_library(tmp_path, monkeypatch):
    for slug in ["cerritos-library", "la-county-library", "long-beach-library"]:
        (tmp_path / f"{slug}.yaml").write_text("")
    monkeypatch.setattr(config, "LIBRARY_CONFIGS_DIR", tmp_path)

    assert config.resolve_library("cerritos-library").stem == "cerritos-library"
    assert config.resolve_library("cerritos").stem == "cerritos-library"
    assert config.resolve_library("lacounty").stem == "la-county-library"
    assert config.resolve_library("LA County Library").stem == "la-county-library"
    with pytest.raises(ValueError, match="ambiguous library"):
        config.resolve_library("library")
    with pytest.raises(ValueError, match="unknown library"):
        config.resolve_library("torrance")


def test_list_libraries(tmp_path, monkeypatch):
    (tmp_path / "cerritos-library.yaml").write_text(VALID_CONFIG)
    monkeypatch.setattr(service, "LIBRARY_CONFIGS_DIR", tmp_path)

    assert mcp_server.list_libraries() == [
        {"slug": "cerritos-library", "name": "Cerritos Library", "system": "innovative"}
    ]


def test_search_catalog_partial_slug(tmp_path, monkeypatch):
    (tmp_path / "cerritos-library.yaml").write_text(VALID_CONFIG)
    monkeypatch.setattr(config, "LIBRARY_CONFIGS_DIR", tmp_path)
    monkeypatch.setattr(
        service,
        "fetch_html",
        lambda cfg, tool_name, query: f"<html>{cfg.slug}:{tool_name}:{query}</html>",
    )
    monkeypatch.setattr(
        service,
        "run_tool",
        lambda cfg, tool_name, html: [{"slug": cfg.slug, "html": html}],
    )

    assert mcp_server.search_catalog("cerritos", "Steelheart") == [
        {
            "slug": "cerritos-library",
            "html": "<html>cerritos-library:search_catalog:Steelheart</html>",
        }
    ]


def test_setup_library_known_system(monkeypatch):
    monkeypatch.setattr(
        service,
        "setup_from_template",
        lambda name, search_url: {
            "slug": "glendale-library",
            "system": "bibliocommons",
            "coverage": {"availability": 1.0},
            "results": {"Steelheart": [{"title": "Steelheart"}]},
        },
    )

    assert mcp_server.setup_library("Glendale Library", "https://example.org") == {
        "status": "configured",
        "slug": "glendale-library",
        "system": "bibliocommons",
        "coverage": {"availability": 1.0},
    }


def test_setup_library_unknown_system(monkeypatch):
    def fake_setup(name, search_url):
        raise UnknownSystem("<html>results</html>")

    monkeypatch.setattr(service, "setup_from_template", fake_setup)
    monkeypatch.setattr(
        service,
        "build_snapshot_prompt",
        lambda name, url, html: f"prompt for {name}: {html}",
    )

    assert mcp_server.setup_library("New Library", "https://example.org") == {
        "status": "unknown_system",
        "prompt": "prompt for New Library: <html>results</html>",
    }


def test_save_config_invalid_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "LIBRARY_CONFIGS_DIR", tmp_path)

    result = mcp_server.save_config("slug: test-library\nname: Test Library\ntools: {}\n")

    assert result["status"] == "invalid"
    assert "missing tools" in result["error"]
    assert list(tmp_path.iterdir()) == []


def test_save_config_valid(monkeypatch):
    monkeypatch.setattr(
        service,
        "save_validated_config",
        lambda cfg: {"coverage": {"availability": 0.9}},
    )

    assert mcp_server.save_config("slug: test-library\n") == {
        "status": "saved",
        "slug": "test-library",
        "coverage": {"availability": 0.9},
    }


def test_account_tools_strip_session(monkeypatch):
    monkeypatch.setattr(
        mcp_server.account,
        "list_checkouts",
        lambda library: {
            "slug": "la-county-library",
            "session": "/secret/session.json",
            "state": "logged_in",
            "markers": ["Checkouts"],
            "checkouts": [{"title": "Firefight", "due_date": "1/5/27"}],
        },
    )

    assert mcp_server.list_checkouts("la-county") == {
        "slug": "la-county-library",
        "state": "logged_in",
        "markers": ["Checkouts"],
        "checkouts": [{"title": "Firefight", "due_date": "1/5/27"}],
        "status": "ok",
    }


def test_account_tool_login_required(monkeypatch):
    monkeypatch.setattr(
        mcp_server.account,
        "list_holds",
        lambda library: {
            "slug": "la-county-library",
            "session": "/secret/session.json",
            "state": "login_required",
            "markers": [],
            "holds": None,
        },
    )

    result = mcp_server.list_holds("la-county")

    assert result["status"] == "login_required"
    assert result["next_step"] == "Run: make login LIBRARY=la-county"
    assert "session" not in result


def test_account_tool_setup_required(monkeypatch):
    def missing(library):
        raise FileNotFoundError("no account config")

    monkeypatch.setattr(mcp_server.account, "account_status", missing)

    assert mcp_server.account_status("cerritos") == {
        "status": "setup_required",
        "library": "cerritos",
        "next_step": "Run CLI account setup for cerritos first",
    }


def test_place_hold_requires_confirmation():
    result = mcp_server.place_hold("la-county", "Dune", 2, pickup="Artesia Library")

    assert result["status"] == "confirmation_required"
    assert result["plan"]["index"] == 2


def test_cancel_hold_confirmed_strips_session(monkeypatch):
    monkeypatch.setattr(
        mcp_server.actions,
        "cancel_hold",
        lambda library, title=None, hold_id=None: {
            "slug": "la-county-library",
            "session": "/secret/session.json",
            "state": "logged_in",
            "markers": ["Holds"],
            "cancelled": True,
            "verified": True,
        },
    )

    result = mcp_server.cancel_hold("la-county", hold_id="123", confirm=True)

    assert result["status"] == "ok"
    assert result["cancelled"] is True
    assert "session" not in result
